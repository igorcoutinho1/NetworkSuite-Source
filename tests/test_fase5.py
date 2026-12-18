"""Conectividade em ambiente controlado, sem tráfego para a internet."""

import ctypes
import os
import socket
import subprocess
import threading
import time
import unittest
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import Mock, patch

import dns.exception
import dns.resolver

os.environ["QT_QPA_PLATFORM"] = "offscreen"

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QApplication

from ui.connectivity_window import ConnectivityWindow, copy_text
from ui.wifi_window import WifiWindow
from workers import connectivity_worker as engine
from workers import ipv4_route as routing
from workers.connectivity_worker import ConnectivityWorker, Reading, Round
from workers.ipv4_route import Route

LOCAL = Route("192.0.2.1", "Exemplo", "192.0.2.10", "ok")
T0 = datetime(2026, 12, 1, 10, 0, 0)
YES = Reading(True, "Respondeu", 12.25)
NO = Reading(False, "Tempo esgotado")
NA = Reading(None, "Indisponível")


def sample(g=YES, a=YES, b=YES, dns=YES, route=LOCAL, index=0):
    return Round(T0 + timedelta(seconds=5 * index), route, g, a, b, dns)


class TestRoutes(unittest.TestCase):
    def test_linux_ip(self):
        result = SimpleNamespace(
            returncode=0, stdout='[{"gateway":"192.0.2.1","dev":"Exemplo","prefsrc":"192.0.2.10"}]'
        )
        with patch.object(routing.subprocess, "run", return_value=result) as run:
            self.assertEqual(routing._linux(routing.REFERENCE), LOCAL)
            self.assertEqual(run.call_args.args[0][-3:], ["route", "get", routing.REFERENCE])
            self.assertFalse(run.call_args.kwargs.get("shell", False))
            self.assertLessEqual(run.call_args.kwargs["timeout"], 1)

    def test_windows_api_byte_order(self):
        target = "192.0.2.8"

        def api(dest, source, ref):
            self.assertEqual(bytes(dest), socket.inet_aton(target))
            self.assertEqual(source, 0)
            row = ctypes.cast(ref, ctypes.POINTER(routing._ForwardRow)).contents
            row.next_hop = ctypes.c_uint32.from_buffer_copy(socket.inet_aton(LOCAL.gateway)).value
            row.interface = 5
            return 0

        lib = Mock()
        lib.GetBestRoute.side_effect = api
        with patch.object(ctypes, "WinDLL", return_value=lib, create=True):
            self.assertEqual(ctypes.sizeof(routing._ForwardRow), 56)
            self.assertEqual(routing._windows(target), Route(LOCAL.gateway, "5", "", "ok"))

    def test_native_route_read(self):
        # Consulta local da tabela. Em ambientes Linux confinados, netlink pode ser bloqueado.
        if routing.native_tools.WINDOWS:
            self.assertIn(routing.current_route("127.0.0.1").state, {"ok", "direct"})
        else:
            route = routing.current_route("127.0.0.1")
            self.assertIn(route.state, {"unknown", "direct"})
            self.assertEqual(route.gateway, "")

    def test_missing_direct_and_unknown(self):
        with patch.object(routing.subprocess, "run") as run:
            run.return_value = SimpleNamespace(returncode=2, stderr="Network is unreachable")
            self.assertEqual(routing._linux("127.0.0.1").state, "missing")
            run.return_value = SimpleNamespace(returncode=0, stdout='[{"dev":"tun0"}]')
            self.assertEqual(routing._linux("127.0.0.1").state, "direct")
            run.return_value = SimpleNamespace(returncode=0, stdout="[]")
            self.assertEqual(routing._linux("127.0.0.1").state, "unknown")
            run.side_effect = subprocess.TimeoutExpired("ip", 1)
            with (
                patch.object(routing.native_tools, "WINDOWS", False),
                patch.object(routing.native_tools, "LINUX", True),
            ):
                self.assertEqual(routing.current_route().state, "unknown")

    def test_fallback_selects_matching_interface_and_metric(self):
        table = """Iface Destination Gateway Flags RefCnt Use Metric Mask
WiFi 00000000 0A0000C0 0003 0 0 1 00000000
eth0 00000000 020200C0 0003 0 0 20 00000000
eth0 00000000 010200C0 0003 0 0 5 00000000"""
        self.assertEqual(routing._proc_route("eth0", "", table).gateway, LOCAL.gateway)
        self.assertEqual(routing._proc_route("eth0", "", table.replace(" 20 ", " 5 ")).state, "unknown")
        self.assertIsNone(ConnectivityWorker().check_gateway(Route()).ok)

    def test_invalid_gateway(self):
        self.assertFalse(routing._route("224.0.0.1", "a").gateway)
        self.assertFalse(routing._route("127.0.0.1", "a").gateway)
        with self.assertRaises(ValueError):
            routing._route("-n 2", "a")


