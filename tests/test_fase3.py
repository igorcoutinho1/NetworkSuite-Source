"""Medição e monitor em ambiente isolado. Nenhum teste consulta serviços externos."""

import os
import time
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch
from urllib.request import OpenerDirector, Request

import speedtest

os.environ["QT_QPA_PLATFORM"] = "offscreen"

from PySide6.QtWidgets import QApplication

from ui.speedtest_window import SpeedtestWindow
from workers.speedtest_engine import https_transport as transport
from workers.speedtest_engine.models import ServerInfo
from workers.speedtest_engine.server_selector import ServerSelector
from workers.stability_worker import Stability, StabilityWorker


class TestStability(unittest.TestCase):
    def test_loss_with_backup(self):
        m = Stability()
        m.add(0, 10)
        for i in range(1, 5):
            sample = m.add(i, None, fallback=True)
            self.assertEqual((sample.state, sample.outages), ("loss", 0))
        self.assertEqual(sample.loss, 80)
        self.assertIsNone(m.add(5, 30).jitter)

    def test_outage_recovery(self):
        m = Stability()
        result = [m.add(t, None, fallback=False) for t in range(5)]
        self.assertEqual([r.state for r in result], ["checking"] * 2 + ["offline"] * 3)
        self.assertTrue(all(r.rtt is None for r in result))
        self.assertEqual(result[-1].outages, 1)
        self.assertEqual(m.add(5, 8).state, "recovered")
        for t in (6, 7, 8):
            sample = m.add(t, None, fallback=False)
        self.assertEqual(sample.outages, 2)

    def test_window_pause_and_no_ping(self):
        m = Stability(failures=2)
        m.add(0, None, fallback=False)
        self.assertEqual(m.add(10, None, fallback=False).state, "checking")
        self.assertEqual(m.add(131, 11).loss, 0)
        sample = m.add(132, None, available=False)
        self.assertEqual((sample.state, sample.loss, sample.outages), ("unavailable", 0, 0))

    def test_inclusive_thresholds_and_jitter(self):
        m = Stability(delay_ms=90, jitter_ms=20)
        self.assertEqual(m.add(0, 90).state, "slow")
        self.assertEqual(m.add(1, 70).state, "slow")
        for i in range(2, 7):
            sample = m.add(i, 70)
        self.assertEqual((sample.jitter, sample.state), (0, "normal"))

    def test_monitor_cancellation(self):
        worker = StabilityWorker()
        result = []
        worker.sample.connect(result.append)

        def cancel(*args):
            worker.stop()
            return SimpleNamespace(packet_loss=100), []

        with (
            patch.object(worker.service, "execute_icmp_ping", side_effect=cancel),
            patch("workers.stability_worker.secondary_reachable") as check,
        ):
            worker.run()
            check.assert_not_called()
        self.assertFalse(result)

    def test_monitor_unavailable(self):
        worker = StabilityWorker()
        result = []
        worker.sample.connect(result.append)
        with (
            patch.object(
                worker.service, "execute_icmp_ping", return_value=(SimpleNamespace(packet_loss=None), [])
            ),
            patch("workers.stability_worker.secondary_reachable") as check,
        ):
            worker.run()
            check.assert_not_called()
        self.assertEqual(len(result), 1)
        self.assertIsNone(result[0].loss)


class TestTransport(unittest.TestCase):
    def test_partial_rate_and_frequency(self):
        cb = Mock()
        meter = transport.PhaseMeter("upload", cb, iter([0, 0.1, 0.25]).__next__)
        meter.begin()
        meter.record(100000)
        cb.assert_not_called()
        meter.record(150000)
        cb.assert_called_once_with("upload", 8.0)

    def test_length_matches_generated_body(self):
        source = speedtest.HTTPUploaderData(65536, time.perf_counter(), 10)
        meter = Mock()
        body = transport.UploadBody(source, meter)
        self.assertEqual(len(body), len(body.read(65536)))
        self.assertEqual(len(body), sum(body.total))
        meter.record.assert_called_once_with(len(body))

    def test_origin_and_redirect(self):
        with (
            patch.object(transport.urllib3, "HTTPSConnectionPool") as create,
            patch.object(transport.ssl, "create_default_context"),
        ):
            opener = transport.PersistentHTTPS("https://a.invalid:443/upload", 3)
            pool = create.return_value
            for url in (
                "https://b.invalid/",
                "https://a.invalid:8443/",
                "http://a.invalid/",
                "https://a@a.invalid/",
            ):
                with self.assertRaises((OSError, ValueError)):
                    opener.open(Request(url))
            pool.urlopen.assert_not_called()
            resp = pool.urlopen.return_value
            resp.status = 302
            with self.assertRaises(OSError):
                opener.open(Request("https://a.invalid/upload"))
            self.assertIs(pool.urlopen.call_args.kwargs["redirect"], False)
            self.assertIs(pool.urlopen.call_args.kwargs["retries"], False)
            resp.close.assert_called_once()
            resp.release_conn.assert_called_once()

    def test_proxy_and_compatible_mode(self):
        client = SimpleNamespace(_opener=OpenerDirector())
        with patch.object(transport, "getproxies", return_value={"https": "https://example.invalid"}):
            self.assertIsNone(transport.make_transport(client, 4, True))
        self.assertIsNone(transport.make_transport(client, 4, False))

    def test_expanded_catalog(self):
        def reply(ids):
            entries = [
                f'<server id="{i}" lat="0" lon="0" cc="BR" url="https://a.invalid/upload"/>' for i in ids
            ]
            return SimpleNamespace(
                status_code=200, content=("<settings>" + "".join(entries) + "</settings>").encode()
            )

        location = SimpleNamespace(country="Brasil", lat=0, lon=0)
        with patch(
            "workers.speedtest_engine.server_selector.requests.get",
            side_effect=[reply(["2", "3"]), reply(["3", "4", "?"])],
        ) as get:
            servers = ServerSelector().fetch_servers(location, lambda: False, expanded=True)
            self.assertTrue(all(call.kwargs["allow_redirects"] is False for call in get.call_args_list))
        self.assertEqual([s.server_id for s in servers], ["2", "3", "4"])

    def test_canceled_discovery(self):
        with patch("workers.speedtest_engine.server_selector.requests.get") as get:
            self.assertFalse(ServerSelector().fetch_servers(None, lambda: True, expanded=True))
            get.assert_not_called()


