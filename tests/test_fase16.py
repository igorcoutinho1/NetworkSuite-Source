"""Testes do cliente de rede local sem depender de uma instalação do iPerf3."""

import json
import os
import socket
import sys
import tempfile
import time
import unittest
from pathlib import Path
from threading import Event
from types import SimpleNamespace
from unittest.mock import patch

os.environ["QT_QPA_PLATFORM"] = "offscreen"
from PySide6.QtWidgets import QApplication

from reports import lan
from ui.check_history import capture
from ui.lan_window import LanWindow
from ui.speedtest_window import SpeedtestWindow
from workers import lan_worker as client

PLAN = client.Plan("192.168.1.20")
LINK = client.Link("Wi-Fi interno", "192.168.1.5")


def document(reverse=False):
    return {
        "start": {
            "test_start": {"protocol": "TCP", "reverse": int(reverse), "num_streams": 1, "duration": 5},
            "connected": [
                {"local_host": LINK.address, "remote_host": PLAN.host, "remote_port": PLAN.port}
            ],
        },
        "end": {
            "sum_received": {"bytes": 62500000, "seconds": 5, "bits_per_second": 100000000},
            "sum_sent": {"retransmits": 2, "bits_per_second": 101000000},
        },
        "intervals": [
            {"sum": {"seconds": 1, "end": 1, "bits_per_second": 97000000}},
            {"sum": {"seconds": 0.01, "end": 1.01, "bits_per_second": 9999999999}},
        ],
    }


def raw(reverse=False):
    return json.dumps(document(reverse)).encode()


