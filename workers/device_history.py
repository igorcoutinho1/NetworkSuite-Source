"""Inventário local e disponibilidade ICMP, sem guardar cada resposta em disco."""

import ipaddress
import re
import sqlite3
import unicodedata
from contextlib import closing, contextmanager
from dataclasses import dataclass
from uuid import uuid4

from config import NOC_DAYS
from constants import DATA_DIR
from workers.native_tools import destination

MAX_DEVICES = 24
THRESHOLD = 3
PERIOD = 10
MAX_GAP = PERIOD * 2


def clean_host(value):
    if value.strip().endswith(".."):
        raise ValueError("Endereço inválido.")
    host = destination(value).lower()
    if re.fullmatch(r"[0-9.\-]+", host) and "-" in host:
        raise ValueError("Informe um único endereço, sem intervalos.")
    try:
        ip = ipaddress.IPv4Address(host)
    except ValueError:
        if re.fullmatch(r"(?:0x[a-f0-9]+|\d+)(?:\.(?:0x[a-f0-9]+|\d+))*", host):
            raise ValueError("Endereço IPv4 inválido.") from None
        return host
    if ip.is_multicast or ip.is_unspecified or host == "255.255.255.255":
        raise ValueError("Informe o endereço de um único equipamento.")
    return str(ip)


@dataclass(frozen=True)
class Device:
    key: str
    name: str
    host: str

    @classmethod
    def create(cls, name, host, key=None):
        name = name.strip()
        if (
            not 1 <= len(name) <= 48
            or not name[0].isalnum()
            or any(unicodedata.category(c).startswith("C") or c in "<>\u2028\u2029" for c in name)
        ):
            raise ValueError("Use até 48 caracteres e comece o nome com uma letra ou número.")
        return cls(key or uuid4().hex, name, clean_host(host))


@dataclass(frozen=True)
class Incident:
    start: float
    end: float
    seconds: float
    outcome: str


@dataclass(frozen=True)
class Stats:
    observed: float = 0
    downtime: float = 0
    probes: int = 0
    replies: int = 0
    total_ms: float = 0
    outages: int = 0

    def values(self):
        return self.observed, self.downtime, self.probes, self.replies, self.total_ms, self.outages

    @property
    def availability(self):
        if self.observed <= 0:
            return None
        return max(0, 100 * (1 - self.downtime / self.observed))

    @property
    def average(self):
        return self.total_ms / self.replies if self.replies else None


@dataclass(frozen=True)
class Record:
    device: Device
    stats: Stats
    events: tuple[Incident, ...]
    first: float | None
    last: float | None


@dataclass(frozen=True)
class Sample:
    state: str
    rtt: float | None
    at: float
    wall: float


@dataclass(frozen=True)
class Reading:
    device: Device
    sample: Sample
    stats: Stats
    misses: int
    signal: str = ""
    alerts: tuple = ()


class Tracker:
    """Confirma uma sequência desde a primeira perda. Pausas não rendem tempo observado."""

    def __init__(self, device, threshold=THRESHOLD):
        self.device = device
        self.threshold = threshold
        self.changes = ()
        self.key = uuid4().hex
        self.stats = Stats()
        self.first = None
        self.previous = None
        self.misses = 0
        self.pending = 0
        self.event = None
        self.failure_start = None
        self.service_result = None

    def add(self, sample):
        old = self.previous
        self.previous = sample
        if self.first is None:
            self.first = sample.wall
        s = self.stats
        signal = ""
        observed = s.observed
        downtime = s.downtime
        outages = s.outages
        delta = sample.at - old.at if old else 0
        continuous = (
            old is not None
            and 0 <= delta <= MAX_GAP
            and abs(sample.wall - old.wall - delta) < 2
            and "unknown" not in (old.state, sample.state)
        )
        self.event = None
        if not continuous:
            self.misses = 0
            self.pending = 0
        elif self.misses == 0:
            observed += delta
        else:
            self.pending += delta
        if sample.state == "miss":
            if not self.misses:
                self.failure_start = sample.wall
            self.misses += 1
            if self.misses == self.threshold:
                outages += 1
                signal = "down"
                observed += self.pending
                downtime += self.pending
            elif self.misses > self.threshold:
                observed += delta
                downtime += delta
            if self.misses >= self.threshold:
                self.event = Incident(self.failure_start, sample.wall, self.pending, "open")
        else:
            if self.misses >= self.threshold:  # Só uma resposta em coleta contínua encerra o incidente.
                observed += delta
                downtime += delta
                signal = "up"
                self.event = Incident(self.failure_start, sample.wall, self.pending, "recovered")
            self.misses = 0
            self.pending = 0
        self.stats = Stats(
            observed,
            downtime,
            s.probes + (sample.state != "unknown"),
            s.replies + (sample.state == "ok"),
            s.total_ms + (sample.rtt or 0),
            outages,
        )
        return Reading(self.device, sample, self.stats, self.misses, signal)


