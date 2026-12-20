"""Diagnóstico e repetição por ID, sem acessar nenhum serviço externo."""

import io
import os
import socket
import ssl
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
from urllib.error import URLError
from urllib.request import Request

os.environ["QT_QPA_PLATFORM"] = "offscreen"

from PySide6.QtWidgets import QApplication, QDialog

import config
from ui.speed_comparison import SpeedComparison
from ui.speedtest_window import SpeedtestWindow
from workers import speedtest_worker as speed
from workers.speedtest_engine import https_transport, parallel
from workers.speedtest_engine.diagnostics import (
    Attempt,
    InvalidTransfer,
    Rejected,
    describe,
)
from workers.speedtest_engine.download_upload_service import (
    CheckedOpener,
    DownloadUploadService,
)
from workers.speedtest_engine.latency import Latency
from workers.speedtest_engine.models import PingResult, ServerInfo
from workers.speedtest_engine.server_selector import ServerSelector

SERVER = ServerInfo(
    "https://a.invalid:8443/speedtest/upload.php",
    0,
    0,
    "Cidade",
    "Brasil",
    "Provedor",
    "12955",
    "a.invalid",
)
OTHER = replace(SERVER, server_id="129550", host="b.invalid", url="https://b.invalid/upload.php")


class TransportTests(unittest.TestCase):
    def test_peak_counts_overlapping_requests_and_releases_after_failure(self):
        mock = Mock()
        mock.open.side_effect = [io.BytesIO(b"a" * 2048), Rejected(403), io.BytesIO(b"b" * 2048)]
        tracker = CheckedOpener(mock, lambda: False, None, Mock())
        first = tracker.open(Request(SERVER.url))
        with self.assertRaises(OSError):
            tracker.open(Request(SERVER.url))
        self.assertEqual(tracker.active, 1)
        second = tracker.open(Request(SERVER.url))
        self.assertEqual(tracker.peak, 2)
        for reply in (first, second):
            self.assertEqual(len(reply.read(4096)), 2048)
            reply.close()
            reply.close()
        self.assertEqual((tracker.active, tracker.peak, tracker.attempts), (0, 2, 3))

    def test_catalog_prefers_explicit_https_and_unifies_ids(self):
        def response(rows):
            xml = "".join(
                f'<server id="{num}" url="{url}" lat="0" lon="0" cc="BR"/>' for num, url in rows
            )
            return SimpleNamespace(status_code=200, content=f"<servers>{xml}</servers>".encode())

        first = response(
            [("10", "http://example.invalid:80/upload"), ("11", "https://a.invalid/upload")]
        )
        second = response(
            [
                ("10", "https://example.invalid:443/upload"),
                ("11", "http://b.invalid/upload"),
                ("12", "http://c.invalid/upload"),
            ]
        )
        with patch("workers.speedtest_engine.server_selector.requests.get", side_effect=[first, second]):
            catalog = ServerSelector().fetch_servers(
                SimpleNamespace(country="BR", lat=0, lon=0), lambda: False, expanded=True
            )
        self.assertEqual([x.server_id for x in catalog], ["10", "11", "12"])
        self.assertEqual(
            [x.url for x in catalog],
            [
                "https://example.invalid:443/upload",
                "https://a.invalid/upload",
                "https://c.invalid/upload",
            ],
        )
        self.assertEqual([x.advertised_https for x in catalog], [True, True, False])

    def test_cause_only(self):
        for exc, expected in [
            (URLError(ssl.SSLCertVerificationError("sigilo")), "TLS"),
            (URLError(socket.gaierror("sigilo")), "DNS"),
            (TimeoutError("sigilo"), "Tempo"),
            (ConnectionResetError("sigilo"), "interrompida"),
            (Rejected(429), "HTTP 429"),
            (Exception("https://sigilo.invalid/?token=local"), "HTTPS"),
        ]:
            with self.subTest(expected):
                self.assertIn(expected, describe(exc))
                self.assertNotIn("sigilo", describe(exc))

    def test_classic_does_not_hide_failure_behind_zero_rate(self):
        for failure, msg in [
            (Rejected(403), "HTTP 403"),
            (io.BytesIO(), "vazia"),
            (io.BytesIO(b"<html>login</html>"), "página"),
            (io.BytesIO(b"abc"), "incompleto"),
            (TimeoutError(), "Tempo"),
        ]:
            with self.subTest(msg):
                original = Mock()
                original.open.side_effect = [failure]
                client = SimpleNamespace(
                    _opener=original,
                    config={"threads": {"download": 1}},
                    results=SimpleNamespace(bytes_received=0),
                )

                def download(threads, client=client):
                    try:
                        stream = client._opener.open(Request(SERVER.url))
                        while stream.read(10240):
                            pass
                        stream.close()
                    except OSError:
                        pass  # O cliente clássico absorve essas exceções.
                    return 0

                client.download = download
                service = DownloadUploadService()
                with self.assertRaisesRegex(InvalidTransfer, msg):
                    service.measure(client, "download", lambda: False)
                self.assertEqual(service.failed_record["attempts"], 1)
                self.assertEqual(service.failed_record["failures"], 1)
                self.assertIs(client._opener, original)

    @patch.object(https_transport, "PersistentHTTPS")
    def test_probe_is_bounded_and_closes_on_invalid_response(self, pool):
        reply = pool.return_value.open.return_value
        reply.headers = {}
        reply.read.return_value = b"x" * 1024
        https_transport.check_download(SERVER)
        req = pool.return_value.open.call_args.args[0]
        self.assertTrue(req.full_url.startswith("https://a.invalid:8443/speedtest/random350x350.jpg?x="))
        reply.read.assert_called_once_with(1024)
        for headers, data in [
            ({"Content-Type": "text/html"}, b"X" * 1024),
            ({}, b"x"),
            ({"Content-Encoding": "gzip"}, b"X" * 1024),
            ({}, b""),
        ]:
            reply.headers, reply.read.return_value = headers, data
            with self.assertRaises(InvalidTransfer):
                https_transport.check_download(SERVER, True)
        self.assertEqual(reply.release_conn.call_count, 5)
        self.assertEqual(pool.return_value.close.call_count, 5)

    @patch.object(parallel, "PersistentHTTPS")
    def test_upload_only_accepts_confirmation(self, pool):
        reply = Mock(headers={})

        def send(request):
            self.assertEqual(request.full_url, SERVER.url)
            self.assertEqual(len(request.data.read()), 32768)
            return reply

        pool.return_value.open.side_effect = send
        reply.read.return_value = b"size=32768"
        self.assertEqual(parallel.check_upload(SERVER, lambda: False), 32768)
        reply.read.return_value = b"size=1"
        with self.assertRaisesRegex(InvalidTransfer, "upload"):
            parallel.check_upload(SERVER, lambda: False)
        self.assertEqual(pool.return_value.close.call_count, 2)