class TestClient(unittest.TestCase):
    def test_explicit_private_ipv4(self):
        for invalid in (
            "127.0.0.1",
            "0.0.0.0",
            "224.0.0.1",
            "169.254.1.1",
            "172.32.0.1",
            "8.8.8.8",
            "10.0.0.0",
            "192.168.255.255",
            "router",
            "::1",
            "-c",
            "10.0.0.1 && ipconfig",
            "192.168.000.01",
        ):
            with self.subTest(invalid=invalid), self.assertRaises(client.LanError):
                client.Plan(invalid)
        for host in ("172.16.0.5", "10.20.3.4", "192.168.1.1"):
            self.assertEqual(client.Plan(host).host, host)

    def test_invalid_options(self):
        for params in (
            dict(seconds=0),
            dict(port=65536),
            dict(streams=True),
            dict(cap=-1),
            dict(streams=12),
        ):
            with self.assertRaises(client.LanError):
                client.Plan(PLAN.host, **params)

    def test_route_uses_lan_and_rejects_self_and_broadcast(self):
        addr = SimpleNamespace(family=socket.AF_INET, address=LINK.address, broadcast="192.168.1.255")
        with (
            patch.object(client.socket, "socket") as mock,
            patch.object(client.psutil, "net_if_addrs", return_value={LINK.name: [addr]}),
        ):
            mock.return_value.__enter__.return_value.getsockname.return_value = (LINK.address, 5555)
            self.assertEqual(client.route(PLAN), LINK)
            for host in (addr.address, addr.broadcast):
                with self.assertRaises(client.LanError):
                    client.route(client.Plan(host))

    def test_executable_no_path_search(self):
        with tempfile.TemporaryDirectory() as temp:
            file = Path(temp) / client.BINARY
            file.write_text("teste")
            file.chmod(0o700)
            self.assertEqual(client.locate(str(file)), str(file.resolve()))
            for path in (client.BINARY, str(file) + ".cmd", str(file.parent / "other.exe")):
                with self.assertRaises(client.LanError):
                    client.locate(path)

    def test_direction_and_cap_per_stream(self):
        plan = client.Plan(PLAN.host, 5202, 10, 4, 100)
        args = client.arguments(plan, LINK, False)
        for key, val in (
            ("-p", "5202"),
            ("-c", PLAN.host),
            ("-B", LINK.address),
            ("-P", "4"),
            ("-t", "10"),
            ("-b", "25000000"),
        ):
            self.assertEqual(args[args.index(key) + 1], val)
        self.assertNotIn("-s", args)
        self.assertNotIn("-R", args)
        self.assertEqual(client.arguments(plan, LINK, True), args + ["-R"])
        self.assertNotIn("-b", client.arguments(PLAN, LINK, False))

    def test_receiver_rate_and_local_intervals(self):
        value = client.parse_output(raw(), PLAN, LINK, False)
        self.assertEqual((value.mbps, value.retransmits, value.samples), (100, 2, ((1, 97.0),)))
        obj = document(True)
        del obj["end"]["sum_sent"]["retransmits"]
        self.assertIsNone(client.parse_output(json.dumps(obj), PLAN, LINK, True).retransmits)

    def test_reported_bitrate_matches_requested_limit(self):
        plan = client.Plan(PLAN.host, cap=100)
        doc = document()
        for location in (doc["start"], doc["start"]["test_start"]):
            location["target_bitrate"] = 100000000
            client.parse_output(json.dumps(doc).encode(), plan, LINK, False)
            location["target_bitrate"] = 25000000
            with self.assertRaises(client.LanError):
                client.parse_output(json.dumps(doc).encode(), plan, LINK, False)
            del location["target_bitrate"]

    def test_rejects_partial_nonfinite_and_impossible(self):
        for key, val in (
            ("seconds", 0.2),
            ("bytes", True),
            ("bytes", 1),
            ("bits_per_second", float("nan")),
            ("bits_per_second", "500"),
            ("seconds", float("inf")),
        ):
            obj = document()
            obj["end"]["sum_received"][key] = val
            with self.assertRaises(client.LanError):
                client.parse_output(json.dumps(obj), PLAN, LINK, False)
        for payload in (b"{}", b"null", b"not-json", raw(True), b'{"error":"server is busy"}'):
            with self.assertRaises(client.LanError):
                client.parse_output(payload, PLAN, LINK, False)

    def test_other_peer_or_source_never_accepted(self):
        for link, plan in (
            (LINK, client.Plan("10.0.0.2")),
            (client.Link("Outra", "192.168.1.42"), PLAN),
            (LINK, client.Plan(PLAN.host, 9876)),
        ):
            with self.assertRaises(client.LanError):
                client.parse_output(raw(), plan, link, False)

    def test_stderr_is_not_exposed(self):
        with self.assertRaisesRegex(client.LanError, "recusada") as error:
            client.parse_output(b'{"error":"connection refused 192.168.1.20"}', PLAN, LINK, False)
        self.assertNotIn(PLAN.host, str(error.exception))

    def test_timeout_cancel_and_output_limit(self):
        stop = Event()
        with self.assertRaisesRegex(client.LanError, "tempo"):
            client.invoke(sys.executable, ["-c", "import time;time.sleep(10)"], stop, 0.1)
        with self.assertRaises(client.LanError):
            client.invoke(sys.executable, ["-c", "print('a'*600000)"], stop, 5)
        stop.set()
        with patch.object(client.subprocess, "Popen") as spawn, self.assertRaises(InterruptedError):
            client.invoke(sys.executable, [], stop, 2)
        spawn.assert_not_called()