class TestDecision(unittest.TestCase):
    def test_dns_failure_with_tcp(self):
        self.assertIn("consulta DNS", sample(dns=NO).diagnosis.title)
        self.assertIn("DNS inconclusivo", sample(dns=NA).diagnosis.title)
        self.assertEqual(sample().diagnosis.tone, "good")

    def test_filtered_gateway_is_not_outage(self):
        self.assertEqual(sample(g=NO).diagnosis.tone, "info")
        self.assertEqual(sample(g=NA, route=Route(state="direct")).diagnosis.tone, "info")

    def test_single_external_failure(self):
        for args in [(NO, YES), (YES, NO)]:
            self.assertIn("parcial", sample(YES, *args).diagnosis.title)

    def test_upstream_or_local(self):
        self.assertIn("Gateway acessível", sample(YES, NO, NO, NO).diagnosis.title)
        self.assertIn("rede local", sample(NO, NO, NO, NO).diagnosis.title)
        self.assertIn("DNS respondeu", sample(NO, NO, NO, YES).diagnosis.title)
        self.assertIn("inconclusiva", sample(NA, NA, NO, NO).diagnosis.title)
        self.assertIn("Rota IPv4", sample(NA, NO, NO, NO, Route(state="missing")).diagnosis.title)

    def test_refused_is_not_a_timeout(self):
        with patch.object(engine.socket, "socket", side_effect=ConnectionRefusedError):
            refusal = engine.tcp_check(engine.EXTERNAL[0])
            self.assertIn("recusada", sample(NO, refusal, NO, NO).diagnosis.title)


class TestProbes(unittest.TestCase):
    def test_tcp_timeout_and_permission(self):
        with patch.object(engine.socket, "socket") as sock:
            s = sock.return_value.__enter__.return_value
            self.assertTrue(engine.tcp_check("127.0.0.1").ok)
            s.connect.assert_called_once_with(("127.0.0.1", 443))
            s.settimeout.assert_called_once_with(2)
            s.connect.side_effect = TimeoutError()
            self.assertFalse(engine.tcp_check("127.0.0.1").ok)
            s.connect.side_effect = PermissionError()
            self.assertIsNone(engine.tcp_check("127.0.0.1").ok)

    def test_system_dns_bounded(self):
        with patch.object(engine.dns.resolver, "Resolver") as make:
            resolve = make.return_value.resolve
            self.assertTrue(engine.dns_check().ok)
            make.assert_called_once_with()
            resolve.assert_called_once_with("example.com.", "A", search=False, lifetime=2.5)
            for error in [
                dns.resolver.NoAnswer(),
                dns.resolver.NXDOMAIN(),
                dns.exception.Timeout(),
                dns.resolver.NoNameservers(),
            ]:
                resolve.side_effect = error
                self.assertIs(engine.dns_check().ok, False)
            make.side_effect = dns.resolver.NoResolverConfiguration()
            self.assertIsNone(engine.dns_check().ok)

    def test_four_simultaneous_and_ordered(self):
        gate = threading.Barrier(4, timeout=4)

        def concurrent(value):
            gate.wait()
            return value

        worker = ConnectivityWorker()
        result = []
        worker.measured.connect(result.append)
        with (
            patch.object(engine, "current_route", return_value=LOCAL),
            patch.object(worker, "check_gateway", side_effect=lambda route: concurrent(YES)),
            patch.object(
                engine,
                "tcp_check",
                side_effect=lambda ip: concurrent(NO if ip == engine.EXTERNAL[0] else YES),
            ),
            patch.object(engine, "dns_check", side_effect=lambda: concurrent(NA)),
        ):
            worker.run()
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0].checks, (YES, NO, YES, NA))

    def test_route_change_discards_results(self):
        worker = ConnectivityWorker()
        result = []
        worker.measured.connect(result.append)
        with (
            patch.object(engine, "current_route", side_effect=[LOCAL, Route()]),
            patch.object(worker, "check_gateway", return_value=YES),
            patch.object(engine, "tcp_check", return_value=YES),
            patch.object(engine, "dns_check", return_value=YES),
        ):
            worker.run()
        self.assertEqual(result[0].route.state, "changed")
        self.assertTrue(all(x.ok is None for x in result[0].checks))

    def test_cancel_mid_round(self):
        worker = ConnectivityWorker(True)
        result = []
        worker.measured.connect(result.append)

        def cancel():
            worker.stop()
            return NA

        with (
            patch.object(engine, "current_route", return_value=LOCAL),
            patch.object(worker, "check_gateway", return_value=YES),
            patch.object(engine, "tcp_check", return_value=YES),
            patch.object(engine, "dns_check", side_effect=cancel),
        ):
            worker.run()
        self.assertFalse(result)
        self.assertTrue(worker.stopping.is_set())

    def test_gateway_unavailable_no_ping(self):
        worker = ConnectivityWorker()
        with patch.object(worker.ping, "execute_icmp_ping") as ping:
            self.assertIsNone(worker.check_gateway(Route(state="direct")).ok)
            ping.assert_not_called()
            ping.return_value = (SimpleNamespace(packet_loss=None), [])
            self.assertIsNone(worker.check_gateway(LOCAL).ok)
            ping.return_value = (SimpleNamespace(packet_loss=100), [])
            self.assertFalse(worker.check_gateway(LOCAL).ok)
            ping.return_value = (SimpleNamespace(packet_loss=0), [0.0])
            self.assertTrue(worker.check_gateway(LOCAL).ok)