class WorkerTests(unittest.TestCase):
    def setUp(self):
        self.worker = speed.SpeedtestWorker()
        self.worker.check_only = True
        self.worker.location_service = Mock()
        self.catalog = Mock(return_value=[SERVER, OTHER])
        self.worker.server_selector.fetch_servers = self.catalog
        self.worker.ping_service = Mock()
        self.worker.ping_service.execute_icmp_ping.return_value = (None, [3, 4, 5])
        self.details, self.errors, self.checked = [], [], []
        self.worker.diagnostics.connect(self.details.append)
        self.worker.error.connect(self.errors.append)
        self.worker.checked.connect(self.checked.append)
        self.direct = self.enterContext(patch.object(speed, "direct_connection", return_value=True))
        self.download = self.enterContext(patch.object(speed, "check_download"))
        self.upload = self.enterContext(patch.object(speed, "check_upload", return_value=32768))
        self.archive = self.enterContext(patch.object(speed, "HistoryService"))
        self.engine = self.enterContext(patch.object(speed.speedtest, "Speedtest"))

    def tearDown(self):
        self.archive.assert_not_called()
        self.engine.assert_not_called()

    def test_auto_only_moves_on_after_failed_download_sample(self):
        self.download.side_effect = [Rejected(403), None]
        self.worker.run()
        self.assertEqual(self.checked, [OTHER])
        self.assertTrue(self.catalog.call_args.kwargs["expanded"])
        self.assertEqual(self.errors, [])
        self.assertEqual([a.server_id for a in self.details[0]], ["12955", "129550", "129550"])
        self.assertEqual([a.success for a in self.details[0]], [False, True, True])
        self.assertIn("403", self.details[0][0].reason)
        self.assertEqual(self.upload.call_args.args[0], OTHER)

    def test_auto_result_explains_server_change_and_real_concurrency(self):
        self.worker.check_only = False
        self.worker.save_history = False
        self.worker.streams = 8
        self.worker.ping_service.execute_icmp_ping.return_value = (
            PingResult(3, 4, 3.5, 0, 3, 3),
            [3, 4, 4],
        )
        self.download.side_effect = [Rejected(403), None]
        records = {
            key: dict(bytes=60000000, seconds=1.0, attempts=32, peak=n, limit=8, pooled=True)
            for key, n in (("download", 8), ("upload", 4))
        }
        results = []
        self.worker.result.connect(results.append)
        with (
            patch.object(speed, "ParallelHTTPS", return_value=SimpleNamespace(records=records)),
            patch.object(self.worker, "_measure", return_value=(480, Latency(3, 4))),
        ):
            self.worker.run()
        self.assertFalse(self.errors)
        result = results[0]
        self.assertEqual(result["server_id"], OTHER.server_id)
        self.assertEqual(result["skipped_ids"], (SERVER.server_id,))
        self.assertIn("pico simultâneo 4 de 8", result["details"])
        self.assertIn("pico simultâneo 8 de 8", result["details"])
        self.assertNotIn("https://", result["details"])

    def test_three_candidates_max_and_fastest_ping_first(self):
        self.catalog.return_value = [replace(SERVER, server_id=str(i)) for i in range(5)]
        self.worker.ping_service.execute_icmp_ping.side_effect = [
            (None, [i] * 3) for i in (3, 1, 4, 2, 5)
        ]
        self.download.side_effect = TimeoutError()
        self.worker.check_only = False
        self.worker.run()
        self.assertEqual([a.server_id for a in self.details[0]], ["1", "3", "0"])
        self.assertEqual(self.download.call_count, 3)
        self.assertIn("ID 0", self.errors[0])
        self.upload.assert_not_called()

    def test_manual_never_changes_server_or_repeats_location(self):
        self.worker.selected = SERVER
        self.download.side_effect = Rejected(404)
        self.worker.run()
        self.download.assert_called_once_with(SERVER, False)
        self.worker.location_service.get_location.assert_not_called()
        self.catalog.assert_not_called()
        self.upload.assert_not_called()
        self.assertIn("ID 12955", self.errors[0])
        self.assertIn("404", self.errors[0])

    def test_upload_failure_preserves_valid_download_probe(self):
        self.worker.selected = SERVER
        self.upload.side_effect = Rejected(403)
        self.worker.run()
        self.assertEqual(self.checked, [])
        self.assertEqual([a.success for a in self.details[0]], [True, False])
        self.assertIn("upload", self.errors[0])

    def test_no_proxy_bypass(self):
        self.worker.selected = SERVER
        self.direct.return_value = False
        self.worker.run()
        self.download.assert_not_called()
        self.upload.assert_not_called()
        self.assertIn("proxy", self.errors[0])

    def test_cancel_does_not_try_next_candidate(self):
        self.download.side_effect = lambda *_: self.worker.stop()
        self.worker.run()
        self.assertEqual(self.download.call_count, 1)
        self.upload.assert_not_called()
        self.assertFalse(self.checked or self.errors or self.details)


class WindowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.enterContext(patch.object(speed.SpeedtestWorker, "start"))
        self.v = SpeedtestWindow()
        self.addCleanup(self.v.deleteLater)
        self.v.populate_results(
            dict(
                historical=True,
                server="Provedor (Cidade) · ID 12955",
                server_id="12955",
                saved_date="20/12/2026 13:00",
                down_mbps=640.79,
                up_mbps=546.34,
            ),
            restore=True,
        )

    def test_pick_older_id_from_comparison_without_running_a_speed_test(self):
        v = self.v
        v.load_servers([OTHER, SERVER])
        v.server.setCurrentIndex(1)
        v.saved_records = [
            dict(v.previous, timestamp="2026-12-20T11:30:00", server_id=key, server=f"Servidor {key}")
            for key in (OTHER.server_id, SERVER.server_id)
        ]
        dialog = SpeedComparison(v)

        def choose():
            dialog.picker.setCurrentIndex(1)
            dialog.use_server.click()
            return dialog.result()

        with (
            patch("ui.speedtest_window.SpeedComparison", return_value=dialog),
            patch.object(dialog, "exec", side_effect=choose),
        ):
            v.show_comparison()
        self.assertEqual(v.server.currentData(), SERVER)
        self.assertIsNone(v.worker)

    def test_select_parallel_on_screen_and_preserve_last_reading(self):
        v = self.v
        previous = v.previous
        with (
            tempfile.TemporaryDirectory() as temp,
            patch.object(config, "CONFIG_FILE", Path(temp) / "settings.json"),
            patch.object(v.config, "config", v.config.config.copy()),
        ):
            i = v.method.findData(8)
            v.method.setCurrentIndex(i)
            v.method.activated.emit(i)
            self.assertIn("2 GB", v.lbl_status.text())
            self.assertEqual(v.config.get("speed_streams"), 8)
            v.load_servers([SERVER])
            v.server.setCurrentIndex(1)
            v.btn_start.click()
            self.assertEqual(v.worker.streams, 8)
            self.assertEqual(v.worker.selected, SERVER)
            self.assertFalse(v.method.isEnabled())
            v.on_test_finished()
            self.assertTrue(v.method.isEnabled())
            self.assertIs(v.previous, previous)

    def test_copy_includes_skipped_ids_without_endpoint_or_ip(self):
        v = self.v
        data = dict(
            timestamp="2026-12-20T11:30:00",
            server_id="17",
            server="Teste",
            location="Local",
            details="Upload · 100 MB · pico simultâneo 4 de 8",
            skipped_ids=("87", "9"),
            ip="192.0.2.7",
        )
        v.populate_results(data)
        self.assertIn("ID 87 e ID 9", v.lbl_status.text())
        self.assertIn("ID 17", v.lbl_status.text())
        self.assertIn("pico simultâneo 4 de 8", " ".join(v.transfer_summary(data)))
        self.assertNotIn("192.0.2.7", str(v.transfer_summary(data)))

    def test_exact_id_from_history(self):
        v = self.v
        self.assertFalse(v.pin.isHidden())
        v.pin.click()
        self.assertTrue(v.worker.discovery)
        v.load_servers([OTHER, SERVER])
        v.on_test_finished()
        self.assertEqual(v.server.currentData(), SERVER)
        v.probe_btn.click()
        self.assertEqual(v.worker.selected, SERVER)
        self.assertTrue(v.worker.check_only)
        v.checked_server(SERVER)
        v.on_test_finished()
        self.assertFalse(v.batch)
        v.btn_start.click()
        self.assertFalse(v.worker.check_only)
        self.assertEqual(v.worker.selected, SERVER)

    def test_missing_id_does_not_select_similar_id_or_auto(self):
        v = self.v
        v.pin.click()
        v.load_servers([OTHER])
        v.on_test_finished()
        self.assertIn("ausente", v.lbl_status.text())
        v.btn_start.click()
        self.assertIsNone(v.worker)
        v.btn_servers.click()
        v.load_servers([OTHER, SERVER])
        v.on_test_finished()
        self.assertEqual(v.server.currentData(), SERVER)

    def test_catalog_error_does_not_revert_to_auto(self):
        v = self.v
        v.pin.click()
        v.show_error("Falha de catálogo")
        v.on_test_finished()
        self.assertEqual(v.server.currentText(), "12955")
        v.btn_start.click()
        self.assertIsNone(v.worker)

    def test_retry_respects_failed_id_and_type_instead_of_history(self):
        v = self.v
        for probe in (True, False):
            with self.subTest(probe=probe):
                v.start_test(check_only=probe)
                v._server_decided(OTHER)
                error = Attempt(OTHER.server_id, "Download", "Automático", "HTTP 403", 1, 1)
                v.set_diagnostic((error,))
                v.show_error(error.line())
                v.on_test_finished()
                self.assertIn("ID 129550", v.lbl_status.text())
                self.assertIn("ID 12955.", v.diagnostic_text())
                self.assertIn("1 solicitação", v.diagnostic_text())
                with patch.object(QDialog, "exec", return_value=2):
                    v.show_diagnostic()
                self.assertEqual(v.worker.selected, OTHER)
                self.assertEqual(v.worker.check_only, probe)
                self.assertEqual(v.previous["down_mbps"], 640.79)
                v.on_test_finished()
                v.server.setCurrentIndex(0)
