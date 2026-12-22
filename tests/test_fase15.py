"""Casos da Fase 15. Dados locais e destinos simulados, exceto o loopback do Windows."""

import os
import socket
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

os.environ["QT_QPA_PLATFORM"] = "offscreen"
from PySide6.QtWidgets import QApplication

from reports import wifi
from reports.noc import ranking
from ui.check_history import capture
from ui.incident_center import IncidentCenter
from ui.wifi_window import WifiWindow
from workers import wifi_quality as q
from workers import wifi_worker as adapter
from workers.connectivity_worker import Reading
from workers.incidents import Occurrence
from workers.ipv4_route import Route
from workers.storage_preview import preview

PATH = ("wlan0", "192.0.2.11", "192.0.2.1")
RADIO = {
    "Nome": PATH[0],
    "IP Local da Máquina": PATH[1],
    "SSID": "=RedeReservada",
    "Endereço físico": "00:00:00:bb:cc:dd",
    "signal_percent": 78,
    "Canal": "36",
}
OK = ("ok", 3.0)


class WifiTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_linux_radio(self):
        text = "freq: 5180\nsignal: -56 dBm\ntx bitrate: 866.7 MBit/s VHT-MCS 9 80MHz\nrx bitrate: 54.0 MBit/s"
        with (
            patch.object(adapter, "WINDOWS", False),
            patch.object(
                adapter, "output", side_effect=[r"*:A\:B:36:88:WPA2:wlan0:5180 MHz", text]
            ) as call,
            patch.object(adapter.WifiWorker, "_get_independent_local_ip", return_value=PATH[1]),
        ):
            data = adapter.WifiWorker().read()
        self.assertEqual(call.call_args_list[0].args[0][-2:], ["--rescan", "no"])
        self.assertEqual(data["SSID"], "A:B")
        self.assertEqual(adapter.rssi(data), "-56 dBm")
        self.assertEqual(data["Tipo de rádio"], "802.11ac")
        self.assertEqual(data["Largura do canal"], "80MHz")
        self.assertEqual(data["Taxa de recepção (Mbps)"], "54.0")

    def test_wireless_ip_on_wired_default_and_rssi(self):
        rows = {"wlan0": [SimpleNamespace(family=socket.AF_INET, address=PATH[1])]}
        with (
            patch.object(adapter, "WINDOWS", True),
            patch.object(adapter, "output", return_value="Name : wlan0\nSSID : Rede\nSignal : 80%"),
            patch.object(adapter.psutil, "net_if_addrs", return_value=rows),
            patch.object(adapter, "active_interface", return_value=("eth0", "192.0.2.42")),
        ):
            data = adapter.WifiWorker().read()
        self.assertEqual(data["IP Local da Máquina"], PATH[1])
        self.assertEqual(adapter.rssi(data), "-60 dBm (estimado)")
        self.assertEqual(adapter.rssi(dict(data, RSSI="-54")), "-54 dBm")

    def test_route_checks(self):
        with (
            patch.object(q, "WINDOWS", False),
            patch.object(q, "current_route", return_value=Route(PATH[2], PATH[0], PATH[1], "ok")),
            patch.object(q, "active_interface", return_value=PATH[:2]) as active,
        ):
            self.assertEqual(q.verified_path(RADIO), PATH)
            active.return_value = ("eth0", PATH[1])
            self.assertIsNone(q.verified_path(RADIO))

    @unittest.skipUnless(sys.platform == "win32", "API de eco IPv4 do Windows")
    def test_windows_echo_loopback(self):
        state, value = q.windows_echo("127.0.0.1", "127.0.0.1")
        self.assertEqual(state, "ok")
        self.assertGreaterEqual(value, 0)

    def test_linux_interface_binding(self):
        with (
            patch.object(q, "WINDOWS", False),
            patch.object(
                q.subprocess, "run", return_value=SimpleNamespace(returncode=0, stdout="time=3 ms")
            ) as run,
        ):
            self.assertEqual(q.echo(PATH, PATH[2]), OK)
            self.assertIn("-I", run.call_args.args[0])
            self.assertIn("wlan0", run.call_args.args[0])

    def test_loss_and_consecutive_jitter(self):
        track = q.Track()
        for value in (OK, ("ok", 5), q.UNAVAILABLE, ("ok", 15), q.TIMEOUT, ("ok", 22)):
            track.add(value)
        t = track.stats()
        self.assertEqual((t.replies, t.missed, t.unknown, t.loss, t.jitter), (4, 1, 1, 20, 2))
        self.assertIsNone(q.Track().stats().loss)

    def test_full_session_and_memory_bound(self):
        s = q.Session()
        for i in range(240):
            b = q.TIMEOUT if not i % 2 else OK
            result = s.record(RADIO, q.Point(i * 2, 78, OK, b, tcp=True if b == q.TIMEOUT else None))
        self.assertEqual((result.rounds, len(result.samples), len(result.events)), (240, 120, 30))
        self.assertEqual(result.external.loss, 50)
        self.assertIn("TCP 443", result.assessment()[1])
        self.assertEqual(result.tcp_ok, 120)

    def test_change_and_recovery(self):
        worker = q.WifiQualityWorker()
        records = []
        worker.progress.connect(records.append)
        with (
            patch.object(q, "INTERVAL", 0),
            patch.object(q, "time") as clock,
            patch.object(
                adapter.WifiWorker, "read", side_effect=[RADIO, RADIO, dict(RADIO, SSID="Outra"), RADIO]
            ),
            patch.object(q, "verified_path", side_effect=[PATH, PATH, PATH, None, PATH, PATH, PATH]),
            patch.object(q, "echo", return_value=OK) as probe,
            patch.object(q, "dns_check", return_value=Reading(True, "Resolvido", 1)),
        ):
            clock.monotonic.side_effect = [0, 0, 1, 2, 3, 4, 5, 6, 7, 60]
            worker.run()
        self.assertEqual(probe.call_count, 6)
        self.assertEqual(records[-1].gaps, 1)
        self.assertEqual(records[-1].local.replies, 2)
        self.assertEqual(records[-1].local.unknown, 2)
        self.assertIsNone(records[-1].local.jitter)
        self.assertEqual(records[-1].local.loss, 0)

    def test_no_initial_wifi_never_probes(self):
        worker = q.WifiQualityWorker()
        errors = []
        worker.error.connect(errors.append)
        with (
            patch.object(adapter.WifiWorker, "read", return_value=RADIO),
            patch.object(q, "verified_path", return_value=None),
            patch.object(q, "echo") as probe,
        ):
            worker.run()
        self.assertEqual(errors, [q.OTHER])
        probe.assert_not_called()

    def test_cancel_continuous_and_record(self):
        view = WifiWindow()
        self.addCleanup(view.close)
        view.mode.setCurrentIndex(1)
        saved = []
        view.recorded.connect(lambda: saved.append(capture("wifi", view)))
        with (
            patch.object(adapter.WifiWorker, "read", return_value=RADIO),
            patch.object(q, "verified_path", return_value=PATH),
            patch.object(q, "echo", return_value=OK),
            patch.object(q, "dns_check", return_value=Reading(True, "Resolvido", 1)),
        ):
            view.start.click()
            try:
                for _ in range(200):
                    self.app.processEvents()
                    if view.result:
                        break
                    view.monitor_worker.wait(10)
                self.assertIsNotNone(view.result)
                view.start.click()
            finally:
                view.monitor_worker.stop()
                self.assertTrue(view.monitor_worker.wait(4000))
            self.app.processEvents()
        self.assertEqual(len(saved), 1)
        self.assertTrue(view.export_btn.isEnabled())
        self.assertTrue(view.hide_ids.isChecked())
        self.assertNotIn("RedeReservada", repr(saved))
        self.assertIn("Início", repr(saved))
        self.assertNotIn("Início", repr(capture("wifi", view, True)))

    def test_export_hidden_and_opt_in(self):
        result = q.Session().record(RADIO, q.Point(0, 78, OK, q.TIMEOUT, tcp=True))
        with tempfile.TemporaryDirectory() as folder:
            for ext in (".pdf", ".txt", ".csv"):
                path = Path(folder) / ("teste" + ext)
                wifi.export(path, result)
                data = path.read_bytes()
                if ext == ".pdf":
                    self.assertTrue(data.startswith(b"%PDF"))
                else:
                    self.assertIn(b"TCP 443", data)
                for secret in ("wlan0", "RedeReservada", PATH[1], "bb:cc:dd"):
                    self.assertNotIn(secret.encode(), data)
            wifi.export(path, result, False)
            self.assertIn("'=RedeReservada", path.read_text(encoding="utf-8-sig"))
            previous = path.read_bytes()
            with patch.object(wifi, "tables", side_effect=ValueError), self.assertRaises(ValueError):
                wifi.export(path, result)
            self.assertEqual(previous, path.read_bytes())

    def test_ranking_masks_and_pages(self):
        devices = tuple(SimpleNamespace(name="Matriz", key=key, coverage=50) for key in ("A", "B"))
        events = tuple(
            Occurrence(
                str(i),
                "B",
                "Matriz",
                "icmp" if i else "service",
                1800000000 - i,
                1800000001 - i,
                1,
                "open" if not i else "recovered",
                "privado",
            )
            for i in range(251)
        )
        ranks = ranking(devices, events)
        self.assertEqual((ranks[0].index, ranks[0].repeated, ranks[0].opened), (1, 249, 1))
        self.assertFalse(ranks[1].rows)
        report = SimpleNamespace(
            events=events, devices=devices, ranks=ranks, period=lambda utc: "Período"
        )
        center = IncidentCenter()
        self.addCleanup(center.close)
        center.display(report, False)
        self.assertEqual(center.timeline.item(0, 2).toolTip(), "privado")
        center.display(report, True)
        self.assertEqual(center.ranking.item(0, 0).text(), "Ativo 02")
        self.assertNotIn("privado", center.timeline.item(0, 2).toolTip())
        for _ in range(5):
            center.next.click()
        self.assertEqual(center.timeline.rowCount(), 1)
        center.ranking.setCurrentCell(1, 0)
        self.assertEqual(center.timeline.rowCount(), 0)

    def test_preview_read_only_matches_cutoffs(self):
        now = 1800000000
        with tempfile.TemporaryDirectory() as folder:
            self.assertEqual(sum(i.size for i in preview(folder, 7, 7, 8)), 0)
            self.assertFalse(list(Path(folder).iterdir()))
            for filename, table, field, days in (
                ("checks", "checks", "stamp", 7),
                ("history", "speedtest_history", "timestamp", 7),
                ("devices", "trend", "minute", 8),
            ):
                path = Path(folder) / (filename + ".sqlite")
                with closing(sqlite3.connect(path)) as db, db:
                    db.execute(f"CREATE TABLE {table}({field})")
                    for delta in (-60, 0, 60):
                        value = now - days * 86400 + delta
                        if filename == "history":
                            value = datetime.fromtimestamp(value).isoformat()
                        db.execute(f"INSERT INTO {table} VALUES (?)", (value,))
                    if filename == "devices":
                        db.executescript("CREATE TABLE incidents(start);INSERT INTO incidents VALUES(0)")
            before = {p: p.read_bytes() for p in Path(folder).iterdir()}
            rows = preview(folder, 7, 7, 8, now=now)
            self.assertEqual([r.expired for r in rows], [1, 1, 0, 1])
            self.assertEqual(rows[-1].total, 4)
            self.assertEqual([r.expired for r in preview(folder, 30, 0, 15, now=now)], [0, 0, 0, 0])
            self.assertEqual(before, {p: p.read_bytes() for p in Path(folder).iterdir()})
            with self.assertRaises(ValueError):
                preview(folder, 0, 0, 15)
