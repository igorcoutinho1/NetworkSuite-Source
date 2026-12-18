"""Monitor opcional. Uma perda ICMP sozinha não demonstra falta de internet."""

import socket
import sqlite3
import time
from collections import deque
from dataclasses import dataclass
from statistics import mean
from threading import Event

from PySide6.QtCore import QThread, Signal

from workers.speedtest_engine.ping_service import PingService
from workers.stability_history import CHECKPOINT, MAX_GAP, Archive, Recorder

PRIMARY = "1.1.1.1"
SECONDARY = "8.8.8.8"
WINDOW = 120


@dataclass(frozen=True)
class Sample:
    at: float
    rtt: float | None
    jitter: float | None
    loss: float | None
    state: str
    failures: int
    outages: int


class Stability:
    def __init__(self, delay_ms=100, jitter_ms=15, failures=3):
        self.delay_ms = delay_ms
        self.jitter_ms = jitter_ms
        self.limit = failures
        self.history = deque()
        self.deltas = deque(maxlen=5)
        self.last = None
        self.outages = self.failures = 0
        self.offline = False
        self.at = None

    def add(self, at, rtt, *, fallback=None, available=True):
        if self.at is not None and at - self.at > MAX_GAP:
            self.last = None
            self.failures = 0
            self.offline = False
            self.deltas.clear()
        self.at = at
        if available:
            self.history.append((at, rtt is None))
        while self.history and at - self.history[0][0] > WINDOW:
            self.history.popleft()
        loss = 100 * sum(x[1] for x in self.history) / len(self.history) if self.history else None
        if rtt is None:
            self.last = None
            self.deltas.clear()
            if not available:
                self.failures = 0
                state = "unavailable"
            elif fallback is False:
                self.failures += 1
                if self.failures >= self.limit:
                    if not self.offline:
                        self.outages += 1
                    self.offline = True
                    state = "offline"
                else:
                    state = "checking"
            else:
                self.failures = 0
                self.offline = False
                state = "loss"
            return Sample(at, None, None, loss, state, self.failures, self.outages)
        if self.last is not None:
            self.deltas.append(abs(rtt - self.last))
        self.last = rtt
        jitter = mean(self.deltas) if self.deltas else None
        slow = rtt >= self.delay_ms or (jitter is not None and jitter >= self.jitter_ms)
        state = "slow" if slow else ("recovered" if self.offline else "normal")
        self.failures = 0
        self.offline = False
        return Sample(at, rtt, jitter, loss, state, 0, self.outages)


def secondary_reachable():
    try:
        with socket.create_connection((SECONDARY, 443), timeout=1):
            return True
    except OSError:
        return False


class StabilityWorker(QThread):
    sample = Signal(object)
    summary = Signal(object)
    storage_error = Signal()

    def __init__(self, delay_ms=100, jitter_ms=15, failures=3, *, save=False):
        super().__init__()
        self.model = Stability(delay_ms, jitter_ms, failures)
        self.service = PingService()
        self.stopping = Event()
        self.recorder = Recorder(failures)
        self.archive = Archive() if save else None
        self.last_write = None

    def _publish(self, session):
        if session is None:
            return
        self.summary.emit(session)
        if self.archive is None:
            return
        # Grava no começo, nas transições, a cada 30 s e ao parar.
        last = session.events[-1] if session.events else None
        stamp = (len(session.events), last.kind if last else None, last.outcome if last else None)
        if self.last_write and not session.closed:
            when, previous = self.last_write
            if stamp == previous and session.elapsed - when < CHECKPOINT:
                return
        try:
            self.archive.save(session)
            self.last_write = (session.elapsed, stamp)
        except (sqlite3.Error, OSError, ValueError):
            self.archive = None
            self.storage_error.emit()

    def run(self):
        try:
            self._collect()
        finally:
            self._publish(self.recorder.finish())

    def _collect(self):
        prev_wall = prev_tick = None
        offset = 0.0
        while not self.stopping.is_set():
            start = time.monotonic()
            result, values = self.service.execute_icmp_ping(PRIMARY, 1, self.stopping.is_set)
            if self.stopping.is_set():
                break
            available = result.packet_loss is not None
            backup = secondary_reachable() if not values and available else None
            if self.stopping.is_set():
                break
            tick, wall = time.monotonic(), time.time()
            # Em alguns sistemas o relógio monotônico pausa durante a suspensão.
            # A diferença é uma lacuna de observação, nunca uma indisponibilidade.
            if prev_wall is not None:
                jump = wall - prev_wall - (tick - prev_tick)
                if jump > MAX_GAP:
                    offset += jump
            prev_wall, prev_tick = wall, tick
            sample = self.model.add(
                tick + offset, values[0] if values else None, fallback=backup, available=available
            )
            self.sample.emit(sample)
            if available:
                self._publish(self.recorder.add(sample, wall))
            if not available:
                break
            self.stopping.wait(max(0, 1 - (time.monotonic() - start)))

    def stop(self):
        self.stopping.set()
        self.requestInterruption()
        self.service.interrupt()