class Inventory:
    def __init__(self, path=None):
        self.noc_days = NOC_DAYS[0]
        self.path = path or DATA_DIR / "database" / "devices.sqlite"

    @contextmanager
    def connect(self):
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path, timeout=0.3)) as db, db:
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("PRAGMA trusted_schema=OFF")
            yield db

    def devices(self):
        from workers.noc import SCHEMA

        with self.connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS devices(
                    id TEXT PRIMARY KEY, name TEXT NOT NULL, host TEXT UNIQUE NOT NULL);
                CREATE TABLE IF NOT EXISTS runs(
                    id TEXT PRIMARY KEY, device TEXT NOT NULL REFERENCES devices(id) ON DELETE CASCADE,
                    first REAL NOT NULL, last REAL NOT NULL, observed REAL, downtime REAL,
                    probes INTEGER, replies INTEGER, total_ms REAL, outages INTEGER);
                CREATE INDEX IF NOT EXISTS by_device ON runs(device);
                CREATE TABLE IF NOT EXISTS incidents(
                    run TEXT REFERENCES runs(id) ON DELETE CASCADE, seq INTEGER,
                    start REAL, end REAL, seconds REAL, recovered INTEGER, PRIMARY KEY(run,seq));
            """)
            db.executescript(SCHEMA)
            rows = db.execute("SELECT id,name,host FROM devices ORDER BY rowid").fetchall()
            if len(rows) > MAX_DEVICES:
                raise ValueError("Limite de equipamentos excedido.")
            return [Device.create(name, host, key) for key, name, host in rows]

    def register(self, name, host):
        device = Device.create(name, host)
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT count(*) FROM devices").fetchone()[0] >= MAX_DEVICES:
                raise ValueError(f"Cadastre no máximo {MAX_DEVICES} equipamentos.")
            try:
                db.execute("INSERT INTO devices VALUES (?,?,?)", (device.key, device.name, device.host))
            except sqlite3.IntegrityError as exc:
                raise ValueError("Este endereço já está cadastrado.") from exc
        return device

    def remove(self, device):
        with self.connect() as db:
            db.execute("DELETE FROM devices WHERE id=?", (device.key,))

    def checkpoint(self, trackers):
        from workers.noc import prune, record

        with self.connect() as db:
            # Uma consulta de duas semanas pode manter a transação de leitura durante a gravação.
            db.execute("PRAGMA busy_timeout=5000")
            db.execute("BEGIN IMMEDIATE")
            if trackers:
                prune(db, trackers[0].previous.wall, self.noc_days)
            for track in trackers:
                record(db, track)
                s = track.stats
                db.execute(
                    """INSERT INTO runs VALUES(?,?,?,?,?,?,?,?,?,?)
                    ON CONFLICT(id) DO UPDATE SET last=excluded.last, observed=excluded.observed,
                    downtime=excluded.downtime,probes=excluded.probes,replies=excluded.replies,
                    total_ms=excluded.total_ms,outages=excluded.outages""",
                    (
                        track.key,
                        track.device.key,
                        track.first,
                        track.previous.wall,
                        s.observed,
                        s.downtime,
                        s.probes,
                        s.replies,
                        s.total_ms,
                        s.outages,
                    ),
                )
                event = track.event
                if event:
                    db.execute(
                        """INSERT OR REPLACE INTO incidents VALUES(?,?,?,?,?,?)""",
                        (
                            track.key,
                            s.outages,
                            event.start,
                            event.end,
                            event.seconds,
                            event.outcome == "recovered",
                        ),
                    )

    def records(self, devices, active=()):
        """Uma consulta consistente. Um evento antigo sem resposta final termina na última amostra."""
        with self.connect() as db:
            db.execute("BEGIN")
            result = []
            for device in devices:
                first, last, *totals = db.execute(
                    """SELECT min(first),max(last),sum(observed),sum(downtime),
                    sum(probes),sum(replies),sum(total_ms),sum(outages) FROM runs WHERE device=?""",
                    (device.key,),
                ).fetchone()
                rows = db.execute(
                    """SELECT run,seq,start,end,seconds,recovered FROM incidents
                    JOIN runs ON runs.id=incidents.run WHERE device=? ORDER BY start DESC""",
                    (device.key,),
                )
                events = tuple(
                    Incident(
                        start,
                        end,
                        seconds,
                        "recovered" if recovered else "open" if (run, seq) in active else "interrupted",
                    )
                    for run, seq, start, end, seconds, recovered in rows
                )
                result.append(Record(device, Stats(*(v or 0 for v in totals)), events, first, last))
            return result
