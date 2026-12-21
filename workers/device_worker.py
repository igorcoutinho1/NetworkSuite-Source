"""Ping pontual, limitado aos equipamentos selecionados pelo usuário."""

import re
import sqlite3
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import replace
from threading import Event

from PySide6.QtCore import QThread, Signal

from workers import native_tools, noc
from workers.device_history import (
    MAX_DEVICES,
    MAX_GAP,
    PERIOD,
    Sample,
    Tracker,
    clean_host,
)
from workers.incidents import Rules, Watch
from workers.services import check_service

PARALLEL = 6
TIMEOUT = 3.2


def classify(code, output):
    rtt = native_tools.parse_rtt(output)
    if rtt is not None and code == 0:
        return "ok", rtt
    # Um erro de resolução ou de execução não comprova perda de ICMP.
    if native_tools.WINDOWS:
        if (
            code in (0, 1)
            and re.search(r"\(\s*100\s*%", output)
            and re.search(r"timed out|esgotado|esgotou|zeitüberschreitung", output, re.I)
        ):
            return "miss", None
    elif code == 1 and "100% packet loss" in output:
        return "miss", None
    return "unknown", None


def probe(host, stop):
    if stop.is_set():
        return None
    try:
        with subprocess.Popen(
            native_tools.ping_command(clean_host(host), 1),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            **native_tools.process_options(),
        ) as proc:
            deadline = time.monotonic() + TIMEOUT
            while True:
                if stop.is_set() or time.monotonic() >= deadline:
                    proc.kill()
                    proc.communicate()
                    state, rtt = "unknown", None
                    break
                try:
                    output, _ = proc.communicate(timeout=0.2)
                except subprocess.TimeoutExpired:
                    continue
                state, rtt = classify(proc.returncode, output)
                break
    except (OSError, ValueError):
        state, rtt = "unknown", None
    if not stop.is_set():
        return Sample(state, rtt, time.monotonic(), time.time())
    return None


class DeviceWorker(QThread):
    updated = Signal(object, object)
    failed = Signal(str)

    def __init__(self, inventory, parent=None):
        super().__init__(parent)
        self.inventory = inventory
        self.stop_event = Event()
        self.rules = Rules()

    def begin(self, devices):
        if self.isRunning() or not 1 <= len(devices) <= MAX_DEVICES:
            return False
        self.devices = tuple(devices)
        self.stop_event.clear()
        self.start()
        return True

    def stop(self):
        self.stop_event.set()

    def run(self):
        tracks = [Tracker(device, self.rules.losses) for device in self.devices]
        try:
            channels = noc.services(self.inventory)
            watchers = {
                t: Watch(self.rules, channels.get(t.device.key, (None, None))[1]) for t in tracks
            }
            with ThreadPoolExecutor(max_workers=PARALLEL) as pool:
                while not self.stop_event.is_set():
                    start = time.monotonic()
                    futures = {pool.submit(probe, t.device.host, self.stop_event): t for t in tracks}
                    extra = {
                        t: pool.submit(
                            check_service, t.device, channels[t.device.key][1], self.stop_event
                        )
                        for t in tracks
                        if t.device.key in channels
                    }
                    readings = {}
                    for future in as_completed(futures):
                        sample = future.result()
                        if sample is None or self.stop_event.is_set():
                            return
                        track = futures[future]
                        readings[track] = track.add(sample)
                    for track, future in extra.items():
                        health = future.result()
                        if health is None or self.stop_event.is_set():
                            return
                        track.service_result = (channels[track.device.key][0], health)
                    if self.stop_event.is_set():
                        return
                    notices = []
                    for track in tracks:
                        health = track.service_result[1] if track.service_result else None
                        track.changes = watchers[track].observe(track.previous, health, MAX_GAP)
                        alerts = tuple(a for c in track.changes if (a := c.notice()))
                        notices.append(replace(readings[track], alerts=alerts))
                    self.inventory.checkpoint(tracks)
                    active = frozenset(
                        (t.key, t.stats.outages) for t in tracks if t.event and t.event.outcome == "open"
                    )
                    active = active.union(c.key for t in tracks for c in t.changes if not c.recovered)
                    self.updated.emit(tuple(notices), active)
                    self.stop_event.wait(max(0, PERIOD - (time.monotonic() - start)))
        except (sqlite3.Error, OSError):
            self.failed.emit("Coleta interrompida. Confira o acesso ao histórico local.")
        except Exception:
            self.failed.emit("Falha ao consultar os equipamentos. A coleta foi interrompida.")
