"""Testes da série histórica e restauração do perfil sem consultar serviços externos."""

import os
import sqlite3
import tempfile
import threading
import time
import unittest
from contextlib import closing
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

os.environ["QT_QPA_PLATFORM"] = "offscreen"

from PySide6.QtCore import QStandardPaths, Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QApplication, QMessageBox, QPushButton

import config
import main
from ui.check_history import capture
from ui.noc_window import ServiceDialog
from utils.helpers import get_export_path
from workers import noc, services
from workers.check_history import (
    CONNECT,
    SPEED,
    Entry,
    Journal,
    maintain_speed,
    recent_speed,
    round_entry,
)
from workers.connectivity_worker import Reading, Round
from workers.device_history import Device, Inventory, Sample, Tracker
from workers.ipv4_route import Route
from workers.services import Health, Service
from workers.speedtest_engine import history_service
from workers.speedtest_engine.latency import Latency, LatencyReport
from workers.speedtest_engine.models import HistoryItem

T = 1_800_000_000


def check(at):
    yes = Reading(True, "Respondeu", 2.5)
    return Round(
        datetime.fromtimestamp(at),
        Route("192.0.2.1", "Rede interna", "192.0.2.10", "ok"),
        yes,
        yes,
        Reading(False, "Conexão recusada", refused=True),
        Reading(None, "Indisponível"),
    )


