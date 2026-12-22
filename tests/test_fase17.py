"""Regressões com perfis descartáveis e sem dependência de interfaces reais."""

import os
import tempfile
import time
import unittest
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

os.environ["QT_QPA_PLATFORM"] = "offscreen"
from PySide6.QtWidgets import QApplication, QMessageBox

from constants import ROUTE_NAME
from ui.check_history import ChecksWindow
from ui.incident_center import PAGE, IncidentCenter
from ui.wifi_window import WifiWindow
from workers import wifi_quality as quality
from workers import wifi_worker
from workers.check_history import (
    CONNECT,
    SPEED,
    TOOL_NAMES,
    Entry,
    Journal,
    round_entry,
)
from workers.connectivity_worker import Reading, Round
from workers.ipv4_route import Route


class WindowTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])


class HistoryTest(WindowTest):
    def setUp(self):
        path = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.store = Journal(path / "checks.sqlite", path / "history.sqlite")
        for name in [*TOOL_NAMES.values(), "MTR"]:
            self.store.query(Entry(time.time(), name, "Leitura", "Detalhe"))
        yes = Reading(True, "Respondeu", 1.0)
        self.store.query(round_entry(Round(datetime.now(), Route(state="ok"), yes, yes, yes, yes)))

    def test_every_filter_and_explicit_full_clear(self):
        for name in [*TOOL_NAMES.values(), CONNECT]:
            with self.subTest(name=name):
                before = self.store.query()
                self.assertEqual(sum(r.name == name for r in before), 2 if name == ROUTE_NAME else 1)
                self.assertEqual(self.store.query(clear=name), [r for r in before if r.name != name])
        self.store.query(Entry(time.time(), "Ping", "Teste", "Detalhe"))
        self.assertFalse(self.store.query(clear="all"))

    def test_unsupported_filter_is_rejected(self):
        before = self.store.query()
        for name in (SPEED, "MTR", "Outra"):
            with self.assertRaises(ValueError):
                self.store.query(clear=name)
            self.assertEqual(self.store.query(), before)

    def test_filter_keeps_other_entries_with_running_monitor(self):
        page = ChecksWindow()
        self.addCleanup(page.close)
        page.network = Mock(history=[], worker=object())
        page.speed = Mock(previous=None, worker=None)
        page.worker.store = self.store
        page.worker.rounds_removed.connect(page.clear_rounds)
        page.show()
        page.received(self.store.query(), False, "")
        page.picker.setCurrentText("Wi-Fi")
        self.assertEqual(page.table.rowCount(), 1)
        with patch.object(QMessageBox, "question", return_value=QMessageBox.No) as confirm:
            page.clear_btn.click()
            self.assertIn("Wi-Fi", confirm.call_args.args[2])
            self.assertTrue(page.worker.jobs.empty())
            confirm.return_value = QMessageBox.Yes
            page.clear_btn.click()
        page.picker.setCurrentText("Ping")
        page.worker.finish()
        page.worker.start()
        self.assertTrue(page.worker.wait(4000))
        self.app.processEvents()
        self.assertEqual(page.table.rowCount(), 1)
        self.assertEqual(page.entries, self.store.query())
        page.network.clear.assert_not_called()
        page.picker.setCurrentText("Wi-Fi")
        self.assertFalse(page.clear_btn.isEnabled())
        self.assertEqual(page.table.rowCount(), 0)
        self.assertTrue(any(e.name == CONNECT for e in page.entries))

    def test_failed_clear_does_not_erase_live_rounds(self):
        page = ChecksWindow()
        self.addCleanup(page.close)
        page.network = Mock(history=[], worker=None)
        page.speed = Mock(previous=None, worker=None)
        page.worker.store = self.store
        page.worker.rounds_removed.connect(page.clear_rounds)
        page.worker.submit("startup")
        page.worker.submit("clear", CONNECT)
        page.worker.finish()
        with patch.object(self.store, "query", side_effect=[self.store.query(), OSError()]):
            page.worker.start()
            self.assertTrue(page.worker.wait(4000))
            self.app.processEvents()
        page.network.clear.assert_not_called()
        self.assertIn("acessar", page.status.text())
        self.assertEqual(page.entries, self.store.query())


