"""Incidentes de laboratório. Nenhum teste acessa a rede externa."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ["QT_QPA_PLATFORM"] = "offscreen"

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

import config
from ui.devices_window import DevicesWindow
from ui.incidents import AlertDialog, IncidentDialog
from ui.noc_window import NocWindow
from workers import device_worker, incidents, noc, profile_backup
from workers.device_history import MAX_GAP, Inventory, Sample, Tracker
from workers.incidents import Rules, Watch
from workers.profile_restore import backup_path, restore_profile
from workers.services import Health, Service

T = 1_800_000_000
HTTPS = Service("HTTPS", 443)


def point(i, rtt=10, state="ok"):
    return Sample(state, rtt, i * 10, T + i * 10)


class RulesTests(unittest.TestCase):
    def test_only_edges_notify_and_duration_includes_first_slow_sample(self):
        watch = Watch(Rules(), None)
        events = [
            c
            for i, v in enumerate((100, 125, 141, 160, 128, 98, 99))
            for c in watch.observe(point(i, v), None, MAX_GAP)
        ]
        self.assertEqual([c.seconds for c in events], [20, 30, 40])
        self.assertEqual(len({e.key for e in events}), 1)
        self.assertTrue(events[0].opened)
        self.assertIsNone(events[1].notice())
        self.assertTrue(events[-1].notice()[0])
        self.assertEqual(events[-1].start, T + 10)

    def test_independent_service_and_latency(self):
        watch = Watch(Rules(slow_ms=30, failures=2), HTTPS)
        values = [watch.observe(point(i, 80), Health(i == 2, "local"), MAX_GAP) for i in range(3)]
        self.assertEqual([e.kind for e in values[1]], ["service"])
        self.assertEqual(
            [(e.kind, e.recovered) for e in values[2]], [("slow", False), ("service", True)]
        )

    def test_no_recovery_from_inconclusive_or_clock_jump(self):
        for sample, health in [
            (point(2, None, "unknown"), None),
            (point(8), True),
            (Sample("ok", 2, 20, T - 500), True),
        ]:
            watch = Watch(Rules(slow_samples=2, failures=2), HTTPS)
            for i in range(2):
                changes = watch.observe(point(i, 102), Health(False, "Erro"), MAX_GAP)
            self.assertEqual(len(changes), 2)
            self.assertFalse(watch.observe(sample, Health(health, "Resultado"), MAX_GAP))
            self.assertFalse(watch.observe(point(3), Health(True, "OK"), MAX_GAP))

    def test_filtered_ping_does_not_suppress_service_event(self):
        watch = Watch(Rules(failures=2), HTTPS)
        for i in range(2):
            changes = watch.observe(point(i, None, "unknown"), Health(False, "Falha"), MAX_GAP)
        self.assertEqual(changes[0].kind, "service")
        self.assertEqual(changes[0].port, 443)

    def test_threshold_and_bounds(self):
        safe = config.parse_settings(
            dict(noc_latency_ms=0, noc_losses=900, noc_failures=True, noc_slow_samples=1)
        )
        self.assertEqual(Rules.load(safe), Rules(10, 5, 2, 3))
        for threshold in (2, 5, 10):
            tracker = Tracker(None, threshold)
            readings = [tracker.add(point(i, None, "miss")) for i in range(threshold)]
            self.assertEqual([r.signal for r in readings if r.signal], ["down"])
            first = tracker.add(point(threshold))
            self.assertEqual(first.signal, "up")
            self.assertEqual(first.stats.downtime, threshold * 10)

    def test_settings_from_previous_version(self):
        self.assertEqual(Rules.load(config.parse_settings({"sla": 9980})), Rules())


class EventTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.inv = Inventory(self.root / "database/devices.sqlite")
        self.inv.devices()
        self.device = self.inv.register("Exemplo", "192.0.2.2")
        noc.configure(self.inv, self.device, HTTPS)
        self.channel = noc.services(self.inv)[self.device.key][0]
        self.track = Tracker(self.device, 2)
        self.watch = Watch(Rules(2, 100, 2, 2), HTTPS)

    def tick(self, i, ok=False, state="ok", rtt=110):
        h = Health(ok, "Local")
        t = self.track
        t.add(point(i, rtt if state == "ok" else None, state))
        t.service_result = (self.channel, h)
        t.changes = self.watch.observe(t.previous, h, MAX_GAP)
        self.inv.checkpoint([t])
        active = {e.key for e in t.changes if not e.recovered}
        if t.event and t.event.outcome == "open":
            active.add((t.key, t.stats.outages))
        return self.summary(i, active)

    def summary(self, i, active=()):
        return noc.snapshot(self.inv, 1, now=T + i * 10, active=active)

    def test_missing_does_not_count_as_service_failure(self):
        self.tick(0, ok=None)
        self.tick(1, ok=True)
        s = self.tick(2, ok=False)
        self.assertEqual(s.service_totals, (1, 2))
        self.assertEqual(s.event_count, 1)
        self.assertEqual(s.events[0].kind, "slow")
        self.assertEqual(s.lines[0].stats.availability, 100)

    def test_open_recovery_and_restart(self):
        self.assertEqual(self.tick(0).open_count, 0)
        s = self.tick(1)
        self.assertEqual(s.open_count, 2)
        self.assertEqual(self.tick(2).event_count, 2)
        self.assertEqual(self.summary(2).open_count, 0)
        self.assertEqual({e.state for e in self.summary(2).events}, {"interrupted"})
        s = self.tick(3, True, rtt=10)
        self.assertEqual(s.open_count, 0)
        self.assertEqual({e.state for e in s.events}, {"recovered"})
        self.assertEqual({e.seconds for e in s.events}, {30})

    def test_icmp_and_service_list_once_per_episode(self):
        self.tick(0, state="miss")
        s = self.tick(1, state="miss")
        self.assertEqual({e.kind for e in s.events}, {"icmp", "service"})
        self.assertEqual(s.open_count, 2)
        s = self.tick(2, ok=True, rtt=5)
        self.assertEqual(s.lines[0].stats.outages, 1)
        self.assertEqual(s.event_count, 2)
        self.assertTrue(all(e.state == "recovered" for e in s.events))

    def test_focus_period_and_removal(self):
        self.tick(0)
        self.tick(1)
        other = self.inv.register("Outro", "192.0.2.3")
        s = noc.snapshot(self.inv, 1, other.key, T + 15)
        self.assertFalse(s.events)
        self.assertEqual(s.service_totals, (0, 0))
        self.assertFalse(self.summary(367).events)
        self.assertEqual(noc.snapshot(self.inv, 24, now=T + 3670).event_count, 2)
        self.inv.remove(self.device)
        self.assertEqual(self.summary(2).event_count, 0)

    def test_limit_prefers_older_active_case(self):
        self.tick(0)
        self.tick(1)
        self.tick(2, True)
        self.tick(3)
        with patch.object(incidents, "MAX_SHOWN", 1):
            s = self.tick(4, True)
        self.assertEqual(s.event_count, 2)
        self.assertEqual(len(s.events), 1)
        self.assertEqual(s.events[0].kind, "slow")
        self.assertEqual(s.open_count, 1)

    def test_encrypted_backup_and_restored_episodes(self):
        self.tick(0)
        self.tick(1)
        folder = self.root / "new"
        path = backup_path(self.root)
        password = "Um teste de perfil"
        report = profile_backup.create_backup(self.root, path, password)
        self.assertEqual(report.counts["noc_events"], 2)
        restore_profile(folder, path, password, report.digest)
        db = Inventory(folder / "database/devices.sqlite")
        s = noc.snapshot(db, 1, now=T + 10)
        self.assertEqual(s.event_count, 2)
        self.assertEqual(s.open_count, 0)

    def test_legacy_payload_loads_without_new_fields(self):
        with patch.object(config, "NOC_DEFAULTS", {}):
            data = profile_backup._snapshot(self.root)
        data = data.replace(b'"noc_events"\n', b"")
        old = profile_backup._unpack(data, b"", legacy=True)
        self.assertEqual(old.counts["noc_events"], 0)
        self.assertEqual(old.counts["services"], 1)

    def test_worker_uses_existing_round_only_and_announces_transitions(self):
        worker = device_worker.DeviceWorker(self.inv)
        worker.devices = [self.device]
        worker.rules = Rules(failures=2)
        seen = []

        def collect(items, active):
            seen.append((items[0].alerts, active))
            if len(seen) == 4:
                worker.stop()

        worker.updated.connect(collect, Qt.DirectConnection)
        with (
            patch.object(device_worker, "probe", side_effect=[point(i) for i in range(4)]) as probe,
            patch.object(
                device_worker, "check_service", side_effect=[Health(i == 3, "result") for i in range(4)]
            ) as service,
            patch.object(device_worker, "PERIOD", 0),
        ):
            worker.run()
        self.assertEqual((probe.call_count, service.call_count), (4, 4))
        self.assertEqual([len(x[0]) for x in seen], [0, 1, 0, 1])
        self.assertEqual([len(x[1]) for x in seen], [0, 1, 1, 0])
        self.assertNotIn(self.device.host, str(seen))

    def test_dialog_filter_clipboard_and_rules(self):
        app = QApplication.instance() or QApplication([])
        self.tick(0)
        data = self.tick(1)
        dlg = IncidentDialog(None)
        dlg.update_data(data)
        self.assertEqual(dlg.table.rowCount(), 2)
        dlg.kind.setCurrentIndex(dlg.kind.findData("service"))
        self.assertEqual(dlg.table.rowCount(), 1)
        dlg.copy_event()
        self.assertIn("HTTPS", app.clipboard().text())
        self.assertNotIn(self.device.host, app.clipboard().text())
        dlg.state.setCurrentIndex(dlg.state.findData("recovered"))
        self.assertEqual(dlg.table.rowCount(), 0)
        self.assertFalse(dlg.copy.isEnabled())
        dlg.close()
        old = config.ConfigManager._instance
        self.addCleanup(setattr, config.ConfigManager, "_instance", old)
        with patch.object(config, "CONFIG_FILE", self.root / "settings.json"):
            config.ConfigManager._instance = None
            view = NocWindow()
            monitor = DevicesWindow(self.inv)
            view.bind(monitor)
            rules = AlertDialog(view)
            rules.fields["noc_losses"].setValue(5)
            rules.commit()
            self.assertEqual(monitor.worker.rules.losses, 5)
            config.ConfigManager._instance = None
            self.assertEqual(config.ConfigManager().get("noc_losses"), 5)
            monitor.running = True
            rules = AlertDialog(view)
            self.assertFalse(rules.fields["noc_losses"].isEnabled())
            self.assertFalse(monitor.notifications.isChecked())
            rules.close()
            view.close()
            monitor.close()