class TestPage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        with patch.object(ConnectivityWorker, "start") as start:
            self.view = ConnectivityWindow()
            start.assert_not_called()
        self.addCleanup(self.view.close)

    def test_summary_omits_local_details(self):
        report = copy_text(sample())
        for value in [LOCAL.source, LOCAL.device, LOCAL.gateway]:
            self.assertNotIn(value, report)
        self.assertIn(engine.EXTERNAL[0], report)
        self.assertIn("example.com", report)

    def test_pin_select_rollover_and_clear(self):
        v = self.view
        for k in range(5):
            v.accept_round(sample(index=k, dns=NO if k == 1 else YES))
        v.select(1)
        self.assertFalse(v.dns_button.isHidden())
        v.accept_round(sample(index=5))
        self.assertEqual(v.current().stamp, T0 + timedelta(seconds=5))
        strip = v.fields[0][-1]
        strip.keyPressEvent(QKeyEvent(QKeyEvent.KeyPress, Qt.Key_Right, Qt.NoModifier))
        self.assertEqual(v.current().stamp, T0 + timedelta(seconds=10))
        for k in range(6, 65):
            v.accept_round(sample(index=k))
        self.assertIsNone(v.selected)
        self.assertEqual(len(v.history), 60)
        self.assertFalse(v.grab().isNull())
        v.clear()
        self.assertFalse(v.history)
        self.assertFalse(v.copy.isEnabled())

    def test_single_click_and_thread_cleanup(self):
        v = self.view
        with (
            patch.object(engine, "current_route", return_value=LOCAL),
            patch.object(ConnectivityWorker, "check_gateway", return_value=YES),
            patch.object(engine, "tcp_check", return_value=YES),
            patch.object(engine, "dns_check", return_value=NO),
        ):
            v.btn_start.click()
            active = v.worker
            v.start(True)
            self.assertIs(v.worker, active)
            self.assertTrue(active.wait(5000))
            deadline = time.monotonic() + 2
            while v.worker and time.monotonic() < deadline:
                self.app.processEvents()
        self.assertIsNone(v.worker)
        self.assertFalse(v.current().dns.ok)
        self.assertTrue(v.clear_button.isEnabled())
        visits = []
        v.open_dns.connect(lambda: visits.append(True))
        v.dns_button.click()
        self.assertEqual(visits, [True])


class TestWifiRefresh(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_repeat_refresh_with_real_qthread(self):
        view = WifiWindow()
        self.addCleanup(view.close)
        worker = view.worker
        samples = [
            "Nome : Wi-Fi\nSSID : Uma rede\nSinal : 83%\nCanal : 36",
            "Name : Wi-Fi\nSSID : Another network\nSignal : 44%\nChannel : 6",
        ]
        with (
            patch("workers.wifi_worker.WINDOWS", True),
            patch.object(worker, "_get_independent_local_ip", return_value="192.0.2.2"),
            patch("workers.wifi_worker.subprocess.check_output", side_effect=samples * 10),
            patch("ui.wifi_window.QMessageBox.warning") as warning,
        ):
            for index in range(20):
                view.btn_refresh.click()
                self.assertTrue(worker.wait(4000))
                self.app.processEvents()
                self.assertTrue(view.btn_refresh.isEnabled())
                self.assertIs(view.worker, worker)
                self.assertEqual(len(view.fields), 4)
                self.assertEqual(view.lbl_signal_text.text(), "44%" if index % 2 else "83%")
                if index == 0:
                    original = view.fields[0]
                self.assertIs(original, view.fields[0])
            warning.assert_not_called()

    def test_changing_data_clears_stale_fields(self):
        view = WifiWindow()
        self.addCleanup(view.close)
        with patch.object(view.worker, "start"):
            for _ in range(100):
                view.run_diagnostic()
                data = {"SSID": "Rede A", "Canal": "36", "Sinal": "70%", "signal_percent": 70}
                view.populate_data(data)
                self.assertIn("signal_percent", data)
                view.run_diagnostic()
                view.populate_data({"SSID": "Rede B", "signal_percent": 50})
                self.assertEqual(view.grid_layout.count(), 4)
                self.assertEqual(view.fields[0][1].text(), "Rede B")
                self.assertEqual(view.fields[1][1].text(), "")
                self.assertTrue(view.fields[1][1].isHidden())
