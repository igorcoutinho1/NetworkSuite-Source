"""Séries do painel. A medição de serviços é independente da disponibilidade ICMP."""

import time
from dataclasses import dataclass
from uuid import uuid4

from workers import incidents
from workers.device_history import Device, Stats
from workers.noc_comparison import Comparison, compare_device
from workers.services import Service

WINDOWS = {1: (60, 60), 24: (900, 96), 168: (7200, 84)}

SCHEMA = (
    """
CREATE TABLE IF NOT EXISTS services(
    device TEXT PRIMARY KEY REFERENCES devices(id) ON DELETE CASCADE,
    channel TEXT UNIQUE NOT NULL, protocol TEXT NOT NULL, port INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS trend(
    device TEXT REFERENCES devices(id) ON DELETE CASCADE, minute INTEGER, last REAL, state TEXT,
    observed REAL, downtime REAL, probes INTEGER, replies INTEGER, total_ms REAL, outages INTEGER,
    PRIMARY KEY(device,minute));
CREATE INDEX IF NOT EXISTS trend_minute ON trend(minute);
CREATE TABLE IF NOT EXISTS health(
    channel TEXT REFERENCES services(channel) ON DELETE CASCADE, minute INTEGER, last REAL,
    result INTEGER, detail TEXT, ms REAL, successes INTEGER, checks INTEGER,
    PRIMARY KEY(channel,minute));
CREATE INDEX IF NOT EXISTS health_minute ON health(minute);
"""
    + incidents.SCHEMA
)


def services(inventory):
    with inventory.connect() as db:
        return {
            key: (channel, Service(protocol, port))
            for key, channel, protocol, port in db.execute(
                "SELECT device,channel,protocol,port FROM services"
            )
        }


def configure(inventory, device, service):
    with inventory.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        if service:
            previous = db.execute(
                "SELECT protocol,port FROM services WHERE device=?", (device.key,)
            ).fetchone()
            if previous == (service.protocol, service.port):
                return
        db.execute("DELETE FROM services WHERE device=?", (device.key,))
        if service:
            db.execute(
                "INSERT INTO services VALUES(?,?,?,?)",
                (device.key, uuid4().hex, service.protocol, service.port),
            )


def record(db, track):
    incidents.save(db, track)
    when = track.previous.wall
    minute = int(when // 60) * 60
    stats = track.stats
    old = db.execute(
        "SELECT observed,downtime,probes,replies,total_ms,outages,last FROM runs WHERE id=?",
        (track.key,),
    ).fetchone()
    if old and old[-1] == when and old[:6] == stats.values():
        return
    previous = old[:6] if old else Stats().values()
    delta = tuple(a - b for a, b in zip(stats.values(), previous, strict=True))
    db.execute(
        """INSERT INTO trend VALUES(?,?,?,?,?,?,?,?,?,?)
        ON CONFLICT(device,minute) DO UPDATE SET last=excluded.last,state=excluded.state,
        observed=observed+excluded.observed,downtime=downtime+excluded.downtime,
        probes=probes+excluded.probes,replies=replies+excluded.replies,
        total_ms=total_ms+excluded.total_ms,outages=outages+excluded.outages""",
        (track.device.key, minute, when, track.previous.state, *delta),
    )
    if track.service_result:
        channel, status = track.service_result
        db.execute(
            """INSERT INTO health VALUES(?,?,?,?,?,?,?,?)
            ON CONFLICT(channel,minute) DO UPDATE SET last=excluded.last,result=excluded.result,
            detail=excluded.detail,ms=excluded.ms,successes=successes+excluded.successes,
            checks=checks+excluded.checks""",
            (
                channel,
                minute,
                when,
                status.ok,
                status.detail,
                status.ms,
                int(status.ok is True),
                int(status.ok is not None),
            ),
        )


def prune(db, now, days):
    for table in ("trend", "health"):
        db.execute(f"DELETE FROM {table} WHERE minute<?", (int(now) - days * 86400,))


@dataclass(frozen=True)
class Line:
    device: Device
    stats: Stats
    last: float | None
    state: str
    service: Service | None
    result: int | None
    detail: str
    ms: float | None
    checks: int
    successes: int
    comparison: Comparison | None = None


@dataclass(frozen=True)
class Snapshot:
    lines: tuple[Line, ...]
    points: tuple[Stats, ...]
    start: int
    step: int
    now: float
    selected: str | None
    events: tuple[incidents.Occurrence, ...] = ()
    event_count: int = 0

    @property
    def open_count(self):
        return sum(item.state == "open" for item in self.events)

    @property
    def service_totals(self):
        rows = [line for line in self.lines if not self.selected or line.device.key == self.selected]
        return sum(r.successes for r in rows), sum(r.checks for r in rows)


def snapshot(inventory, hours, selected=None, now=None, *, active=(), full=False, compare=False):
    devices = inventory.devices()
    now = time.time() if now is None else now
    step, count = WINDOWS[hours]
    start = int(now // 60) * 60 + 60 - step * count
    if not any(d.key == selected for d in devices):
        selected = None
    points = [Stats() for _ in range(count)]
    lines = []
    with inventory.connect() as db:
        db.execute("BEGIN")
        for d in devices:
            if compare and selected and d.key != selected:
                continue
            values = [0] * 6
            state = "unknown"
            last = None
            for row in db.execute(
                """SELECT cast((minute-?)/? AS INTEGER) AS bucket,
                    sum(observed),sum(downtime),sum(probes),sum(replies),sum(total_ms),sum(outages),
                    max(last),state FROM trend WHERE device=? AND minute>=? AND minute<=?
                    GROUP BY bucket ORDER BY bucket""",
                (start, step, d.key, start, now),
            ):
                bucket, *numbers, last, state = row
                values = [v + n for v, n in zip(values, numbers, strict=True)]
                if selected is None or d.key == selected:
                    points[bucket] = Stats(
                        *(v + n for v, n in zip(points[bucket].values(), numbers, strict=True))
                    )
            config = db.execute(
                "SELECT channel,protocol,port FROM services WHERE device=?", (d.key,)
            ).fetchone()
            service = None
            detail = "—"
            ms = result = None
            checks = successes = 0
            if config:
                channel, protocol, port = config
                service = Service(protocol, port)
                _, result, detail, ms, checks, successes = db.execute(
                    """SELECT max(last),result,detail,ms,
                    coalesce(sum(checks),0),coalesce(sum(successes),0) FROM health
                    WHERE channel=? AND minute>=? AND minute<=?""",
                    (channel, start, now),
                ).fetchone()
                detail = detail or "Aguardando"
            comparison = None
            if compare:
                comparison = compare_device(
                    db, d.key, config[0] if config else None, int(now // 60) * 60, hours * 3600
                )
            lines.append(
                Line(
                    d,
                    Stats(*values),
                    last,
                    state,
                    service,
                    result,
                    detail,
                    ms,
                    checks,
                    successes,
                    comparison,
                )
            )
        events, count = incidents.load_events(db, start, now, selected, active, full=full)
    lines.sort(key=lambda r: (-r.stats.outages, -r.stats.downtime, r.device.name.casefold()))
    return Snapshot(tuple(lines), tuple(points), start, step, now, selected, events, count)
