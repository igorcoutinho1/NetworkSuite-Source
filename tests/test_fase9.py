"""Medições sem serviços de rede, comparativos e relatórios de velocidade."""

import io
import os
import sqlite3
import tempfile
import threading
import time
import unittest
from contextlib import closing
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock, patch

os.environ["QT_QPA_PLATFORM"] = "offscreen"

from PySide6.QtWidgets import QApplication, QDialog

import config
from constants import APP_VERSION
from reports.speed import (
    Reference,
    Report,
    Sample,
    compare,
    export_speed,
    grouped,
)
from ui.speed_comparison import References, SpeedComparison
from ui.speed_monitor import MeasurementSettings
from ui.speedtest_window import SpeedtestWindow
from workers import speedtest_worker as speed
from workers.check_history import maintain_speed, recent_speed
from workers.speedtest_engine import history_service, parallel
from workers.speedtest_engine.download_upload_service import InvalidTransfer
from workers.speedtest_engine.latency import Latency, LatencyReport
from workers.speedtest_engine.models import HistoryItem, PingResult, ServerInfo

SERVER = ServerInfo(
    "https://test.invalid/speedtest/upload.php",
    0,
    0,
    "Cidade",
    "Brasil",
    "Exemplo",
    "17",
    "test.invalid",
)
METHOD = "HTTPS paralelo · 4"


class Response(io.BytesIO):
    def __init__(self, data):
        super().__init__(data)
        self.headers = {"Content-Length": str(len(data))}
        self.release_conn = Mock()


class Pool:
    def __init__(self):
        self.urls = []
        self.sizes = []
        self.close = Mock()
        self.ack = None

    def open(self, req):
        self.urls.append(req.full_url)
        if req.data is None:
            return Response(b"d" * 125000)
        size = 0
        while chunk := req.data.read(65536):
            size += len(chunk)
        if size != int(req.headers["Content-length"]):
            raise AssertionError("Tamanho incorreto")
        self.sizes.append(size)
        return Response(self.ack if self.ack is not None else f"size={size}".encode())


class TestParallel(unittest.TestCase):
    def setUp(self):
        self.pool = Pool()
        self.enterContext(patch.object(parallel, "getproxies", return_value={}))
        self.factory = self.enterContext(
            patch.object(parallel, "PersistentHTTPS", return_value=self.pool)
        )
        self.enterContext(patch.object(parallel, "MAX_REQUESTS", 6))
        self.engine = parallel.ParallelHTTPS(4)

    def test_real_concurrency_and_aggregate_rate(self):
        barrier = threading.Barrier(4, timeout=5)
        workers = set()
        original = self.pool.open

        def open_request(req):
            if threading.get_ident() not in workers:
                workers.add(threading.get_ident())
                barrier.wait()
            return original(req)

        self.pool.open = open_request
        start = Mock()
        rate = self.engine.measure(SERVER, "download", lambda: False, start)
        start.assert_called_once()
        self.assertEqual(len(workers), 4)
        self.assertEqual(len(set(self.pool.urls)), 6)
        self.assertTrue(
            all(u.startswith("https://test.invalid/speedtest/random") for u in self.pool.urls)
        )
        r = self.engine.records["download"]
        self.assertEqual(r["bytes"], 750000)
        self.assertAlmostEqual(rate * r["seconds"], 6.0)
        self.pool.close.assert_called_once()

    def test_confirmed_bytes_and_bounded_upload(self):
        with patch.object(parallel, "MAX_BYTES", 600000):
            rate = self.engine.measure(SERVER, "upload", lambda: False)
        r = self.engine.records["upload"]
        self.assertEqual(sum(self.pool.sizes), r["bytes"])
        self.assertLessEqual(r["bytes"], 600000)
        self.assertAlmostEqual(rate * r["seconds"], r["bytes"] * 8 / 1e6)

    def test_incomplete_and_invalid_uploads(self):
        for ack in (b"size=10", b"", b"<html>ok</html>", b"ok" * 5000):
            self.pool.ack = ack
            with self.assertRaises(InvalidTransfer):
                self.engine.measure(SERVER, "upload", lambda: False)
            self.assertFalse(self.engine.records)

    def test_incomplete_or_unexpected_download(self):
        for headers in (
            {"Content-Length": "5000"},
            {"Content-Type": "text/html"},
            {"Content-Encoding": "gzip"},
        ):
            reply = Response(b"data" * 500)
            reply.headers.update(headers)
            with self.assertRaises(InvalidTransfer):
                parallel.transfer(Mock(open=Mock(return_value=reply)), SERVER.url, None, lambda: None)
            reply.release_conn.assert_called_once()
            self.assertTrue(reply.closed)

    def test_cancel_and_no_results(self):
        with self.assertRaises(InterruptedError):
            self.engine.measure(SERVER, "download", lambda: True)
        self.factory.assert_not_called()
        with self.assertRaises(InterruptedError):
            self.engine.measure(SERVER, "upload", lambda: bool(self.pool.urls))
        self.pool.close.assert_called_once()
        self.assertFalse(self.engine.records)

    def test_respect_proxy_and_limits(self):
        for count in (0, True, 2, 32):
            with self.assertRaises(ValueError):
                parallel.ParallelHTTPS(count)
        with (
            patch.object(parallel, "getproxies", return_value={"https": "proxy.invalid"}),
            self.assertRaisesRegex(InvalidTransfer, "proxy"),
        ):
            self.engine.measure(SERVER, "upload", lambda: False)
        self.factory.assert_not_called()

    def test_worker_separates_engines_and_discards_partial_failure(self):
        for valid in (True, False):
            worker = speed.SpeedtestWorker(SERVER)
            worker.streams = 4
            worker.location_service = Mock()
            worker.location_service.get_location.return_value.isp = "Local"
            worker.ping_service = Mock()
            worker.ping_service.execute_icmp_ping.return_value = PingResult(2, 2, 2, 0, 3, 3), [2, 2, 2]
            worker.save_history = False
            results, errors = [], []
            worker.result.connect(results.append)
            worker.error.connect(errors.append)
            self.pool.ack = b"ok" if valid else b"size=0"
            with (
                patch.object(speed.speedtest, "Speedtest") as classic,
                patch.object(speed, "HistoryService") as store,
            ):
                worker.run()
                classic.assert_not_called()
                store.assert_not_called()
            self.assertEqual(bool(results), valid)
            self.assertEqual(bool(errors), not valid)
            if valid:
                self.assertEqual(results[0]["transport"], METHOD)
                self.assertIsNone(results[0]["saved"])
                self.assertEqual(results[0]["ping_ms"], 2)


