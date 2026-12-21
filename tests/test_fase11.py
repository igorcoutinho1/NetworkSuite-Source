"""Backup e restauração com dados sintéticos, sem tocar no perfil do usuário."""

import json
import os
import sqlite3
import tempfile
import time
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

os.environ["QT_QPA_PLATFORM"] = "offscreen"

from PySide6.QtWidgets import QApplication, QLineEdit, QMessageBox

from ui.backup import BackupDialog, BackupPanel, RestoreRequest
from workers import noc
from workers import profile_backup as backup
from workers import profile_restore as restore
from workers.check_history import Entry, Journal, recent_speed
from workers.device_history import Inventory, Sample, Tracker
from workers.incidents import Rules, Watch
from workers.profile_backup import BackupError, create_backup, read_backup
from workers.profile_restore import backup_path, profile_session, restore_profile
from workers.services import Health, Service
from workers.speedtest_engine import history_service
from workers.speedtest_engine.latency import Latency, LatencyReport
from workers.speedtest_engine.models import HistoryItem
from workers.stability_history import Archive, Interval, Session

PASSWORD = "Cópia de teste 2026"


class ProfileTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.root = self.base / "perfil"
        self.path = backup_path(self.root)
        self.settings = self.root / "settings.json"
        self.settings.write_text(
            json.dumps(dict(plan_down=800, lookup_public_ip=False)), encoding="utf-8"
        )
        self.other = self.base / "outro"
        self.other.mkdir()
        self.local = self.other / "settings.json"
        self.local.write_text(
            json.dumps(dict(plan_down=250, export_path=str(self.base))), encoding="utf-8"
        )
        self.original = self.local.read_bytes()

    def create(self):
        return create_backup(self.root, self.path, PASSWORD)

    def restore(self, preview):
        return restore_profile(self.other, self.path, PASSWORD, preview.digest)

    def populate(self):
        db = self.root / "database"
        now = time.time()
        inv = Inventory(db / "devices.sqlite")
        inv.devices()
        device = inv.register("Switch do laboratório", "192.0.2.5")
        noc.configure(inv, device, Service("HTTPS", 443))
        channel = noc.services(inv)[device.key][0]
        track = Tracker(device)
        watch = Watch(Rules(), Service("HTTPS", 443))
        for i, state in enumerate(("miss", "miss", "miss", "ok")):
            track.add(Sample(state, 3 if state == "ok" else None, i * 10, now + i * 10))
            health = Health(i == 3, "Teste")
            track.service_result = (channel, health)
            track.changes = watch.observe(track.previous, health, 20)
            inv.checkpoint([track])
        Journal(db / "checks.sqlite").query(Entry(now, "Ping", "Resumo", "Verificação privada"))
        phase = Latency(5, 3)
        item = HistoryItem(
            datetime.now().isoformat(),
            "Exemplo · ID 17",
            3,
            1,
            701,
            502,
            0,
            "1.13.2",
            LatencyReport(phase, phase, phase),
            "HTTPS paralelo · 8",
            "17",
        )
        with patch.object(history_service, "DB_FILE", db / "history.sqlite"):
            self.assertTrue(history_service.HistoryService().save_result(item))
        Archive(db / "stability.sqlite").save(
            Session("teste", now, 3, 10, 10, 4, (Interval(2, 6, "down", "recovered"),), True)
        )
        return now

    def test_round_trip_all_known_tables_and_recovery_copy(self):
        now = self.populate()
        unrelated = self.other / "relatorio.pdf"
        unrelated.write_bytes(b"keep")
        preview = self.create()
        self.assertTrue(all(v > 0 for v in preview.counts.values()), preview.counts)
        self.assertFalse(preview.lookup_ip)
        for secret in (PASSWORD, "192.0.2.5", "Switch", "Verificação privada"):
            self.assertNotIn(secret.encode(), self.path.read_bytes())
        previous = self.restore(preview)
        self.assertNotEqual(previous, self.path)
        self.assertEqual(unrelated.read_bytes(), b"keep")
        restored = json.loads(self.local.read_text(encoding="utf-8"))
        self.assertEqual((restored["plan_down"], restored["export_path"]), (800, str(self.base)))
        db = self.other / "database"
        self.assertEqual(Journal(db / "checks.sqlite").query()[0].detail, "Verificação privada")
        self.assertEqual(recent_speed(db / "history.sqlite")[0].data["down_mbps"], 701)
        self.assertEqual(Archive(db / "stability.sqlite").load("teste").downtime, 4)
        line = noc.snapshot(Inventory(db / "devices.sqlite"), 1, now=now + 30).lines[0]
        self.assertEqual((line.checks, line.service.port, line.stats.outages), (4, 443, 1))
        before = read_backup(previous, PASSWORD)
        self.assertEqual(sum(before.counts.values()), 0)
        restore_profile(self.other, previous, PASSWORD, before.digest)
        self.assertEqual(json.loads(self.local.read_text(encoding="utf-8"))["plan_down"], 250)
        self.assertEqual(Inventory(db / "devices.sqlite").devices(), [])

    def test_logs_reports_and_export_path_excluded(self):
        (self.root / "logs").mkdir()
        (self.root / "logs" / "main.log").write_text("ignore-me")
        (self.root / "report.csv").write_text("ignore-me")
        self.settings.write_text(json.dumps({"export_path": str(self.base / "ignore-me")}))
        self.create()
        payload = backup._decrypt(self.path.read_bytes(), PASSWORD)
        self.assertNotIn(b"ignore-me", payload)
        self.assertNotIn(b"export_path", payload)
        self.assertNotIn(b"CREATE TABLE", payload)

    def test_wrong_password_or_modified_ciphertext_rejected(self):
        self.create()
        with self.assertRaisesRegex(BackupError, "Senha incorreta"):
            read_backup(self.path, "outra senha de teste")
        original = self.path.read_bytes()
        for index in (8, len(original) - 1):
            data = bytearray(original)
            data[index] ^= 1
            self.path.write_bytes(data)
            with self.assertRaisesRegex(BackupError, "Senha incorreta"):
                read_backup(self.path, PASSWORD)
        self.assertEqual(self.local.read_bytes(), self.original)

    def test_file_cannot_change_between_preview_and_confirmation(self):
        preview = self.create()
        self.path.unlink()
        newer = self.create()
        self.assertNotEqual(preview.digest, newer.digest)
        with self.assertRaisesRegex(BackupError, "mudou"):
            self.restore(preview)
        self.assertEqual(self.local.read_bytes(), self.original)
        self.assertFalse((self.other / "backups").exists())

    def test_reject_short_password_existing_destination_and_oversized_input(self):
        with self.assertRaises(BackupError):
            create_backup(self.root, self.path, "curta")
        self.assertFalse(self.path.exists())
        self.path.write_bytes(b"original")
        with self.assertRaises(BackupError):
            self.create()
        self.assertEqual(self.path.read_bytes(), b"original")
        with patch.object(backup, "MAX_DATA", 8), self.assertRaises(BackupError):
            self.path.write_bytes(b"z" * 100)
            read_backup(self.path, PASSWORD)

    def test_no_partial_file_after_write_error(self):
        with patch.object(backup.os, "fsync", side_effect=OSError), self.assertRaises(OSError):
            self.create()
        self.assertFalse(self.path.exists())

    def test_other_instance_disallows_replace(self):
        preview = self.create()
        with (
            profile_session(self.other),
            profile_session(self.other),
            self.assertRaisesRegex(BackupError, "uso"),
        ):
            self.restore(preview)
        self.assertEqual(self.local.read_bytes(), self.original)

    def test_refuse_incompatible_tables_or_extra_data(self):
        data = backup._snapshot(self.root)
        for damaged in (
            data + b"false\n",
            data[:-6],
            data.replace(b'"checks"', b'"../custom"'),
            data.replace(b'"plan_down":800', b'"plan_down":false'),
        ):
            with self.assertRaises(BackupError):
                backup._unpack(damaged, b"")
        db = self.root / "database"
        db.mkdir()
        conn = sqlite3.connect(db / "devices.sqlite")
        try:
            conn.execute("CREATE TABLE extra(value TEXT)")
        finally:
            conn.close()
        with self.assertRaises(BackupError):
            self.create()
        self.assertFalse(self.path.exists())

    def test_protected_if_recovery_backup_fails(self):
        preview = self.create()
        with patch.object(restore, "create_backup", side_effect=OSError), self.assertRaises(OSError):
            self.restore(preview)
        self.assertEqual(self.local.read_bytes(), self.original)
        self.assertFalse((self.other / restore.TRANSACTION).exists())

    def fail_during_swap(self, failure):
        preview = self.create()
        replace = os.replace

        def fail_new(source, dest):
            if source == self.other / restore.TRANSACTION / "database/history.sqlite":
                raise failure
            replace(source, dest)

        with patch.object(restore.os, "replace", side_effect=fail_new), self.assertRaises(failure):
            self.restore(preview)

    def test_rollback_on_disk_failure(self):
        self.fail_during_swap(PermissionError)
        self.assertEqual(self.local.read_bytes(), self.original)
        self.assertFalse((self.other / "database/checks.sqlite").exists())

    def test_recover_on_reopen_after_interrupted_swap(self):
        self.fail_during_swap(KeyboardInterrupt)
        self.assertNotEqual(self.local.read_bytes(), self.original)
        with profile_session(self.other):
            self.assertEqual(self.local.read_bytes(), self.original)
            self.assertFalse((self.other / "database/checks.sqlite").exists())
            self.assertFalse((self.other / restore.TRANSACTION).exists())

    def test_other_unrecognized_folder_is_preserved(self):
        folder = self.other / restore.TRANSACTION
        folder.mkdir()
        original = folder / "other.txt"
        original.write_text("original")
        with self.assertRaises(BackupError), profile_session(self.other):
            self.fail("Pasta de outra origem")
        self.assertEqual(original.read_text(), "original")


class BackupDialogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_password_mask_and_confirmation(self):
        p = BackupPanel()
        dlg = BackupDialog(p, Path("exemplo.ndsbak"), True)
        dlg.password.setText(PASSWORD)
        dlg.repeat.setText("errada")
        dlg.submit.click()
        self.assertIn("coincidem", dlg.status.text())
        self.assertEqual(dlg.password.echoMode(), QLineEdit.Password)
        self.assertIsNone(dlg.task)
        dlg.close()
        p.close()

    def test_cancel_restoration_is_default_and_credentials_are_not_in_repr(self):
        p = BackupPanel()
        dlg = BackupDialog(p, Path("exemplo.ndsbak"), False)
        dlg.password.setText(PASSWORD)
        dlg.preview = backup.Preview(datetime.now(), "1.14.0", {}, b"abc", False, False)
        with patch.object(QMessageBox, "question", return_value=QMessageBox.No) as confirm:
            dlg.submit.click()
            self.assertEqual(confirm.call_args.args[-1], QMessageBox.No)
            self.assertIsNone(dlg.request)
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
            dlg.submit.click()
        self.assertIsInstance(dlg.request, RestoreRequest)
        self.assertNotIn(PASSWORD, repr(dlg.request))
        self.assertFalse(dlg.password.text())
        p.close()
