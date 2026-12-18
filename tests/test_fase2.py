"""Testes determinísticos, sem acesso à internet ou alterações no perfil do usuário."""

import os
import sqlite3
import tempfile
import threading
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import Mock, patch

os.environ["QT_QPA_PLATFORM"] = "offscreen"

from PySide6.QtWidgets import QApplication

from ui.speedtest_window import SpeedtestWindow
from workers import native_tools, speedtest_worker
from workers.ping_worker import PingWorker
from workers.speedtest_engine.history_service import HistoryService
from workers.speedtest_engine.latency import Latency, LatencyReport, LoadProbe
from workers.speedtest_engine.models import HistoryItem
from workers.speedtest_engine.ping_service import PingService
from workers.tracert_worker import parse_hop
from workers.wifi_worker import WifiWorker, parse_nmcli


class TestLatency(unittest.TestCase):
    def setUp(self):
        self.idle = Latency.from_samples([10, 11, 100, 9, 10])

    def test_outlier(self):
        self.assertEqual(self.idle.ms, 10)
        self.assertEqual(Latency.from_samples([5, 2, 3, 4]).ms, 3.5)

    def test_minimum(self):
        self.assertIsNone(Latency.from_samples([]).ms)
        self.assertIsNone(Latency.from_samples([2, 4]).change(self.idle))

    def test_no_baseline(self):
        report = LatencyReport(Latency(0, None), self.idle, self.idle)
        self.assertIsNone(report.upload.change(report.idle))
        self.assertIn("Poucas respostas", report.diagnosis(100, None))

    def test_direction(self):
        report = LatencyReport(self.idle, Latency(5, 8), Latency(8, 35))
        self.assertEqual(report.download.change(report.idle), -2)
        self.assertIn("25,0 ms no upload", report.diagnosis(0, 2))

    def test_idle_quality(self):
        report = LatencyReport(self.idle, self.idle, self.idle)
        self.assertIn("perda", report.diagnosis(10, 0))
        self.assertIn("Variação alta", report.diagnosis(0, 15))
        self.assertIn("Sem variação", report.diagnosis(0, 0))

    def test_probe_lifecycle(self):
        ready = threading.Event()
        finish = threading.Event()
        service = Mock()
        service.interrupt.side_effect = finish.set
        observed = []

        def sample(host, count, stopped):
            observed.append(stopped())
            ready.set()
            finish.wait(2)
            observed.append(stopped())
            return None, [8, 9, 10]

        service.execute_icmp_ping.side_effect = sample
        probe = LoadProbe(service, "server.invalid", lambda: False)
        self.assertFalse(service.execute_icmp_ping.called)
        probe.begin()
        probe.begin()
        self.assertTrue(ready.wait(2))
        self.assertEqual(probe.finish(), Latency(3, 9))
        self.assertEqual(observed, [False, True])
        self.assertFalse(probe.thread.is_alive())
        service.execute_icmp_ping.assert_called_once()

    def test_discard_late_reply(self):
        flag = threading.Event()
        with patch("subprocess.Popen") as create:

            def reply():
                flag.set()
                return "64 bytes from 192.0.2.1: time=99 ms"

            create.return_value.stdout.readline.side_effect = reply
            _, samples = PingService().execute_icmp_ping("host.invalid", 5, flag.is_set)
        self.assertEqual(samples, [])

    def test_stop_during_transfer_failure(self):
        worker = speedtest_worker.SpeedtestWorker()
        done = threading.Event()

        def fail(client, phase, cancelled, on_first):
            on_first()
            self.assertTrue(done.wait(2))
            raise ConnectionError("interrompido")

        service = Mock()
        service.execute_icmp_ping.side_effect = lambda *a: (done.set(), [])
        worker.ping_service = service
        worker.transfer_service.measure = fail
        with self.assertRaises(ConnectionError):
            worker._measure(None, "upload", "server.invalid")
        service.interrupt.assert_called_once()

    def test_history_compatibility(self):
        with (
            tempfile.TemporaryDirectory() as root,
            patch("workers.speedtest_engine.history_service.DB_FILE", Path(root) / "local.sqlite"),
        ):
            path = Path(root) / "local.sqlite"
            with closing(sqlite3.connect(path)) as db, db:
                db.execute(
                    "CREATE TABLE speedtest_history(id INTEGER PRIMARY KEY, timestamp TEXT, server_name TEXT, ping REAL, jitter REAL, download REAL, upload REAL, packet_loss REAL, version TEXT)"
                )
                db.execute("INSERT INTO speedtest_history(version) VALUES('1.4.0')")
            report = LatencyReport(self.idle, Latency(2, None), Latency(10, 24))
            item = HistoryItem("2026-12-17", "Servidor local", 10, 1, 100, 50, 0, "1.5.0", report)
            self.assertTrue(HistoryService().save_result(item))
            with closing(sqlite3.connect(path)) as db:
                self.assertEqual(db.execute("select count(*) from speedtest_history").fetchone()[0], 2)
                self.assertEqual(
                    db.execute("select * from speedtest_latency").fetchone(), (2, 10, None, 24, 5, 2, 10)
                )


