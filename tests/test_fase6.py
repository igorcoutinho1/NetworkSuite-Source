"""Equipamentos autorizados, dados sintéticos e bancos de teste isolados."""

import csv
import io
import os
import sqlite3
import subprocess
import tempfile
import threading
import time
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

os.environ["QT_QPA_PLATFORM"] = "offscreen"

from PySide6.QtCore import QThread
from PySide6.QtWidgets import QApplication, QMessageBox

from reports.devices import aggregate, csv_data, export_devices
from ui.devices_window import DevicesWindow
from workers import device_worker as engine
from workers.device_history import (
    MAX_DEVICES,
    Device,
    Inventory,
    Sample,
    Stats,
    Tracker,
)

BASE = 1_800_000_000
HOST = "192.0.2.10"


def sample(at, state="ok", rtt=4):
    return Sample(state, rtt if state == "ok" else None, at, BASE + at)


class TemporaryInventory(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.inv = Inventory(self.folder / "test.sqlite")
        self.assertFalse(self.inv.devices())
        self.device = self.inv.register("Escritório", HOST)
        self.track = Tracker(self.device)

    def run_sequence(self, sequence):
        readings = []
        for i, state in enumerate(sequence):
            readings.append(self.track.add(sample(10 * i, state)))
            self.inv.checkpoint([self.track])
        return readings


class TestInventory(TemporaryInventory):
    def test_devices_and_duplicate_dns(self):
        item = self.inv.register("ERP", "ERP.Example.Invalid.")
        self.assertEqual(item.host, "erp.example.invalid")
        with self.assertRaises(ValueError):
            self.inv.register("ERP novo", "erp.example.invalid")
        self.assertEqual(Inventory(self.inv.path).devices(), [self.device, item])

    def test_reject_ranges_commands_and_unusable_addresses(self):
        for host in (
            "",
            "192.0.2.1-15",
            "192.0.2.0/24",
            "*.invalid",
            "127.1",
            "999.1.1.1",
            "01.2.3.4",
            "255.255.255.255",
            "224.0.0.10",
            "0.0.0.0",
            "-t",
            "::1",
            "a|b",
            "foo..",
            "https://example.invalid",
            "host; echo",
            "0x7f000001",
            "a b",
            "erp:123",
            "192.0.2.1,192.0.2.2",
        ):
            with self.subTest(host=host), self.assertRaises(ValueError):
                Device.create("Teste", host)

    def test_reject_unsafe_labels(self):
        for name in ("", "   ", "=2+3", "<img>", "abc\nxyz", "a" * 49, "a\u202eb"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                self.inv.register(name, "outro.invalid")

    def test_limit(self):
        for n in range(MAX_DEVICES - 1):
            self.inv.register(str(n), f"host{n}.invalid")
        with self.assertRaises(ValueError):
            self.inv.register("Limite", "extra.invalid")

    def test_removal_cascades_only_for_selected(self):
        second = self.inv.register("Filial", "filial.invalid")
        self.run_sequence(["miss"] * 3)
        self.inv.remove(self.device)
        self.assertEqual(self.inv.devices(), [second])
        with self.inv.connect() as db:
            for table in ("runs", "incidents"):
                self.assertFalse(db.execute("SELECT * FROM " + table).fetchall())

    def test_indeterminate_and_isolated_loss(self):
        readings = self.run_sequence(["unknown", "ok", "miss", "ok", "miss", "miss", "unknown", "ok"])
        self.assertIsNone(readings[0].stats.availability)
        s = readings[-1].stats
        self.assertEqual((s.observed, s.availability, s.replies, s.probes), (20, 100, 3, 6))
        self.assertFalse(any(r.signal for r in readings))
        self.assertEqual(self.inv.records([self.device])[0].events, ())

    def test_alert_once_and_duration_from_first_loss(self):
        rows = self.run_sequence(["ok", "miss", "miss", "miss", "miss", "ok", "ok"])
        self.assertEqual([r.signal for r in rows], ["", "", "", "down", "", "up", ""])
        r = self.inv.records([self.device])[0]
        self.assertEqual(r.stats, Stats(60, 40, 7, 3, 12, 1))
        self.assertAlmostEqual(r.stats.availability, 100 / 3)
        self.assertEqual(
            (r.events[0].start, r.events[0].end, r.events[0].outcome),
            (BASE + 10, BASE + 50, "recovered"),
        )

    def test_gap_cannot_confirm_or_recover(self):
        self.run_sequence(["miss", "miss", "miss"])
        self.assertEqual(self.track.add(sample(600)).signal, "")
        self.inv.checkpoint([self.track])
        r = self.inv.records([self.device])[0]
        self.assertEqual(r.events[0].outcome, "interrupted")
        self.assertEqual((r.stats.observed, r.stats.downtime), (20, 20))
        self.track.add(sample(610, "miss"))
        self.track.add(sample(620, "miss"))
        self.assertEqual(self.track.add(sample(650, "miss")).misses, 1)

    def test_suspend_without_monotonic_jump(self):
        self.run_sequence(["miss", "miss"])
        result = self.track.add(replace(sample(20, "miss"), wall=BASE + 3600))
        self.assertEqual((result.misses, result.signal), (1, ""))

    def test_partial_snapshot_and_fresh_start(self):
        self.run_sequence(["miss"] * 3)
        live = self.inv.records([self.device], {(self.track.key, 1)})[0]
        self.assertEqual(live.events[0].outcome, "open")
        self.track = Tracker(self.device)
        self.track.add(sample(1800))
        self.track.add(sample(1810))
        self.inv.checkpoint([self.track])
        record = Inventory(self.inv.path).records([self.device])[0]
        self.assertEqual((record.events[0].outcome, record.stats.observed), ("interrupted", 30))
        self.assertAlmostEqual(record.stats.availability, 100 / 3)

    def test_unknown_interrupts_without_recovery(self):
        self.run_sequence(["miss"] * 3 + ["unknown", "ok"] + ["miss"] * 3)
        r = self.inv.records([self.device])[0]
        self.assertEqual([e.outcome for e in r.events], ["interrupted"] * 2)
        self.assertEqual((r.stats.downtime, r.stats.observed), (40, 50))

    def test_recheck_saved_values(self):
        with self.inv.connect() as db:
            db.execute("UPDATE devices SET host=?", ("-t",))
        with self.assertRaises(ValueError):
            self.inv.devices()


class TestProbe(unittest.TestCase):
    def test_windows_outputs(self):
        with patch.object(engine.native_tools, "WINDOWS", True):
            self.assertEqual(
                engine.classify(0, "Resposta de 127.0.0.1: bytes=32 tempo<1ms TTL=128"), ("ok", 1)
            )
            for msg in ("Esgotado o tempo limite do pedido.", "Request timed out."):
                self.assertEqual(engine.classify(1, msg + " (100% loss)")[0], "miss")
            for msg in ("General failure. (100% loss)", "host not found", ""):
                self.assertEqual(engine.classify(1, msg)[0], "unknown")

    def test_linux_outputs(self):
        with patch.object(engine.native_tools, "WINDOWS", False):
            self.assertEqual(engine.classify(0, "time=2.05 ms"), ("ok", 2.05))
            self.assertEqual(engine.classify(1, "1 transmitted, 100% packet loss")[0], "miss")
            self.assertEqual(engine.classify(2, "permission denied")[0], "unknown")

    def test_missing_binary_and_cancel(self):
        flag = threading.Event()
        with patch.object(subprocess, "Popen", side_effect=FileNotFoundError) as launch:
            self.assertEqual(engine.probe(HOST, flag).state, "unknown")
            self.assertEqual(launch.call_args.args[0][-1], HOST)
            self.assertFalse(launch.call_args.kwargs.get("shell", False))
            flag.set()
            self.assertIsNone(engine.probe(HOST, flag))
            launch.assert_called_once()

    def test_stalled_process_is_killed(self):
        with patch.object(subprocess, "Popen") as launch, patch.object(engine, "TIMEOUT", 0):
            self.assertEqual(engine.probe(HOST, threading.Event()).state, "unknown")
            launch.return_value.__enter__.return_value.kill.assert_called_once()


class TestReportsAndUi(TemporaryInventory):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def until(self, ready):
        limit = time.monotonic() + 5
        while time.monotonic() < limit:
            self.app.processEvents()
            if ready():
                return
            time.sleep(0.005)
        self.fail("A tarefa não terminou.")

    def window(self):
        view = DevicesWindow(self.inv)

        def close():
            view.worker.stop()
            for worker in (view.worker, view.storage):
                self.assertTrue(worker.wait(3000))
            self.app.processEvents()
            if view.history:
                view.history.reject()
            view.close()
            view.deleteLater()
            self.app.processEvents()

        self.addCleanup(close)
        view.show()
        self.until(lambda: not view.busy)
        return view

    def test_consolidated_is_time_weighted_and_individual_isolated(self):
        self.run_sequence(["miss"] * 3)
        other = self.inv.register("Impressora", "printer.invalid")
        track = Tracker(other)
        for i in range(9):
            track.add(sample(10 * i, rtt=6))
        self.inv.checkpoint([track])
        records = self.inv.records([self.device, other])
        self.assertEqual((aggregate(records).availability, aggregate(records).average), (80, 6))
        for ext in ("csv", "pdf", "txt"):
            path = self.folder / f"result.{ext}"
            export_devices(path, records)
            content = path.read_bytes()
            if ext == "pdf":
                self.assertTrue(content.startswith(b"%PDF"))
                self.assertIn(b"%%EOF", content)
            else:
                self.assertIn(b"printer.invalid", content)
                self.assertIn(b"80,00%", content)
                export_devices(path, records[:1])
                self.assertNotIn(b"printer.invalid", path.read_bytes())
        with self.assertRaises(ValueError):
            export_devices(self.folder / "output.exe", records)

    def test_csv_fields_and_defensive_escape(self):
        self.run_sequence(["miss"] * 3)
        r = self.inv.records([self.device])[0]
        unsafe = replace(r, device=replace(r.device, name=" =2+3"))
        rows = list(csv.reader(io.StringIO(csv_data([unsafe]).decode("utf-8-sig")), delimiter=";"))
        self.assertEqual(len(rows), 3)
        self.assertTrue(all(len(row) == len(rows[0]) for row in rows))
        self.assertTrue(rows[1][1].startswith("'"))
        self.assertEqual(rows[2][-1], "Fim da observação")

    def test_no_startup_traffic_and_notification_privacy(self):
        with patch.object(engine, "probe") as test:
            view = self.window()
            test.assert_not_called()
        self.assertTrue(view.btn_start.isEnabled())
        with patch.object(QThread, "start"):
            view.toggle()
        with (
            patch.object(view.tray, "isVisible", return_value=True),
            patch.object(view.tray, "showMessage") as msg,
        ):
            for i, state in enumerate(["miss"] * 5 + ["ok"] * 35):
                view.update_rows([self.track.add(sample(i * 10, state))], frozenset())
            self.assertEqual(msg.call_count, 2)
            self.assertNotIn(HOST, str(msg.call_args_list))
            self.assertEqual(len(view.table.cellWidget(0, 5).samples), 30)
            self.assertEqual(view.table.item(0, 2).text(), "Respondeu")
        view.stopped()

    def test_monitor_parallel_then_stop_and_restart(self):
        second = self.inv.register("Switch", "switch.invalid")
        view = self.window()
        both = threading.Barrier(2, timeout=3)

        def simultaneous(host, cancel):
            both.wait()
            return sample(0)

        with patch.object(engine, "probe", side_effect=simultaneous) as test:
            for _ in range(2):
                view.toggle()
                self.assertFalse(view.add_btn.isEnabled())
                self.until(lambda: view.numbers[1].text() == "2")
                view.toggle()
                self.until(lambda: not view.running)
        self.assertEqual(test.call_count, 4)
        self.assertEqual([r.stats.probes for r in self.inv.records([self.device, second])], [2, 2])

    def test_stop_during_probe_discards_unfinished_round(self):
        started = threading.Event()

        def held(host, stop):
            started.set()
            stop.wait(3)
            return None

        view = self.window()
        with patch.object(engine, "probe", side_effect=held):
            view.toggle()
            self.until(started.is_set)
            view.toggle()
            self.until(lambda: not view.running)
        self.assertIsNone(self.inv.records([self.device])[0].first)

    def test_storage_failure_unlocks_controls(self):
        view = self.window()
        with (
            patch.object(engine, "probe", return_value=sample(0)),
            patch.object(self.inv, "checkpoint", side_effect=sqlite3.OperationalError),
        ):
            view.toggle()
            self.until(lambda: not view.running)
        self.assertTrue(view.btn_start.isEnabled())
        self.assertIn("interrompida", view.status.text())

    def test_filter_export_and_remove_confirmation(self):
        self.run_sequence(["miss"] * 3)
        self.inv.register("Outra", "outro.invalid")
        view = self.window()
        view.open_history()
        self.until(lambda: view.history is not None)
        dialog = view.history
        self.assertEqual(len(dialog.model.events), 1)
        dialog.select.setCurrentIndex(2)
        self.assertFalse(dialog.export.isEnabled())
        dialog.select.setCurrentIndex(1)
        path = self.folder / "filter.pdf"
        view.save_report(path, dialog.subset)
        self.until(lambda: not view.busy)
        self.assertTrue(path.read_bytes().startswith(b"%PDF"))
        dialog.reject()
        view.table.selectRow(0)
        with patch.object(QMessageBox, "question", return_value=QMessageBox.No):
            view.remove()
        self.assertEqual(len(self.inv.devices()), 2)
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
            view.remove()
        self.until(lambda: not view.busy)
        self.assertEqual(view.table.rowCount(), 1)