class TestLanWindow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.page = LanWindow()
        self.addCleanup(self.page.close)
        self.page.host.setText(PLAN.host)
        self.events = []
        self.page.recorded.connect(lambda: self.events.append(capture("lan", self.page)))
        self.enterContext(patch.object(client, "locate", return_value="iperf3"))
        self.route = self.enterContext(patch.object(client, "route", return_value=LINK))
        self.run_process = self.enterContext(
            patch.object(client, "invoke", side_effect=[raw(), raw(True)])
        )

    def wait(self):
        deadline = time.monotonic() + 4
        while self.page.running and time.monotonic() < deadline:
            self.app.processEvents()
            self.page.worker.wait(10)
        self.app.processEvents()
        self.assertFalse(self.page.running)
        self.assertTrue(self.page.btn_start.isEnabled())

    def test_both_steps_complete_and_history_hides_identifiers(self):
        self.page.btn_start.click()
        self.wait()
        self.assertTrue(self.page.export_btn.isEnabled())
        self.assertEqual(self.run_process.call_count, 2)
        self.assertEqual(len(self.events), 1)
        self.assertTrue(self.page.hidden.isChecked())
        self.assertIn("100,00 Mbps", self.events[0].summary)
        self.assertNotIn(PLAN.host, self.events[0].detail)
        self.assertNotIn(LINK.name, self.events[0].detail)
        self.assertNotIn(LINK.address, self.events[0].detail)
        self.assertIn("Intervalos", self.events[0].detail)
        short = capture("lan", self.page, True)
        self.assertEqual(short.summary, short.detail)

    def test_export_is_bound_to_measured_parameters(self):
        self.page.btn_start.click()
        self.wait()
        for field, getter, setter, value in (
            (self.page.host, "text", "setText", "192.168.1.21"),
            (self.page.port, "value", "setValue", 5202),
            *(
                (item, "currentIndex", "setCurrentIndex", 1)
                for item in (self.page.duration, self.page.flows, self.page.cap)
            ),
        ):
            before = getattr(field, getter)()
            getattr(field, setter)(value)
            self.assertFalse(self.page.export_btn.isEnabled())
            self.assertIn("Resultado anterior", self.page.status.text())
            self.assertIn(PLAN.host, self.page.context.text())
            getattr(field, setter)(before)
            self.assertTrue(self.page.export_btn.isEnabled())
        self.assertEqual(len(self.events), 1)

    def test_partial_not_saved(self):
        self.run_process.side_effect = [raw(), client.LanError("Servidor ocupado.")]
        self.page.btn_start.click()
        self.wait()
        self.assertFalse(self.events)
        self.assertFalse(self.page.export_btn.isEnabled())
        self.assertIn("parcial", self.page.status.text())

    def test_interface_change_stops_second_phase(self):
        self.route.side_effect = [LINK, client.Link("Ethernet", "192.168.1.77")]
        self.page.btn_start.click()
        self.wait()
        self.assertEqual(self.run_process.call_count, 1)
        self.assertFalse(self.events)
        self.assertIn(client.CHANGED, self.page.status.text())

    def test_cancel_never_emits_entry(self):
        self.page.btn_start.click()
        self.page.btn_start.click()
        self.wait()
        self.assertFalse(self.events)
        self.assertIn("cancelado", self.page.status.text())

    def test_network_tests_mutually_exclusive(self):
        self.page.internet_busy = lambda: True
        self.page.btn_start.click()
        self.assertFalse(self.page.running)
        self.run_process.assert_not_called()
        speed = SpeedtestWindow()
        self.addCleanup(speed.close)
        speed.lan_busy = lambda: True
        speed.start_test()
        self.assertIsNone(speed.worker)
        self.assertIn("Rede local", speed.lbl_status.text())

    def test_exports_privacy(self):
        self.page.btn_start.click()
        self.wait()
        with tempfile.TemporaryDirectory() as folder:
            for ext in ("pdf", "csv", "txt"):
                dest = Path(folder) / ("lan." + ext)
                lan.export(dest, self.page.result)
                data = dest.read_bytes()
                if ext == "pdf":
                    self.assertTrue(data.startswith(b"%PDF"))
                else:
                    text = data.decode("utf-8-sig")
                    self.assertIn("Recebimento", text)
                    for secret in (PLAN.host, LINK.name, LINK.address):
                        self.assertNotIn(secret, text)
                    lan.export(dest, self.page.result, False)
                    self.assertIn(PLAN.host, dest.read_text(encoding="utf-8-sig"))
