"""Regressões da identidade RRT e das exportações do painel NOC."""

import csv
import io
import os
import sqlite3
import tempfile
import time
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

os.environ["QT_QPA_PLATFORM"] = "offscreen"

from PySide6.QtCore import QEvent
from PySide6.QtWidgets import QApplication, QLabel

from constants import ROUTE_NAME, ROUTE_TITLE
from reports.noc import collect, csv_data, export_report, plain
from ui.check_history import NAMES, capture
from ui.devices_window import DevicesWindow
from ui.mtr_window import MTRWindow
from ui.noc_window import NocWindow
from workers import noc
from workers.check_history import Entry, Journal
from workers.device_history import Inventory
from workers.services import Service

T = 1800000000


class Phase13(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.inv = Inventory(self.root / "devices.sqlite")
        self.inv.devices()
        self.a = self.inv.register("Filial", "192.0.2.1")
        self.b = self.inv.register("Matriz", "192.0.2.2")

    def measure(self, device, seconds, down):
        with self.inv.connect() as db:
            db.execute(
                "INSERT INTO trend VALUES(?,?,?,?,?,?,?,?,?,?)",
                (device.key, T, T, "ok", seconds, down, 10, 9, 45, int(down > 0)),
            )

    def event(self, device, key, start, end, recovered=True):
        with self.inv.connect() as db:
            db.execute(
                "INSERT INTO noc_events VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                (key, device.key, "slow", start, end, end - start, recovered, 3, 100, None, None),
            )

    def report(self, device=None, active=(), goal=99.9):
        return collect(self.inv, 1, device, goal, active, now=T)

    def test_legacy_label_is_read_without_rewriting(self):
        journal = Journal(self.root / "checks.sqlite")
        journal.query(Entry(T, "MTR", "Salto", "MTR em texto livre"), now=T)
        journal.query(Entry(T, "Traceroute", "Rota", "Detalhes"), now=T)
        items = journal.query(Entry(T, ROUTE_NAME, "Atual", "Novo"), now=T)
        self.assertEqual([e.name for e in items], ["RRT", "Traceroute", "RRT"])
        self.assertEqual(items[-1].detail, "MTR em texto livre")
        self.assertEqual(NAMES["mtr"], "RRT")
        with closing(sqlite3.connect(journal.path)) as db:
            self.assertEqual(db.execute("SELECT name FROM checks WHERE id=1").fetchone(), ("MTR",))

    def test_rrt_ui_capture_and_export(self):
        with patch("ui.mtr_window.setup_export_menu") as menu:
            page = MTRWindow()

        def dispose_graphs():
            # Termine os eventos de layout enquanto os dois PlotItems ainda têm dono.
            self.app.processEvents()
            page.close()
            page.deleteLater()
            self.app.sendPostedEvents(page, QEvent.DeferredDelete)

        self.addCleanup(dispose_graphs)
        self.assertEqual(ROUTE_TITLE, "RRT · Route in Real Time")
        self.assertIn(ROUTE_TITLE, [item.text() for item in page.findChildren(QLabel)])
        self.assertEqual(menu.call_args.args[2], ROUTE_TITLE)
        self.assertEqual(capture("mtr", page).name, "RRT")
        self.assertEqual(page.table.horizontalHeaderItem(0).text(), "Salto")

    def test_no_samples_are_not_a_perfect_sla(self):
        total = self.report().total
        self.assertEqual(total.outcome, "Sem dados")
        self.assertIsNone(total.stats.availability)
        self.assertIsNone(total.incidents.mttr)
        self.assertEqual(total.coverage, 0)
        self.assertEqual(total.cells()[5], "—")

    def test_scope_and_coverage_use_observed_seconds(self):
        self.measure(self.a, 100, 10)
        self.measure(self.b, 900, 0)
        result = self.report()
        self.assertEqual(result.total.stats.availability, 99)
        self.assertAlmostEqual(result.total.coverage, 100 * 1000 / (2 * 3540))
        self.assertEqual(self.report(self.a.key).total.stats.availability, 90)
        self.assertEqual(result.total.stats.downtime, 10)
        self.assertEqual(result.total.stats.average, 5)
        self.assertEqual(self.report(goal=99).total.outcome, "Atingida")

    def test_sla_is_not_rounded_before_comparison(self):
        self.measure(self.a, 1000, 1.01)
        r = self.report().total
        self.assertEqual(r.cells()[1], "99,90%")
        self.assertEqual(r.outcome, "Abaixo")

    def test_mttr_includes_full_recovered_event_only(self):
        self.event(self.a, "old", T - 4000, T - 3600)
        self.event(self.a, "crossing", T - 3600, T - 3500)
        self.event(self.a, "inside", T - 25, T - 5)
        self.event(self.a, "open", T - 110, T, False)
        self.event(self.b, "stopped", T - 120, T - 10, False)
        r = self.report(active=("open",))
        self.assertEqual(r.total.incidents.cells(), ("4", "2", "1", "1", "00:01:00"))
        self.assertEqual(r.categories[1][1].mttr, 60)
        self.assertEqual(self.report(self.b.key).total.incidents.mean, "—")
        self.assertEqual(r.total.stats.downtime, 0)

    def test_service_and_icmp_are_independent(self):
        self.measure(self.a, 600, 0)
        noc.configure(self.inv, self.a, Service("HTTPS", 443))
        channel = noc.services(self.inv)[self.a.key][0]
        with self.inv.connect() as db:
            db.execute(
                "INSERT INTO health VALUES(?,?,?,?,?,?,?,?)", (channel, T, T, 0, "secret", 1, 2, 5)
            )
            db.execute(
                "INSERT INTO noc_events VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                ("service", self.a.key, "service", T - 10, T, 10, 1, 2, None, "HTTPS", 443),
            )
        r = self.report()
        self.assertEqual(r.total.stats.availability, 100)
        self.assertEqual(r.total.cells()[7], "2/5")
        self.assertEqual(r.total.incidents.mttr, 10)
        self.assertNotIn(b"secret", plain(r))

    def test_selected_device_is_never_replaced_by_all(self):
        self.event(self.b, "foreign", T - 200, T)
        self.event(self.a, "own", T - 100, T)
        report = self.report(self.a.key)
        self.assertEqual(len(report.devices), 1)
        for data in (plain(report), csv_data(report)):
            self.assertNotIn(b"Matriz", data)
            self.assertNotIn(b"192.0.2.", data)
            self.assertNotIn(b"FOREIGN", data)
        self.inv.remove(self.a)
        with self.assertRaises(ValueError):
            self.report(self.a.key)

    def test_all_events_and_stable_csv_schema(self):
        with self.inv.connect() as db:
            db.executemany(
                "INSERT INTO noc_events VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                [
                    (f"e{i}", self.a.key, "slow", T - i - 15, T - i, 15, 1, 2, 100, None, None)
                    for i in range(251)
                ],
            )
        self.assertEqual(len(noc.snapshot(self.inv, 1, now=T).events), 250)
        full = self.report()
        rows = list(csv.reader(io.StringIO(csv_data(full).decode("utf-8-sig")), delimiter=";"))
        self.assertEqual(len(full.events), 251)
        self.assertEqual(len([r for r in rows if r[0] == "Incidente"]), 251)
        self.assertTrue(all(len(r) == len(rows[0]) for r in rows))
        self.assertEqual(rows[1][18], "15")
        self.assertEqual(rows[1][3], "99,9")

    def test_export_all_formats_preserves_original_snapshot(self):
        self.measure(self.a, 300, 10)
        self.event(self.a, "=unsafe", T - 10, T)
        r = self.report()
        self.inv.remove(self.a)
        for ext, signature in (("pdf", b"%PDF-"), ("csv", b"\xef\xbb\xbf"), ("txt", b"Disponibilidade")):
            out = self.root / ("report." + ext)
            export_report(out, r)
            self.assertTrue(out.read_bytes().startswith(signature))
        self.assertIn(b"'=UNSAFE", csv_data(r))
        self.assertIn(b"Filial", plain(r))

    def test_invalid_extension_or_failed_write_preserves_file(self):
        with self.assertRaises(ValueError):
            export_report(self.root / "report.exe", self.report())
        path = self.root / "existing.pdf"
        path.write_bytes(b"existing")
        with patch("reports.noc_pdf.render", side_effect=OSError) as render:
            with self.assertRaises(OSError):
                export_report(path, self.report())
        self.assertFalse(render.call_args.args[0].isOpen())
        self.assertEqual(path.read_bytes(), b"existing")
        self.assertEqual(list(self.root.glob("existing.pdf.*")), [])

    def test_preview_and_write_do_not_start_monitor(self):
        devices = DevicesWindow(self.inv)
        panel = NocWindow()
        panel.bind(devices)
        self.addCleanup(devices.close)
        self.addCleanup(panel.close)

        def wait(d):
            deadline = time.monotonic() + 5
            while d.busy and time.monotonic() < deadline:
                self.app.processEvents()
                time.sleep(0.002)
            self.assertFalse(d.busy)
            self.assertFalse(panel.report_worker.error)

        with patch.object(devices.worker, "start") as start:
            panel.open_report()
            d = panel.report_dialog
            d.reject()
            self.assertTrue(d.isVisible())
            wait(d)
            self.assertEqual(d.table.rowCount(), 2)
            path = self.root / "snapshot.pdf"
            d.save(path)
            wait(d)
            self.assertTrue(path.read_bytes().startswith(b"%PDF"))
            d.close()
            self.assertIsNone(panel.report_dialog)
            start.assert_not_called()