def result(i=0, method=METHOD, server="17"):
    phase = Latency(4, 5)
    return dict(
        server="Exemplo",
        location="Cidade",
        server_id=server,
        transport=method,
        timestamp=f"2026-12-18T12:00:{i:02d}",
        down_mbps=[600, 500, 700][i],
        up_mbps=[490, 610, 550][i],
        jitter_ms=None,
        loss_pct=0,
        ping_ms=3,
        latency=LatencyReport(phase, phase, phase),
        interface="NAO_EXPORTAR",
        isp="PRIVADO",
        ip="192.0.2.2",
    )


class TestComparison(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.enterContext(patch.object(config, "CONFIG_FILE", self.folder / "prefs.json"))
        self.enterContext(patch.object(config.ConfigManager, "_instance", None))
        self.rows = tuple(Sample.from_data(result(i)) for i in range(3))
        self.ref = Reference("17", ((600, 500), (640, 560), (620, 520)))

    def test_medians_and_percent(self):
        report = Report(self.rows, 0, (500, 0), self.ref, self.rows)
        summary = report.summary()
        self.assertEqual(summary[0][1:], ("600,00", "550,00"))
        self.assertEqual(summary[2][1:], ("120,0%", "—"))
        self.assertEqual(summary[3][1:], ("620,00", "520,00"))
        self.assertEqual(summary[4][1:], ("-3,2%", "+5,8%"))
        self.assertEqual(compare((544.21, 148.60), (620.71, 601.38)), ("-12,3%", "-75,3%"))

    def test_invalid_references_and_mixed_modes(self):
        for ref in (
            Reference("20039870135", ((1, 2),)),
            Reference("", ((1, 2),)),
            Reference("17", ((1, 2), (3, 4))),
            Reference("17", ((0, 1),)),
            Reference("17", ((1, float("nan")),)),
        ):
            with self.assertRaises(ValueError):
                Report(self.rows, 0, (0, 0), ref)
        confirmed = Report(self.rows, 0, (0, 0), Reference("", ((1, 2),), True))
        self.assertIn("sem ID", confirmed.reference_note())
        for different in (
            replace(self.rows[0], server_id="18"),
            replace(self.rows[0], method="HTTPS persistente"),
        ):
            with self.assertRaises(ValueError):
                Report((*self.rows, different), 0, (0, 0), self.ref)

    def test_merged_view_does_not_duplicate_current_result(self):
        data = result()
        old = dict(data, server="Exemplo (Cidade) · ID 17", historical=True)
        groups = grouped([old, result(method="HTTPS compatível"), result(server="18")], [data])
        self.assertEqual(len(groups), 3)
        self.assertEqual(len(groups[self.rows[0].group]), 1)

    def test_metadata_legacy_privacy_and_deletion(self):
        db = self.folder / "speed.sqlite"
        with patch.object(history_service, "DB_FILE", db):
            item = HistoryItem(
                "2026-12-17T11:05:00", "Exemplo (Cidade) · ID 17", 2, 0.2, 800, 600, 0, APP_VERSION
            )
            service = history_service.HistoryService()
            self.assertTrue(service.save_result(item))
            self.assertTrue(
                service.save_result(
                    replace(
                        item,
                        method=METHOD,
                        server_id="17",
                        download_bytes=10000,
                        upload_bytes=8000,
                        download_seconds=1,
                        upload_seconds=2,
                    )
                )
            )
        a, b = recent_speed(db)
        self.assertEqual(a.data["transport"], METHOD)
        self.assertEqual(a.data["upload_bytes"], 8000)
        self.assertEqual(b.data["server_id"], "17")
        self.assertEqual(b.data["transport"], "Modo não registrado")
        maintain_speed(db, 0, clear=True)
        with closing(sqlite3.connect(db)) as conn:
            self.assertEqual(conn.execute("SELECT count(*) FROM speedtest_method").fetchone()[0], 0)

    def test_export_formats_and_csv_formula(self):
        sample = replace(self.rows[0], server=" =SUM(1;1)".strip())
        report = Report((sample,), 0, (600, 500), self.ref)
        for ext in ("txt", "csv", "pdf"):
            target = self.folder / ("speed." + ext)
            export_speed(target, report)
            data = target.read_bytes()
            if ext == "pdf":
                self.assertTrue(data.startswith(b"%PDF"))
                continue
            text = data.decode("utf-8-sig")
            self.assertIn("Speedtest.net", text)
            self.assertNotIn("NAO_EXPORTAR", text)
            self.assertNotIn("PRIVADO", text)
            self.assertNotIn("192.0.2.2", text)
            if ext == "csv":
                self.assertIn("'=SUM", text)

    def test_reference_form_uses_id_and_accepts_decimal_point(self):
        dlg = References(None, self.rows[0], Reference())
        self.addCleanup(dlg.close)
        dlg.inputs[0][0].setValue(700)
        down, up = dlg.inputs[1]
        self.assertEqual(down.valueFromText("620.71"), 620.71)
        self.assertEqual(up.valueFromText("601,38"), 601.38)
        down.setValue(620.71)
        up.setValue(601.38)
        dlg.id_input.setText("18")
        dlg.apply()
        self.assertNotEqual(dlg.result(), QDialog.Accepted)
        self.assertFalse(config.CONFIG_FILE.exists())
        dlg.id_input.setText("17")
        dlg.apply()
        self.assertEqual(dlg.result(), QDialog.Accepted)
        self.assertEqual(config.ConfigManager().get("plan_down"), 700)
        self.assertNotIn("620", config.CONFIG_FILE.read_text(encoding="utf-8"))

    def test_pin_and_only_exact_numeric_id(self):
        view = SpeedtestWindow()
        self.addCleanup(view.close)
        view._server_decided(SERVER)
        view.previous = result()
        view.on_test_finished()
        self.assertFalse(view.pin.isHidden())
        view.pin.click()
        self.assertEqual(view.server.currentData(), SERVER)
        view.server.setEditText("1")
        with patch.object(speed.SpeedtestWorker, "start") as start:
            view.start_test()
            start.assert_not_called()

    def test_mode_persisted_without_mixing_batch(self):
        v = SpeedtestWindow()
        self.addCleanup(v.close)
        settings = MeasurementSettings(v)
        settings.method.setCurrentIndex(settings.method.findData(4))
        settings.save()
        self.assertEqual(config.ConfigManager().get("speed_streams"), 4)
        v.set_interface("Local", "192.0.2.2")
        for i in range(3):
            v._remember(result(i))
        self.assertEqual(len(v.batch), 3)
        v._remember(result(method="HTTPS persistente"))
        self.assertEqual(len(v.batch), 1)

    def test_chart_selection_empty_and_async_export(self):
        view = SpeedtestWindow()
        self.addCleanup(view.close)
        empty = SpeedComparison(view)
        self.assertFalse(empty.export.isEnabled())
        empty.close()
        view.batch.extend(result(i) for i in range(3))
        dialog = SpeedComparison(view)
        self.addCleanup(dialog.close)
        dialog.show()
        self.app.processEvents()
        self.assertTrue(dialog.report.batch)
        dialog.pick_row(2)
        self.assertFalse(dialog.report.batch)
        self.assertEqual(dialog.report.current.stamp, result(0)["timestamp"])
        for i in (0, 1, 2):
            dialog.mode.setCurrentIndex(i)
            self.assertFalse(dialog.grab().isNull())
        path = self.folder / "result.pdf"
        dialog.save(path)
        dialog.reject()
        until = time.monotonic() + 10
        while dialog.task and time.monotonic() < until:
            self.app.processEvents()
            time.sleep(0.005)
        self.assertIsNone(dialog.task)
        self.assertTrue(path.read_bytes().startswith(b"%PDF"))
        self.assertFalse(dialog.isVisible())
