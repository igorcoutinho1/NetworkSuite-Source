"""Seleção regional, checagem da porta anunciada e fluxo sem intervenção."""

import io
import os
import ssl
import unittest
from dataclasses import replace
from http.client import IncompleteRead
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlsplit

os.environ["QT_QPA_PLATFORM"] = "offscreen"

from PySide6.QtWidgets import QApplication

from reports.speed import Reference
from ui.speedtest_window import SpeedtestWindow
from workers import speedtest_worker as speed
from workers.speedtest_engine import automatic, https_transport, parallel
from workers.speedtest_engine.diagnostics import InvalidTransfer, Rejected, describe
from workers.speedtest_engine.models import LocationInfo, PingResult, ServerInfo
from workers.speedtest_engine.server_selector import ServerSelector, city_key

LOCATION = LocationInfo("", "Cliente", "", "Marília", "SP", "BR", -22.2, -49.9, "")
NEAR = ServerInfo(
    "https://local.invalid:8080/speedtest/upload.php",
    -22.2,
    -49.9,
    "Marilia - SP",
    "Brasil",
    "Provedor",
    "12955",
    "local.invalid",
)
FAR = replace(
    NEAR,
    server_id="15025",
    host="regional.invalid",
    name="Lins",
    url="https://regional.invalid:8443/speedtest/upload.php",
    distance=64,
)


def no():
    return False


def reply(rows):
    return Mock(status_code=200, content=b"[]", json=Mock(return_value=rows))


def entry(server):
    return dict(
        url=server.url,
        host=server.host,
        lat=server.lat,
        lon=server.lon,
        name=server.name,
        sponsor=server.sponsor,
        id=int(server.server_id),
        cc="BR",
    )


class CatalogTests(unittest.TestCase):
    def test_city_not_found_in_regional_list_queries_normalized_city_and_merges(self):
        self.assertEqual(city_key(" MARÍLIA, SP "), "marilia")
        first = reply([entry(FAR)])
        second = reply([entry(NEAR), entry(FAR)])
        selector = ServerSelector()
        with (
            patch(
                "workers.speedtest_engine.server_selector.requests.get", side_effect=[first, second]
            ) as get,
            patch.object(selector, "fetch_servers", return_value=[FAR]),
        ):
            result = selector.combined(LOCATION, no)
        self.assertEqual([s.server_id for s in result], ["12955", "15025"])
        params = get.call_args.kwargs["params"]
        self.assertEqual(params["search"], "marilia")
        self.assertFalse(get.call_args.kwargs["allow_redirects"])
        self.assertNotIn("Cliente", str(params))

    def test_bad_data_and_private_targets_do_not_become_candidates(self):
        rows = [
            dict(entry(NEAR), url=u)
            for u in (
                "https://127.0.0.1/upload.php",
                "https://10.0.0.1/speedtest/upload.php",
                "https://[::1]/upload.php",
                "ftp://bad.invalid/u",
                "https://a@b.invalid/upload.php",
                "https://bad.invalid:99999/u",
                "https://localhost/upload.php",
            )
        ]
        rows.extend([None, {}, dict(entry(NEAR), https_functional=False), dict(entry(NEAR), cc="DE")])
        with patch("workers.speedtest_engine.server_selector.requests.get", return_value=reply(rows)):
            self.assertEqual(ServerSelector().regional(LOCATION, no), [])

    def test_secure_url_wins_and_preserves_only_advertised_port(self):
        row = dict(entry(NEAR), url="http://other.invalid:80/upload.php", url_https=NEAR.url)
        with patch("workers.speedtest_engine.server_selector.requests.get", return_value=reply([row])):
            found = ServerSelector().regional(LOCATION, no)
        self.assertEqual(automatic.port(found[0]), 8080)
        self.assertEqual(found[0].url, NEAR.url)

    def test_missing_location_uses_regional_order_not_arbitrary_worldwide_xml(self):
        selector = ServerSelector()
        with (
            patch.object(selector, "regional", return_value=[NEAR]),
            patch.object(selector, "fetch_servers") as xml,
        ):
            self.assertEqual(selector.combined(None, no), [NEAR])
        xml.assert_not_called()

    def test_legacy_catalog_survives_json_service_failure(self):
        selector = ServerSelector()
        with (
            patch(
                "workers.speedtest_engine.server_selector.requests.get",
                return_value=Mock(status_code=503),
            ),
            patch.object(selector, "fetch_servers", return_value=[FAR, NEAR]),
        ):
            self.assertEqual(selector.combined(LOCATION, no), [NEAR, FAR])

    def test_recent_id_must_exist_in_new_list(self):
        self.assertEqual(automatic.shortlist([NEAR], LOCATION, "777777"), [[NEAR]])
        self.assertEqual(automatic.shortlist([FAR, NEAR], LOCATION, "")[0], [NEAR])
        self.assertIn(NEAR, automatic.shortlist([FAR, NEAR], replace(LOCATION, city="Lins"), "12955")[0])


