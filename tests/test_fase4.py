"""Monitoramento sintético, sem acesso externo ou gravação no perfil real."""

import csv
import os
import sqlite3
import tempfile
import time
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

os.environ["QT_QPA_PLATFORM"] = "offscreen"
from PySide6.QtWidgets import QApplication

from reports.stability import duration, export_session, percent
from ui.speed_monitor import MonitorPanel
from ui.stability_dialog import HistoryDialog
from workers.stability_history import Archive, Recorder
from workers.stability_worker import Stability, StabilityWorker

START = 1797600000


def timeline(probes, limit=3):
    model = Stability(failures=limit)
    recorder = Recorder(limit)
    for t, rtt in probes:
        sample = model.add(t, rtt, fallback=False)
        recorder.add(sample, START + t)
    return recorder


def typical():
    return timeline((t, None if 2 <= t < 5 else 11) for t in range(11)).finish()


class TestAccounting(unittest.TestCase):
    def test_first_failure_and_recovery(self):
        s = typical()
        self.assertEqual(
            (s.observed, s.downtime, s.outages, s.missed, s.availability), (10, 3, 1, 3, 70)
        )
        self.assertEqual((s.events[0].begin, s.events[0].end, s.events[0].outcome), (2, 5, "recovered"))

    def test_no_sample_no_availability(self):
        self.assertIsNone(Recorder(3).finish())
        self.assertIsNone(timeline([(2, 7)]).finish().availability)
        self.assertIsNone(timeline([(0, None), (1, None)]).finish().availability)
        self.assertEqual(percent(None), "—")

    def test_short_failure_excluded(self):
        s = timeline([(2, 9), (4, None), (5, None), (7, 9), (9, 10)]).finish()
        self.assertEqual((s.unknown, s.observed, s.outages, s.availability), (3, 4, 0, 100))

    def test_stops_without_recovery(self):
        s = timeline([(0, None), (3, None), (6, None), (9, None)]).finish()
        self.assertEqual((s.downtime, s.availability, s.outages), (9, 0, 1))
        self.assertEqual(s.events[0].outcome, "interrupted")

    def test_gap_does_not_bridge_two_outages(self):
        s = timeline(
            [(0, None), (2, None), (4, None), (80, None), (82, None), (84, None), (87, 11)]
        ).finish()
        self.assertEqual((s.unknown, s.downtime, s.outages), (76, 11, 2))
        self.assertEqual([e.outcome for e in s.events], ["interrupted", "interrupted", "recovered"])

    def test_tcp_success_or_slow_response(self):
        model = Stability()
        recorder = Recorder(3)
        for t, rtt in enumerate((120, None, None, None, None, 160)):
            recorder.add(model.add(t, rtt, fallback=True), START + t)
        s = recorder.finish()
        self.assertEqual((s.availability, s.missed, len(s.events)), (100, 4, 0))

    def test_limit_and_elapsed(self):
        s = timeline([(0, 8), (3, None), (4, None), (5, 9), (6, 10)], limit=2).finish()
        self.assertEqual(s.downtime, 2)
        self.assertAlmostEqual(s.availability, 100 * 4 / 6)
        self.assertEqual(duration(25 * 3600 + 30), "25:00:30")
        self.assertEqual(percent(99.9999), ">99,99%")


class TestFiles(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.db = Archive(self.folder / "events.sqlite")

    def test_sessions_separate_and_checkpoint(self):
        self.assertEqual(self.db.entries(), [])
        rec = timeline([(0, None), (1, None), (2, None)])
        partial = rec.session
        self.db.save(partial)
        loaded = self.db.load(partial.key)
        self.assertFalse(loaded.closed)
        self.assertEqual(loaded.events[0].outcome, "interrupted")
        self.db.save(rec.finish())
        s = typical()
        self.db.save(s)
        self.assertEqual(len(self.db.entries()), 2)
        self.assertEqual(self.db.load(s.key), s)
        self.assertEqual(self.db.load(rec.key), rec.session)
        with closing(sqlite3.connect(self.db.path)) as db:
            self.assertEqual(
                {row[1] for row in db.execute("PRAGMA table_info(sessions)")},
                {"key", "started", "elapsed", "threshold", "probes", "missed", "events", "closed"},
            )

    def test_corrupt_local_data(self):
        s = typical()
        self.db.save(s)
        with closing(sqlite3.connect(self.db.path)) as db, db:
            db.execute("UPDATE sessions SET events=?", ('[[1,9999,"down","open"]]',))
        with self.assertRaises(ValueError):
            self.db.load(s.key)

    def test_storage_failure_keeps_monitor(self):
        worker = StabilityWorker(save=True)
        session = typical()
        received = []
        worker.summary.connect(received.append)
        with patch.object(worker.archive, "save", side_effect=sqlite3.OperationalError):
            worker._publish(session)
        self.assertIsNone(worker.archive)
        self.assertEqual(received, [session])

    def test_memory_only(self):
        worker = StabilityWorker(save=False)
        with patch.object(Archive, "save") as save:
            worker._publish(typical())
            save.assert_not_called()

    def test_export_with_and_without_events(self):
        for s in [typical(), timeline([(0, 15), (5, 14)]).finish()]:
            csvfile = self.folder / "sessao.csv"
            txtfile = self.folder / "sessao.txt"
            export_session(csvfile, s)
            export_session(txtfile, s)
            with csvfile.open(encoding="utf-8-sig", newline="") as f:
                header, record = list(csv.reader(f, delimiter=";"))
            self.assertEqual(len(header), len(record))
            self.assertEqual(record[3], percent(s.availability))
            self.assertEqual(record[-1], "3,000" if s.outages else "")
            self.assertIn(percent(s.availability), txtfile.read_text(encoding="utf-8"))
        with self.assertRaises(ValueError):
            export_session(self.folder / "invalid.exe", typical())


class TestDialog(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        dbpatch = patch("workers.stability_history.DATABASE", self.folder / "test.sqlite")
        dbpatch.start()
        self.addCleanup(dbpatch.stop)
        self.panel = MonitorPanel()

    def wait(self, dialog):
        deadline = time.monotonic() + 10
        while dialog.task and time.monotonic() < deadline:
            self.app.processEvents()
            time.sleep(0.004)
        self.assertIsNone(dialog.task)

    def test_empty_history_and_live(self):
        dialog = HistoryDialog(self.panel)
        self.wait(dialog)
        self.assertFalse(dialog.format_btn.isEnabled())
        self.panel.summary(typical())
        self.assertTrue(dialog.format_btn.isEnabled())
        self.assertEqual(dialog.fields[0][1].text(), "70,00%")
        self.assertEqual(dialog.rows.rowCount(dialog.rows.index(-1, -1)), 1)
        dialog.reject()

    def test_reopen_and_export_pdf(self):
        Archive().save(typical())
        dialog = HistoryDialog(self.panel)
        self.wait(dialog)
        self.assertEqual(dialog.session.outages, 1)
        target = self.folder / "teste.pdf"
        dialog.save(target, dialog.session)
        self.wait(dialog)
        self.assertTrue(target.read_bytes().startswith(b"%PDF"))
        self.assertIn("salvo", dialog.status.text())
        dialog.reject()

    def test_close_during_load(self):
        dialog = HistoryDialog(self.panel)
        dialog.reject()
        self.wait(dialog)
        self.assertFalse(dialog.isVisible())