class TempProfile(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.base = Path(directory.name)
        self.data = self.base / "appdata"
        self.inv = Inventory(self.data / "devices.sqlite")
        self.journal = Journal(self.data / "checks.sqlite", self.data / "history.sqlite")

    def write_speed(self):
        phase = Latency(5, 3.25)
        report = LatencyReport(phase, Latency(7, 9), phase)
        item = HistoryItem(
            datetime.now().isoformat(timespec="seconds"),
            "Local · ID 1",
            3.25,
            0.4,
            234.5,
            132,
            0,
            "1.9.0",
            report,
        )
        with patch.object(history_service, "DB_FILE", self.journal.speed):
            self.assertTrue(history_service.HistoryService().save_result(item))
        return report


class TestData(TempProfile):
    def test_round_trip_redacts_local_route(self):
        row = check(T)
        self.journal.query(round_entry(row), now=T)
        other = Journal(self.journal.path, self.journal.speed)
        result = other.query(now=T)[0]
        self.assertEqual(result.data.checks, row.checks)
        self.assertEqual(result.data.diagnosis, row.diagnosis)
        self.assertEqual(result.data.route, Route(state="ok"))
        content = self.journal.path.read_bytes()
        self.assertNotIn(b"192.0.2", content)
        self.assertNotIn(b"Rede interna", content)

    def test_retention_and_clear(self):
        self.journal.query(Entry(T, "Ping", "Resumo", "Texto"), now=T)
        with closing(sqlite3.connect(self.journal.path)) as db, db:
            db.executemany(
                "INSERT INTO checks(stamp,name,summary,detail) VALUES(?,'Ping','Teste','')", [(T,)] * 210
            )
            db.execute(
                "INSERT INTO checks(stamp,name,summary,detail,payload) VALUES(?,'Conectividade','','','broken')",
                (T,),
            )
        for i in range(63):
            saved = self.journal.query(round_entry(check(T + i)), now=T + i)
        rounds = [r for r in saved if r.name == CONNECT]
        self.assertEqual((len(saved), len(rounds), rounds[-1].at), (260, 60, T + 3))
        self.assertEqual(len(self.journal.query(clear=CONNECT, now=T + 65)), 200)
        self.assertFalse(self.journal.query(now=T + 31 * 86400))

    def test_read_speed_without_changing_schema(self):
        report = self.write_speed()
        before = self.journal.speed.read_bytes()
        entry = recent_speed(self.journal.speed)[0]
        self.assertEqual(entry.name, SPEED)
        self.assertEqual(entry.data["latency"], report)
        self.assertTrue(entry.data["historical"])
        self.assertEqual(self.journal.speed.read_bytes(), before)

    def test_legacy_speed_without_latency_and_corrupt_timestamp(self):
        self.data.mkdir()
        with closing(sqlite3.connect(self.journal.speed)) as db, db:
            db.execute(
                "CREATE TABLE speedtest_history(id INTEGER PRIMARY KEY,timestamp,server_name,ping,jitter,download,upload,packet_loss)"
            )
            db.executemany(
                "INSERT INTO speedtest_history VALUES(NULL,?,'Server',2,NULL,50,48,NULL)",
                [("2026-10-06T09:01:12",), ("bad",)],
            )
        items = recent_speed(self.journal.speed)
        self.assertEqual(len(items), 1)
        self.assertIsNone(items[0].data["latency"])
        self.assertIsNone(items[0].data["loss_pct"])

    def test_old_inventory_upgrade(self):
        self.data.mkdir()
        with closing(sqlite3.connect(self.inv.path)) as db, db:
            db.execute("CREATE TABLE devices(id TEXT PRIMARY KEY,name TEXT,host TEXT UNIQUE)")
            db.execute("INSERT INTO devices VALUES('id','ERP','192.0.2.1')")
        view = noc.snapshot(self.inv, 1, now=T)
        self.assertEqual(view.lines[0].device.name, "ERP")
        self.assertIsNone(view.lines[0].stats.availability)
        self.assertFalse(noc.services(self.inv))


class TestNoc(TempProfile):
    def setUp(self):
        super().setUp()
        self.inv.devices()
        self.a = self.inv.register("Oficina", "192.0.2.20")
        self.b = self.inv.register("Filial", "192.0.2.21")

    def samples(self, device, states, base=T):
        track = Tracker(device)
        for i, state in enumerate(states):
            track.add(Sample(state, 5.5 if state == "ok" else None, 10 * i, base + 10 * i))
            self.inv.checkpoint([track])
        return track

    def test_period_filter_weighted_aggregates_and_ranking(self):
        self.samples(self.b, ["miss"] * 3)
        self.samples(self.a, ["ok"] * 9)
        data = noc.snapshot(self.inv, 1, now=T + 81)
        self.assertEqual([r.device for r in data.lines], [self.b, self.a])
        self.assertEqual(sum(p.downtime for p in data.points), 20)
        self.assertEqual(sum(p.observed for p in data.points), 100)
        self.assertEqual(data.lines[0].stats.outages, 1)
        single = noc.snapshot(self.inv, 1, self.a.key, T + 81)
        self.assertEqual(sum(p.downtime for p in single.points), 0)
        self.assertEqual(single.points[-1].average, 5.5)
        self.assertIsNone(single.points[0].availability)
        self.assertEqual(len(noc.snapshot(self.inv, 24, now=T + 81).points), 96)
        self.assertEqual(len(noc.snapshot(self.inv, 168, now=T + 81).points), 84)

    def test_idempotent_checkpoint_and_gap(self):
        track = self.samples(self.a, ["miss", "miss", "miss", "ok"])
        self.inv.checkpoint([track])
        track.add(Sample("ok", 12, 300, T + 300))
        self.inv.checkpoint([track])
        data = noc.snapshot(self.inv, 1, now=T + 300)
        stats = next(item.stats for item in data.lines if item.device == self.a)
        self.assertEqual(stats, track.stats)
        self.assertEqual((stats.probes, stats.observed, stats.downtime), (5, 30, 30))
        self.assertIsNone(data.points[-2].availability)

    def test_series_expire_separately_from_device_archive(self):
        self.samples(self.a, ["miss"] * 3)
        self.samples(self.a, ["ok", "ok"], T + 9 * 86400)
        with self.inv.connect() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM trend").fetchone()[0], 1)
        self.assertEqual(self.inv.records([self.a])[0].stats.outages, 1)

    def test_service_tracking_separate_and_change_resets_only_service(self):
        service = Service("HTTPS", 443)
        noc.configure(self.inv, self.a, service)
        channel, _ = noc.services(self.inv)[self.a.key]
        track = Tracker(self.a)
        for i, result in enumerate((True, None, False)):
            track.add(Sample("ok", 3, i * 10, T + i * 10))
            track.service_result = (channel, Health(result, "Code", 3))
            self.inv.checkpoint([track])
        noc.configure(self.inv, self.a, service)
        view = noc.snapshot(self.inv, 1, now=T + 30)
        line = next(r for r in view.lines if r.device == self.a)
        self.assertEqual(
            (line.stats.availability, line.checks, line.successes, line.result), (100, 2, 1, 0)
        )
        noc.configure(self.inv, self.a, Service("TCP", 443))
        self.assertEqual(noc.snapshot(self.inv, 1, now=T + 30).lines[1].checks, 0)
        noc.configure(self.inv, self.a, None)
        self.assertFalse(noc.services(self.inv))
        self.assertEqual(self.inv.records([self.a])[0].stats.probes, 3)

    def test_cascade(self):
        self.samples(self.b, ["ok", "ok"])
        noc.configure(self.inv, self.b, Service("TCP", 443))
        self.inv.remove(self.b)
        with self.inv.connect() as db:
            for table in ("trend", "services"):
                self.assertEqual(db.execute(f"SELECT count(*) FROM {table}").fetchone()[0], 0)


class TestServices(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    @staticmethod
    def respond(client, *names):
        def emit(*_):
            for name in names:
                getattr(client, name).connect.call_args.args[0]()

        return emit

    def setUp(self):
        self.device = Device.create("ERP", "erp.invalid")
        self.stop = threading.Event()

    def test_single_registered_service(self):
        for proto, port in [("FTP", 80), ("TCP", 0), ("HTTP", 65536), ("TCP", True), ("TCP", "80-90")]:
            with self.assertRaises(ValueError):
                Service(proto, port)

    def test_head_without_following_redirects(self):
        for code, ok in [(200, True), (302, True), (403, False), (503, False)]:
            with patch.object(services, "QTcpSocket") as tcp:
                client = tcp.return_value
                client.connectToHost.side_effect = self.respond(client, "connected", "readyRead")
                client.write.side_effect = len
                client.readLine.return_value = f"HTTP/1.1 {code} Status\r\n".encode()
                result = services.check_service(self.device, Service("HTTP", 80), self.stop)
                self.assertEqual(result.ok, ok)
                client.connectToHost.assert_called_once_with("erp.invalid", 80)
                client.write.assert_called_once_with(
                    b"HEAD / HTTP/1.1\r\nHost: erp.invalid:80\r\nConnection: close\r\n\r\n"
                )
                client.abort.assert_called_once()

    def test_tls_fails_closed(self):
        with patch.object(services, "QSslSocket") as tls:
            tls.return_value.connectToHostEncrypted.side_effect = self.respond(
                tls.return_value, "errorOccurred"
            )
            result = services.check_service(self.device, Service("HTTPS", 443), self.stop)
            self.assertFalse(result.ok)
            tls.return_value.setPeerVerifyMode.assert_called_once_with(tls.VerifyPeer)
            tls.return_value.write.assert_not_called()
            tls.supportsSsl.return_value = False
            self.assertIsNone(services.check_service(self.device, Service("HTTPS", 443), self.stop).ok)

    def test_delayed_https_does_not_block_other_events(self):
        from PySide6.QtCore import QTimer

        with patch.object(services, "QSslSocket") as tls:
            client = tls.return_value
            client.write.side_effect = len
            client.readLine.return_value = b"HTTP/1.1 204 No Content\r\n"
            ticks = []

            def delayed(*_):
                QTimer.singleShot(0, lambda: ticks.append("tick"))
                QTimer.singleShot(60, self.respond(client, "encrypted", "readyRead"))

            client.connectToHostEncrypted.side_effect = delayed
            status = services.check_service(self.device, Service("HTTPS", 443), self.stop)
            self.assertTrue(status.ok)
            self.assertEqual(ticks, ["tick"])
            client.waitForEncrypted.assert_not_called()
            client.waitForReadyRead.assert_not_called()

    def test_cancel_while_waiting(self):
        from PySide6.QtCore import QTimer

        with patch.object(services, "QTcpSocket") as tcp:
            QTimer.singleShot(10, self.stop.set)
            result = services.check_service(self.device, Service("HTTP", 80), self.stop)
            self.assertIsNone(result)
            tcp.return_value.abort.assert_called_once()

    def test_tcp_no_payload_and_stop(self):
        with patch.object(services, "QTcpSocket") as tcp:
            tcp.return_value.connectToHost.side_effect = self.respond(tcp.return_value, "connected")
            service = Service("TCP", 443)
            self.assertTrue(services.check_service(self.device, service, self.stop).ok)
            tcp.return_value.write.assert_not_called()
            self.stop.set()
            self.assertIsNone(services.check_service(self.device, service, self.stop))
            tcp.assert_called_once()


class ProfileUi(TempProfile):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setQuitOnLastWindowClosed(False)

    def setUp(self):
        super().setUp()
        self.enterContext(patch.object(config, "CONFIG_FILE", self.data / "settings.json"))
        self.enterContext(patch.object(config.ConfigManager, "_instance", None))
        self.enterContext(
            patch("workers.device_worker.probe", side_effect=AssertionError("Consulta inesperada"))
        )

    def until(self, predicate):
        end = time.monotonic() + 6
        while time.monotonic() < end:
            self.app.processEvents()
            if predicate():
                self.app.processEvents()
                return
            time.sleep(0.005)
        self.fail("Tempo esgotado")

    def window(self):
        w = main.MainWindow(monitor=False)
        w.dashboard_view.timer.stop()
        w.devices_view.inventory = self.inv
        w.devices_view.worker.inventory = self.inv
        w.checks_view.worker.store = self.journal
        w.checks_view.attach(w)
        self.addCleanup(self.close, w)
        w.show()
        self.until(lambda: bool(w.checks_view.status.text()))
        return w

    def close(self, w):
        w.close()
        self.until(lambda: not w.isVisible() and not w.checks_view.worker.isRunning())
        w.deleteLater()
        self.app.processEvents()


class TestProfileUi(ProfileUi):
    def test_desktop_only_for_reports_and_reload_config(self):
        win = self.window()
        settings = win.settings_view
        desktop = self.base / "Desktop"
        desktop.mkdir()
        with patch.object(QStandardPaths, "writableLocation", return_value=str(desktop)):
            next(
                btn for btn in settings.findChildren(QPushButton) if btn.text() == "Área de Trabalho"
            ).click()
        settings.lookup_public.setChecked(False)
        settings.noc.setChecked(True)
        settings.remember.setChecked(False)
        settings._save_settings()
        self.assertEqual(get_export_path("Ping", "csv").parent, desktop)
        self.assertEqual(list(desktop.iterdir()), [])
        config.ConfigManager._instance = None
        current = config.ConfigManager()
        self.assertEqual(current.get("export_path"), str(desktop))
        self.assertTrue(current.get("start_noc"))
        self.assertFalse(current.get("remember_checks"))
        self.assertFalse(current.get("lookup_public_ip"))
        self.assertTrue(self.journal.path.exists())

    def test_restore_without_starting_or_polluting_new_batch(self):
        self.write_speed()
        self.journal.query(round_entry(check(time.time())))
        w = self.window()
        self.assertEqual(len(w.connectivity_view.history), 1)
        self.assertIsNone(w.connectivity_view.worker)
        self.assertIn("recuperado", w.connectivity_view.status.text())
        self.assertTrue(w.speedtest_view.previous["historical"])
        self.assertFalse(w.speedtest_view.batch)
        self.assertIsNone(w.speedtest_view.worker)
        w.btn_checks.click()
        self.assertEqual(w.checks_view.table.rowCount(), 2)
        w.checks_view.picker.setCurrentText(SPEED)
        self.assertEqual(w.checks_view.table.rowCount(), 1)
        w.connectivity_view.clear_button.click()
        self.until(lambda: len(w.checks_view.entries) == 1)
        self.assertFalse(self.journal.query())
        self.assertTrue(self.journal.speed.exists())

    def test_off_setting_and_shut_down_flush(self):
        w = self.window()
        w.checks_view.config.update(remember_checks=False)
        w.connectivity_view.accept_round(check(time.time()))
        w.checks_view.config.update(remember_checks=True)
        w.ping_view.input_host.setText("teste.invalid")
        w.ping_view.on_ping_finished()
        w.close()
        self.until(lambda: not w.isVisible())
        rows = self.journal.query()
        self.assertEqual([r.name for r in rows], ["Ping"])

    def test_wifi_redaction(self):
        w = self.window()
        w.wifi_view.populate_data(
            {
                "SSID": "PRIVATE_SSID",
                "signal_percent": 42,
                "channel": "2",
                "physical address": "PRIVATE_MAC",
            }
        )
        result = capture("wifi", w.wifi_view)
        self.assertNotIn("PRIVATE", result.detail)
        self.assertIn("42%", result.summary)

    def test_noc_filter_service_and_kiosk_exit(self):
        self.inv.devices()
        self.inv.register("Oficina", "192.0.2.1")
        self.inv.register("Filial", "192.0.2.2")
        w = self.window()
        n = w.noc_view
        w.btn_noc.click()
        self.until(lambda: n.snapshot and not n.busy)
        n.choose(0, 0)
        self.until(lambda: n.snapshot.selected and not n.busy)
        dialog = ServiceDialog(n.snapshot.lines, n.snapshot.selected, n)
        dialog.protocol.setCurrentText("HTTPS")
        self.assertEqual(dialog.selection()[1], Service("HTTPS", 443))
        dialog.close()
        n.period.setCurrentIndex(1)
        self.until(lambda: len(n.snapshot.points) == 96 and not n.busy)
        n.goal.setValue(98.5)
        n.preferences()
        self.assertEqual(w.config.get("sla"), 9850)
        n.expand.click()
        self.assertTrue(w._kiosk)
        self.assertTrue(w.sidebar.isHidden())
        w.keyPressEvent(QKeyEvent(QKeyEvent.KeyPress, Qt.Key_Escape, Qt.NoModifier))
        self.assertFalse(w._kiosk)
        self.assertFalse(w.sidebar.isHidden())
        self.assertFalse(w.devices_view.running)


class TestPrivacy(ProfileUi):
    def age_speed(self):
        with closing(sqlite3.connect(self.journal.speed)) as db, db:
            db.execute(
                "UPDATE speedtest_history SET timestamp=?",
                (datetime.fromtimestamp(time.time() - 10 * 86400).isoformat(),),
            )

    def test_expiration_preserves_other_results_and_fk(self):
        self.write_speed()
        self.age_speed()
        self.write_speed()
        self.journal.query(Entry(time.time(), "Ping", "1", "2"))
        maintain_speed(self.journal.speed, 0)
        self.assertEqual(len(recent_speed(self.journal.speed)), 2)
        maintain_speed(self.journal.speed, 7)
        self.assertEqual(len(recent_speed(self.journal.speed)), 1)
        with closing(sqlite3.connect(self.journal.speed)) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM speedtest_latency").fetchone()[0], 1)
            self.assertFalse(db.execute("PRAGMA foreign_key_check").fetchall())
        self.assertEqual(len(self.journal.query()), 1)

    def test_invalid_settings_do_not_shortcut_privacy(self):
        self.data.mkdir()
        config.CONFIG_FILE.write_text(
            '{"refresh_interval":null,"save_speed":false,"remember_checks":false,"journal_days":true,"speed_days":1}',
            encoding="utf-8",
        )
        manager = config.ConfigManager()
        self.assertEqual(manager.get("journal_days"), 30)
        self.assertEqual(manager.get("speed_days"), 0)
        self.assertFalse(manager.get("remember_checks"))
        self.assertFalse(manager.get("save_speed"))
        for bad in (True, -1, "7", 2):
            with self.assertRaises(ValueError):
                maintain_speed(self.journal.speed, bad)
            with self.assertRaises(ValueError):
                self.journal.query(days=bad)

    def test_confirm_both_retention_changes_once_and_refresh_views(self):
        self.write_speed()
        self.age_speed()
        self.journal.query(round_entry(check(time.time() - 10 * 86400)))
        win = self.window()
        self.assertTrue(win.speedtest_view.previous)
        self.assertTrue(win.connectivity_view.history)
        settings = win.settings_view
        for box in (settings.journal_days, settings.speed_days):
            box.setCurrentIndex(box.findData(7))
        with patch.object(QMessageBox, "question", return_value=QMessageBox.No) as confirm:
            settings._save_settings()
            confirm.assert_called_once()
            self.assertEqual(confirm.call_args.args[-1], QMessageBox.No)
        self.assertEqual(win.checks_view.policy(), (30, 0))
        self.assertEqual(len(win.checks_view.entries), 2)
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
            settings._save_settings()
        self.until(lambda: not win.checks_view.entries)
        self.assertEqual(win.checks_view.policy(), (7, 7))
        self.assertIsNone(win.speedtest_view.previous)
        self.assertFalse(win.connectivity_view.history)
        self.assertFalse(recent_speed(self.journal.speed))
        self.assertFalse(self.journal.query())

    def test_clear_speed_only_including_hidden_older_records(self):
        self.write_speed()
        with closing(sqlite3.connect(self.journal.speed)) as db, db:
            db.executemany(
                """INSERT INTO speedtest_history(timestamp,server_name,download,upload)
                              VALUES (?,?,?,?)""",
                [(datetime.now().isoformat(), "Local", 123, 45)] * 210,
            )
        self.journal.query(Entry(time.time(), "Ping", "1", "2"))
        report = self.base / "relatorio.csv"
        report.write_bytes(b"conteudo")
        win = self.window()
        win.btn_checks.click()
        view = win.checks_view
        view.picker.setCurrentText(SPEED)
        self.assertEqual(len(view.current), 200)
        with patch.object(QMessageBox, "question", return_value=QMessageBox.No):
            view.clear_btn.click()
        self.assertEqual(len(view.current), 200)
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
            view.clear_btn.click()
        self.until(lambda: not view.current)
        self.assertFalse(recent_speed(self.journal.speed))
        self.assertEqual(len(self.journal.query()), 1)
        self.assertIsNone(win.speedtest_view.previous)
        self.assertEqual(report.read_bytes(), b"conteudo")

    def test_no_restore_when_disabled_and_summary_only(self):
        self.write_speed()
        config.ConfigManager().update(save_speed=False, summary_only=True)
        win = self.window()
        self.assertIsNone(win.speedtest_view.previous)
        self.assertEqual(len(win.checks_view.entries), 1)
        win.ping_view.input_host.setText("privado.invalid")
        win.ping_view.on_ping_finished()
        self.until(lambda: len(win.checks_view.entries) == 2)
        row = self.journal.query()[0]
        self.assertNotIn("privado.invalid", row.detail + row.summary)
        self.assertIn("omitidos", row.detail)