class AutomaticTests(unittest.TestCase):
    def setUp(self):
        self.down = self.enterContext(patch.object(automatic, "check_download"))
        self.up = self.enterContext(patch.object(automatic, "check_upload", return_value=32768))
        self.attempts = []

    def choose(self, cancelled=no):
        return automatic.choose([FAR, NEAR], LOCATION, "", cancelled, Mock(), self.attempts)

    def test_city_first_download_and_upload_without_icmp(self):
        self.assertEqual(self.choose(), NEAR)
        self.down.assert_called_once_with(NEAR, True)
        self.assertEqual(self.up.call_args.args[0], NEAR)
        self.assertIn("TCP 8080", self.attempts[0].line())

    def test_tls_error_does_not_trigger_http_or_report_blocked_port(self):
        error = ssl.SSLCertVerificationError("segredo")
        error.verify_code = 62
        self.down.side_effect = [error, None]
        self.assertEqual(self.choose(), FAR)
        self.assertEqual([c.args[0].url for c in self.down.call_args_list], [NEAR.url, FAR.url])
        self.assertIn("divergente", self.attempts[0].line())
        self.assertNotIn("segredo", self.attempts[0].line())
        self.assertNotIn("bloque", self.attempts[0].line())
        self.assertIn("recusada", describe(ConnectionRefusedError()))

    def test_wrong_upload_then_timeout_uses_only_fixed_edge(self):
        self.down.side_effect = [None, TimeoutError(), None]
        self.up.side_effect = [Rejected(403), 32768]
        chosen = self.choose()
        self.assertEqual(chosen.url, "https://speed.cloudflare.com/__up")
        self.assertEqual([a.port for a in self.attempts], [8080, 8443, 443])
        self.assertEqual(self.attempts[0].phase, "Upload")
        self.assertIn("403", self.attempts[0].reason)
        self.assertIn("Tempo", self.attempts[1].reason)
        self.assertTrue(self.attempts[-1].success)

    def test_truncated_response_does_not_abort_selection(self):
        self.down.side_effect = [IncompleteRead(b"private"), None]
        self.assertEqual(self.choose(), FAR)
        self.assertEqual(self.attempts[0].reason, "Resposta incompleta")
        self.assertEqual(self.up.call_count, 1)

    def test_all_down_no_result(self):
        self.down.side_effect = ConnectionRefusedError()
        with self.assertRaises(InvalidTransfer):
            self.choose()
        self.assertEqual(self.down.call_count, 3)
        self.up.assert_not_called()
        self.assertFalse(any(a.success for a in self.attempts))

    def test_cancel_no_next_service(self):
        self.down.side_effect = TimeoutError()
        with self.assertRaises(InterruptedError):
            self.choose(lambda: self.down.call_count > 0)
        self.down.assert_called_once()
        self.up.assert_not_called()

    def test_geo_offline_routes_one_test_not_two(self):
        w = speed.SpeedtestWorker()
        w.automatic = True
        w.save_history = False
        w.location_service = Mock()
        w.location_service.get_location.side_effect = ConnectionError()
        w.server_selector = Mock()
        w.server_selector.combined.return_value = []
        w.ping_service = Mock()
        w.ping_service.execute_icmp_ping.return_value = (PingResult(None, None, None, None, 0, 0), [])
        results = []
        errors = []
        w.result.connect(results.append)
        w.error.connect(errors.append)
        with (
            patch.object(speed, "direct_connection", return_value=True),
            patch.object(speed, "ParallelHTTPS") as engine,
            patch.object(speed, "HistoryService") as history,
            patch.object(speed.speedtest, "Speedtest") as classic,
        ):
            engine.return_value.measure.side_effect = [701.2, 555.4]
            engine.return_value.records = {
                p: dict(bytes=123456, seconds=1, attempts=3, pooled=True) for p in ("download", "upload")
            }
            w.run()
        self.assertEqual(errors, [])
        self.assertEqual(results[0]["server_id"], "CF")
        self.assertEqual(results[0]["port"], 443)
        self.assertEqual(engine.call_args.args[0], 8)
        self.assertEqual(engine.return_value.measure.call_count, 2)
        self.assertIsNone(results[0]["ping_ms"])
        self.assertNotIn("inf", results[0]["distance"])
        classic.assert_not_called()
        history.assert_not_called()

    def test_system_proxy_is_preserved(self):
        w = speed.SpeedtestWorker()
        w.automatic = True
        w.server_selector = Mock()
        w.server_selector.combined.return_value = [NEAR]
        w.server_selector.get_best_servers.return_value = [NEAR]
        w.ping_service = Mock()
        w.ping_service.execute_icmp_ping.return_value = (None, [2, 2])
        with patch.object(speed, "direct_connection", return_value=False):
            self.assertEqual(w._choose(LOCATION), NEAR)
        self.assertEqual(w.streams, 0)
        self.down.assert_not_called()
        self.up.assert_not_called()