class TestScreen(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.view = SpeedtestWindow()
        self.addCleanup(self.view.close)

    def servers(self):
        return [
            ServerInfo(
                "https://a.invalid/upload", 0, 0, "São José", "Brasil", "Exemplo", key, "a.invalid"
            )
            for key in ["17", "170"]
        ]

    def test_city_and_exact_id(self):
        self.view.load_servers(self.servers())
        c = self.view.server.completer()
        c.setCompletionPrefix(c.splitPath("sao jose")[0])
        self.assertEqual(c.completionCount(), 2)
        self.assertIn("São José", c.currentCompletion())
        self.view.server.setEditText("17")
        with patch("ui.speedtest_window.SpeedtestWorker.start"):
            self.view.start_test()
        self.assertEqual(self.view.worker.selected.server_id, "17")

    def test_ambiguity(self):
        self.view.load_servers(self.servers())
        self.view.server.setEditText("Exemplo")
        with patch("ui.speedtest_window.SpeedtestWorker.start") as start:
            self.view.start_test()
            start.assert_not_called()
        self.assertIn("Selecione", self.view.lbl_status.text())

    def test_four_gauges_zero_missing_and_cancel(self):
        v = self.view
        self.assertEqual(set(v.cards), {"download", "upload", "loss", "jitter"})
        self.assertIsNone(v.cards["loss"].value)
        v._reading("loss", 0)
        self.assertEqual(v.cards["loss"].value, 0)
        v._reading("download", 1250)
        self.assertEqual(v.cards["download"].ceiling, 2000)
        v.cancelling = True
        v._reading("upload", 12)
        self.assertIsNone(v.cards["upload"].value)
        v.on_test_finished()
        self.assertTrue(all(card.value is None for card in v.cards.values()))

    def test_visible_gauge_interpolates_from_zero(self):
        self.view.show()
        self.app.processEvents()
        gauge = self.view.cards["download"]
        for value in (500, 1000, 0, 250):
            gauge.set_value(value)
            anim = gauge.animation
            anim.setCurrentTime(anim.duration() // 2)
            self.assertIsInstance(anim.currentValue(), float)
            if value == 500:
                self.assertGreater(gauge.fraction, 0)
                self.assertLess(gauge.fraction, 0.5)
            anim.setCurrentTime(anim.duration())
            self.assertAlmostEqual(gauge.fraction, value / 1000)
        gauge.set_value(None)
        self.assertAlmostEqual(gauge.fraction, 0)

    def test_monitor_independent(self):
        v = self.view
        with patch("ui.speed_monitor.StabilityWorker.start"):
            v.toggle_monitor()
            self.assertFalse(v.settings_btn.isEnabled())
            self.assertTrue(v.btn_start.isEnabled())
            old = v.monitor_worker
            m = Stability()
            for i in range(124):
                v.monitor.accept_sample(m.add(i, None, fallback=False))
            self.assertEqual(len(v.monitor.graph.points), 121)
            self.assertIn("Quedas 1", v.monitor.stats.text())
            self.assertIsNone(v.cards["loss"].value)
            self.assertFalse(v.monitor.graph.grab().isNull())
            v.toggle_monitor()
            self.assertTrue(old.stopping.is_set())
            v._monitor_done()
            self.assertTrue(v.settings_btn.isEnabled())
            self.assertIsNone(v.monitor_worker)


if __name__ == "__main__":
    unittest.main()
