"""Comparação e compartilhamento do NOC. Todos os dados são de laboratório."""

import csv
import io
import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ["QT_QPA_PLATFORM"] = "offscreen"

from PySide6.QtWidgets import QApplication, QMessageBox

import config
from reports import comparison, noc_pdf
from reports.noc import collect, csv_data, export_report, plain
from ui.devices_window import DevicesWindow
from ui.noc_window import NocWindow
from ui.settings_window import SettingsWindow
from workers import noc, profile_backup
from workers.device_history import Inventory
from workers.noc_comparison import Metric
from workers.profile_restore import restore_profile
from workers.services import Service

END = 1800000000
NAME = "Filial-Reservada"
REF = "cafe987654"
HOST = "192.0.2.41"


class Phase14(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.enterContext(patch.object(config, "CONFIG_FILE", self.root / "settings.json"))
        self.enterContext(patch.object(config.ConfigManager, "_instance", None))
        self.inv = Inventory(self.root / "database" / "devices.sqlite")
        self.inv.devices()
        self.d = self.inv.register(NAME, HOST)

    def populate(self, *, n=60, latency=(20, 30), down=(0, 0), service=None, device=None, missing=()):
        d = device or self.d
        if service:
            noc.configure(self.inv, d, Service("HTTPS", 9443))
            channel = noc.services(self.inv)[d.key][0]
        with self.inv.connect() as db:
            for period in (0, 1):
                for i in range(n):
                    minute = END - 7200 + 3600 * period + i * 60
                    if service:
                        db.execute(
                            "INSERT INTO health VALUES(?,?,?,?,?,?,?,?)",
                            (channel, minute, minute + 50, 1, "Private 9443", 2, service[period], 20),
                        )
                    if (period, i) in missing:
                        continue
                    replies = 6 if latency[period] is not None else 0
                    db.execute(
                        "INSERT INTO trend VALUES(?,?,?,?,?,?,?,?,?,?)",
                        (
                            d.key,
                            minute,
                            minute + 50,
                            "ok",
                            60,
                            down[period],
                            6,
                            replies,
                            (latency[period] or 0) * replies,
                            0,
                        ),
                    )

    def event(self, device=None):
        with self.inv.connect() as db:
            db.execute(
                "INSERT INTO noc_events VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                (
                    REF,
                    (device or self.d).key,
                    "service",
                    END - 90,
                    END - 30,
                    60,
                    1,
                    3,
                    None,
                    "HTTPS",
                    9443,
                ),
            )

    def report(self, hours=1, key=None):
        return collect(self.inv, hours, key, 99.9, now=END + 29, compare=True)

    def single(self):
        return self.report().devices[0].comparison

    def test_half_open_windows_exclude_live_minute_and_prior_history(self):
        self.populate()
        with self.inv.connect() as db:
            for stamp in (END - 7260, END):
                db.execute(
                    "INSERT INTO trend VALUES(?,?,?,?,?,?,?,?,?,?)",
                    (self.d.key, stamp, stamp, "ok", 60, 0, 6, 6, 6000, 0),
                )
        metric = self.single().latency
        self.assertEqual((metric.before, metric.after, metric.delta, metric.coverage), (20, 30, 10, 100))
        self.assertTrue(metric.worse)
        self.assertEqual(self.report().total.stats.average, (59 * 30 + 1000) / 60)

    def test_small_increase_is_not_degradation(self):
        self.populate(latency=(100, 120))
        self.assertEqual(self.single().status, "Sem piora")
        self.assertFalse(Metric(1, 5, 100, 10, True).worse)

    def test_three_indicators_at_threshold(self):
        self.populate(down=(0, 0.6), latency=(40, 50), service=(20, 19))
        r = self.single()
        self.assertEqual(r.reasons, ("Disponibilidade", "Latência", "Serviço"))
        self.assertEqual(comparison.change(r.availability, 0), "-1,00 p.p.")
        self.assertEqual(comparison.change(r.latency, 1), "+10,00 ms")
        self.assertEqual(r.service.delta, -5)

    def test_minimum_common_coverage(self):
        self.populate(n=48)
        self.assertEqual(self.single().latency.coverage, 80)
        self.assertEqual(self.single().status, "Piora")
        with self.inv.connect() as db:
            db.execute("DELETE FROM trend WHERE minute=?", (END - 7200,))
        self.assertEqual(self.single().status, "Inconclusivo")
        self.assertIsNone(self.single().latency.delta)

    def test_disjoint_gaps_are_not_treated_as_a_pair(self):
        missing = [(0, i) for i in range(8)] + [(1, i) for i in range(8, 16)]
        self.populate(missing=missing)
        m = self.single().availability
        self.assertAlmostEqual(m.coverage, 44 / 60 * 100)
        self.assertIsNone(m.delta)

    def test_no_latency_samples_during_outage(self):
        self.populate(latency=(5, None), down=(0, 60), service=(20, 20))
        result = self.single()
        self.assertIsNone(result.latency.delta)
        self.assertEqual(result.reasons, ("Disponibilidade",))
        self.assertEqual(result.service.delta, 0)

    def test_service_can_worsen_without_icmp_samples(self):
        self.populate(missing=[(1, i) for i in range(60)], service=(20, 15))
        r = self.single()
        self.assertEqual(r.reasons, ("Serviço",))
        self.assertIsNone(r.availability.delta)

    def test_changed_channel_never_reuses_previous_service(self):
        self.populate(latency=(8, 9), service=(20, 1))
        noc.configure(self.inv, self.d, Service("TCP", 80))
        self.assertEqual(self.single().status, "Parcial")
        self.assertIsNone(self.single().service.delta)

    def test_periods_and_device_filter(self):
        self.populate()
        other = self.inv.register("Outra unidade", "192.0.2.98")
        self.populate(device=other, latency=(5, 6))
        for hours in (24, 168):
            with self.subTest(hours=hours):
                r = self.report(hours, other.key)
                self.assertEqual(len(r.devices), 1)
                self.assertEqual(r.devices[0].comparison.status, "Inconclusivo")
                self.assertEqual(r.hours, hours)
        self.assertEqual(comparison.overview(self.report()), (1, 1, 0, 0))
        self.assertEqual(comparison.overview(self.report(key=other.key)), (0, 1, 0, 0))

    def test_weighted_latency_uses_replies(self):
        self.populate(latency=(10, 10))
        with self.inv.connect() as db:
            db.execute("UPDATE trend SET total_ms=600,replies=1 WHERE minute=?", (END - 60,))
        self.assertAlmostEqual(self.single().latency.after, (59 * 60 + 600) / (59 * 6 + 1))

    def test_masking_is_consistent_across_duplicate_names_and_does_not_mutate(self):
        other = self.inv.register(NAME, "192.0.2.11")
        self.populate(service=(20, 16))
        self.event(other)
        original = self.report()
        masked = original.masked()
        self.assertIs(masked.masked(), masked)
        before = [d.key for d in original.devices]
        self.assertEqual(masked.events[0].name, masked.devices[before.index(other.key)].name)
        self.assertEqual(len({d.name for d in masked.devices}), 2)
        self.assertEqual(masked.total, original.total)
        self.assertIn(NAME, plain(original).decode())
        self.assertIn("HTTPS 9443", plain(original).decode())
        for content in (repr(masked), plain(masked).decode(), csv_data(masked).decode()):
            for secret in (NAME, HOST, self.d.key, other.key, REF, REF.upper(), "HTTPS", "9443"):
                self.assertNotIn(secret, content)
        self.assertEqual(original, self.report())

    def test_csv_deltas_are_numeric_and_preserve_schema(self):
        self.populate(service=(20, 15))
        self.event()
        rows = list(
            csv.DictReader(
                io.StringIO(csv_data(self.report().masked()).decode("utf-8-sig")), delimiter=";"
            )
        )
        self.assertTrue(all(None not in row and None not in row.values() for row in rows))
        comparisons = [r for r in rows if r["Registro"] == "Comparação"]
        self.assertEqual(len(comparisons), 3)
        self.assertEqual(comparisons[-1]["Variação"], "-25")
        self.assertEqual(comparisons[-1]["Avaliação"], "Piora")
        self.assertEqual(comparisons[-1]["Equipamento"], "Ativo 01")
        self.assertTrue(all(r["Fim exclusivo UTC"] for r in comparisons))

    def test_masked_pdf_uses_filtered_input(self):
        self.event()
        r = self.report().masked()
        with patch("reports.noc_pdf.render", wraps=noc_pdf.render) as render:
            path = self.root / "safe.pdf"
            export_report(path, r)
            self.assertEqual(render.call_args.args[1], r)
            self.assertTrue(path.read_bytes().startswith(b"%PDF"))

    def test_retention_default_opt_in_and_guard(self):
        for value in (False, 7, "15", 365, None):
            self.assertEqual(config.parse_settings({"noc_days": value})["noc_days"], 8)
        self.populate(service=(20, 19))
        self.event()
        with self.inv.connect() as db:
            for days, now, expected in ((15, END + 14 * 86400, 120), (8, END + 14 * 86400, 0)):
                noc.prune(db, now, days)
                for table in ("trend", "health"):
                    self.assertEqual(db.execute(f"SELECT count(*) FROM {table}").fetchone()[0], expected)
            self.assertEqual(db.execute("SELECT count(*) FROM noc_events").fetchone()[0], 1)

    def test_settings_confirm_reduction(self):
        dialog = SettingsWindow()
        self.addCleanup(dialog.close)
        dialog.input_export_path.setText(str(self.root))
        self.assertEqual(dialog.noc_days.currentData(), 8)
        dialog.noc_days.setCurrentIndex(dialog.noc_days.findData(15))
        dialog._save_settings()
        dialog.noc_days.setCurrentIndex(dialog.noc_days.findData(8))
        with patch.object(QMessageBox, "question", return_value=QMessageBox.No):
            dialog._save_settings()
        self.assertEqual(config.ConfigManager().get("noc_days"), 15)
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
            dialog._save_settings()
        self.assertEqual(config.ConfigManager().get("noc_days"), 8)

    def test_backup_keeps_local_retention(self):
        self.populate()
        folder = self.root / "destination"
        folder.mkdir()
        (folder / "settings.json").write_text('{"noc_days":15}')
        backup = self.root / "old.ndsbak"
        pwd = "local-demo-123456"
        info = profile_backup.create_backup(self.root, backup, pwd)
        restore_profile(folder, backup, pwd, info.digest)
        self.assertEqual(json.loads((folder / "settings.json").read_text())["noc_days"], 15)

    def test_visibility_switch_updates_both_tables_and_export(self):
        self.populate(service=(20, 18))
        self.event()
        monitor = DevicesWindow(self.inv)
        panel = NocWindow()
        panel.bind(monitor)
        self.addCleanup(monitor.close)
        self.addCleanup(panel.close)

        def wait(dialog):
            deadline = time.monotonic() + 5
            while dialog.busy and time.monotonic() < deadline:
                self.app.processEvents()
                time.sleep(0.003)
            self.assertFalse(dialog.busy)
            self.assertFalse(panel.report_worker.error)

        with patch("workers.noc.time") as clock:
            clock.time.return_value = END + 12
            panel.open_report()
            d = panel.report_dialog
            wait(d)
        d.share.setChecked(True)
        self.assertEqual(d.table.item(0, 0).text(), "Ativo 01")
        self.assertEqual(d.trends.item(0, 0).toolTip(), "Ativo 01")
        self.assertIn("Piora", d.trends.item(0, 4).text())
        d.save(self.root / "example.txt")
        wait(d)
        self.assertNotIn(NAME, (self.root / "example.txt").read_text())
        d.share.setChecked(False)
        self.assertEqual(d.trends.item(0, 0).text(), NAME)
        d.close()