class EdgeTests(unittest.TestCase):
    def response(self, data):
        reply = io.BytesIO(data)
        reply.headers = {"cf-ray": "laboratorio", "Content-Length": str(len(data))}
        reply.release_conn = Mock()
        return reply

    def test_fallback_uses_actual_received_bytes(self):
        pool = Mock()

        def respond(request):
            url = urlsplit(request.full_url)
            self.assertEqual(url.hostname, "speed.cloudflare.com")
            if request.data is None:
                self.assertEqual(url.path, "/__down")
                size = int(parse_qs(url.query)["bytes"][0])
                return self.response(b"z" * size)
            self.assertEqual(url.path, "/__up")
            while request.data.read():
                pass
            return self.response(b"")

        pool.open.side_effect = respond
        with (
            patch.object(parallel, "getproxies", return_value={}),
            patch.object(parallel, "PersistentHTTPS", return_value=pool),
            patch.object(https_transport, "PersistentHTTPS", return_value=pool),
            patch.object(parallel, "MAX_REQUESTS", 2),
        ):
            https_transport.check_download(automatic.edge(), True)
            self.assertEqual(parallel.check_upload(automatic.edge(), no), 32768)
            w = parallel.ParallelHTTPS(1)
            for phase in ("download", "upload"):
                rate = w.measure(automatic.edge(), phase, no)
                record = w.records[phase]
                self.assertAlmostEqual(rate * record["seconds"], 8 * record["bytes"] / 1e6)
                self.assertGreater(record["bytes"], 0)

    def test_reject_partial_or_portal(self):
        for data in (b"x" * 1024, b"<html>login</html>"):
            with self.assertRaises(InvalidTransfer):
                parallel.transfer(
                    Mock(open=Mock(return_value=self.response(data))),
                    https_transport.EDGE_DOWNLOAD,
                    None,
                    no,
                    edge_size=2048,
                )
        with self.assertRaises(ValueError):
            Reference("", ((800, 600),), True).validate("CF")


class OneClickTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_one_click_without_classic_or_server_choices(self):
        v = SpeedtestWindow()
        self.addCleanup(v.close)
        v.saved_records = [{"ping_ms": 20, "server_id": "15025"}, {"ping_ms": 2, "server_id": "12955"}]
        self.assertTrue(v.options.isHidden())
        self.assertTrue(v.method.isHidden())
        with patch.object(speed.SpeedtestWorker, "start"):
            v.btn_start.click()
            self.assertTrue(v.worker.automatic)
            self.assertEqual(v.worker.recent_id, "12955" if v.config.get("save_speed") else "")
            self.assertIsNone(v.worker.selected)
            self.assertFalse(v.manual.isEnabled())
            v.on_test_finished()
            v.manual.click()
            v.load_servers([NEAR])
            v.server.setCurrentIndex(1)
            v.btn_start.click()
            self.assertEqual(v.worker.selected, NEAR)
            self.assertFalse(v.worker.automatic)
            v.on_test_finished()
            v.manual.click()
            v.btn_start.click()
            self.assertIsNone(v.worker.selected)
            self.assertTrue(v.worker.automatic)