class TestNative(unittest.TestCase):
    def test_commands(self):
        with patch.object(native_tools, "WINDOWS", True):
            self.assertIn("-t", native_tools.ping_command("host.invalid"))
            self.assertIn("-d", native_tools.trace_command("host.invalid", True))
        with patch.object(native_tools, "WINDOWS", False):
            self.assertIn("-O", native_tools.ping_command("host.invalid"))
            self.assertIn("-q", native_tools.trace_command("host.invalid"))

    def test_input_validation(self):
        for host in ["", "-invalid", "host name", "host.invalid:8080", "https://teste.invalid"]:
            with self.assertRaises(ValueError):
                native_tools.destination(host)

    def test_linux_ping(self):
        worker = PingWorker("host.invalid", 32, 0)
        self.assertFalse(worker._parse_line("PING teste (192.0.2.8) 32(60) bytes of data."))
        self.assertTrue(worker._parse_line("40 bytes from 192.0.2.8: icmp_seq=1 ttl=64 time=0.026 ms"))
        self.assertTrue(worker._parse_line("no answer yet for icmp_seq=2"))
        self.assertFalse(worker._parse_line("40 bytes from 192.0.2.8: icmp_seq=2 ttl=64 time=1600 ms"))
        self.assertEqual((worker.sent, worker.received, worker.lost, worker.low), (2, 1, 1, 0.026))

    def test_linux_trace(self):
        row = parse_hop("  1  192.0.2.8  0.155 ms  *  0.245 ms")
        self.assertEqual((row["ip"], row["loss"], row["avg"]), ("192.0.2.8", "33%", "0.2 ms"))
        self.assertEqual(parse_hop("  3  * * *")["avg"], "-")
        self.assertIsNone(parse_hop("traceroute to localhost"))

    def test_linux_wifi(self):
        data = parse_nmcli(":Outra:1:80:WPA2:wlan0\n*:Sala\\:rede:36:68:WPA2:wlan0")
        self.assertEqual((data["SSID"], data["Canal"], data["Sinal"]), ("Sala:rede", "36", "68"))
        self.assertEqual(parse_nmcli(":Rede:2:55:WPA2:wlan0"), {})

    def test_missing_wifi_tool(self):
        result = []
        worker = WifiWorker()
        worker.error.connect(result.append)
        with (
            patch("workers.wifi_worker.WINDOWS", False),
            patch("subprocess.check_output", side_effect=FileNotFoundError),
        ):
            worker.run()
        self.assertIn("nmcli", result[0])

    def test_frozen_environment(self):
        with (
            patch.object(native_tools, "WINDOWS", False),
            patch("sys.frozen", True, create=True),
            patch.dict(
                os.environ, {"LD_LIBRARY_PATH": "/tmp/bundle", "LD_LIBRARY_PATH_ORIG": "/usr/lib"}
            ),
        ):
            self.assertEqual(native_tools.process_options()["env"]["LD_LIBRARY_PATH"], "/usr/lib")
            self.assertEqual(os.environ["LD_LIBRARY_PATH"], "/tmp/bundle")


class TestSeries(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.view = SpeedtestWindow()
        self.view.set_interface("Ethernet", "192.0.2.1")
        self.addCleanup(self.view.close)

    def record(self, speed, server="42"):
        phase = Latency(5, 10)
        self.view.populate_results(
            dict(
                latency=LatencyReport(phase, phase, phase),
                server_id=server,
                server="Example",
                isp="Operadora",
                location="Cidade",
                distance="1 km",
                timestamp="12:00",
                down_mbps=speed,
                up_mbps=100,
                download=f"{speed} Mbps",
                upload="100 Mbps",
                loss="0%",
                jitter="2 ms",
            )
        )

    def test_batch(self):
        for value in [1, 500, 510, 520]:
            self.record(value)
        self.assertEqual(len(self.view.batch), 3)
        self.assertIn("510,00", self.view.series.text())
        self.view.copy_batch()
        text = self.app.clipboard().text()
        self.assertIn("Mediana de 3", text)
        self.assertNotIn("192.0.2.1", text)
        self.assertNotIn("Operadora", text)
        self.app.clipboard().clear()

    def test_restore_without_duplicate(self):
        self.record(100)
        self.view.show_error("Falha")
        self.assertEqual(len(self.view.batch), 1)

    def test_network_switch(self):
        self.record(100)
        self.record(110, "43")
        self.assertEqual(len(self.view.batch), 1)
        self.view.set_interface("Wi-Fi", "192.0.2.8")
        self.assertFalse(self.view.batch)
        self.assertFalse(self.view.copy.isEnabled())

    def test_network_switch_in_progress(self):
        self.view.worker = Mock(discovery=False)
        self.view.set_interface("Wi-Fi", "192.0.2.8")
        self.view.worker.stop.assert_called_once()
        self.assertTrue(self.view.cancelling)


if __name__ == "__main__":
    unittest.main()