class WifiTest(WindowTest):
    def test_active_wifi_can_be_the_second_adapter(self):
        windows = "Nome : Wi-Fi 1\nSSID : A\nSinal : 98%\nName : Wi-Fi 2\nSSID : B\nBSSID : oculto\nSignal : 33%"
        linux = "*:A:36:98:WPA2:wlan0:5180 MHz\n*:B:1:33:WPA2:wlan1:2412 MHz"
        for parse, data, active in (
            (wifi_worker.parse_netsh, windows, "Wi-Fi 2"),
            (wifi_worker.parse_nmcli, linux, "wlan1"),
        ):
            with patch.object(wifi_worker, "active_interface", return_value=(active, "192.0.2.22")):
                radio = parse(data)
                self.assertEqual(radio["SSID"], "B")
                self.assertNotIn("BSSID", radio)
            with patch.object(wifi_worker, "active_interface", return_value=("Ethernet", "192.0.2.23")):
                self.assertEqual(parse(data)["SSID"], "A")

    def test_dns_failure_survives_later_success_without_icmp_loss(self):
        for status, expected in ((False, "Falhas"), (None, "inconclusiva")):
            session = quality.Session()
            session.record_dns(Reading(status, "Sem resposta"))
            ok = ("ok", 1.0)
            session.record({}, quality.Point(0, 77, ok, ok))
            session.record_dns(Reading(True, "Resolvido", 3))
            result = session.record({}, quality.Point(10, 77, ok, ok))
            self.assertEqual(result.external.loss, 0)
            self.assertEqual(result.assessment()[0], "warning")
            self.assertIn(expected, result.assessment()[1])
            self.assertIn("Resolvido", result.dns)

    def test_pause_hides_stale_radio_and_recovers(self):
        page = WifiWindow()
        self.addCleanup(page.close)
        radio = {"Nome": "wlan0", "SSID": "Antes", "signal_percent": 81}
        ok = ("ok", 1.0)
        session = quality.Session()
        page.show_sample(session.record(radio, quality.Point(0, 81, ok, ok)))
        gap = quality.Point(2, None, quality.UNAVAILABLE, quality.UNAVAILABLE, quality.OTHER)
        page.show_sample(session.record(radio, gap))
        self.assertEqual(page.lbl_signal_text.text(), "—")
        self.assertTrue(all(not val.text() for _, val in page.fields))
        self.assertEqual(page.radio.text(), quality.OTHER)
        page.show_sample(session.record(radio, quality.Point(4, 81, ok, ok)))
        self.assertEqual(page.lbl_signal_text.text(), "81%")
        self.assertEqual(page.result.local.loss, 0)
        self.assertIsNone(page.result.local.jitter)

    def test_unknown_reading_does_not_blame_gateway(self):
        session = quality.Session()
        session.record({}, quality.Point(0, 80, quality.TIMEOUT, ("ok", 5)))
        result = session.record({}, quality.Point(2, 80, ("ok", 5), quality.UNAVAILABLE))
        self.assertIn("inconclusivas", result.assessment()[1])


class PrivacyTest(WindowTest):
    def test_masking_preserves_current_page_only_for_same_report(self):
        center = IncidentCenter()
        self.addCleanup(center.close)
        total = 5 * PAGE + 3
        event = SimpleNamespace(
            start=1710000000,
            last=1710000001,
            kind="service",
            seconds=1,
            state="recovered",
            reason="motivo reservado",
        )
        report = SimpleNamespace(
            period=lambda utc: "1 h",
            devices=[SimpleNamespace(name="Interno", coverage=100)],
            ranks=[
                SimpleNamespace(
                    index=0, rows=list(range(total)), categories=(0, 0, total), repeated=1, opened=0
                )
            ],
            events=[event] * total,
        )
        center.display(report, False)
        for _ in range(5):
            center.next.click()
        self.assertEqual(center.timeline.rowCount(), 3)
        self.assertEqual(center.timeline.item(0, 2).toolTip(), event.reason)
        center.display(report, True)
        self.assertEqual(center.offset, 5 * PAGE)
        self.assertEqual(center.timeline.rowCount(), 3)
        self.assertNotIn("Interno", center.ranking.item(0, 0).toolTip())
        self.assertNotIn(event.reason, center.timeline.item(0, 2).toolTip())
        center.display(SimpleNamespace(**vars(report)), False)
        self.assertEqual(center.offset, 0)
        self.assertEqual(center.timeline.rowCount(), PAGE)
