"""Sessões de monitoramento. Os intervalos usam segundos do relógio monotônico."""

import json
import math
import sqlite3
from contextlib import closing
from dataclasses import astuple, dataclass, replace
from uuid import uuid4

from constants import DATA_DIR

DATABASE = DATA_DIR / "database" / "stability.sqlite"
MAX_GAP = 8
CHECKPOINT = 30


@dataclass(frozen=True)
class Interval:
    begin: float
    end: float
    kind: str  # down, uncertain, gap
    outcome: str  # open, recovered, interrupted

    @property
    def duration(self):
        return self.end - self.begin


@dataclass(frozen=True)
class Session:
    key: str
    started: float
    limit: int
    elapsed: float = 0
    probes: int = 0
    missed: int = 0
    events: tuple[Interval, ...] = ()
    closed: bool = False

    @property
    def downtime(self):
        return sum(e.duration for e in self.events if e.kind == "down")

    @property
    def outages(self):
        return sum(e.kind == "down" for e in self.events)

    @property
    def unknown(self):
        return sum(e.duration for e in self.events if e.kind != "down")

    @property
    def observed(self):
        return max(0.0, self.elapsed - self.unknown)

    @property
    def availability(self):
        if self.observed < 1e-6:
            return None
        return max(0.0, 100 * (1 - self.downtime / self.observed))


class Recorder:
    """Cada intervalo termina no instante da próxima amostra válida."""

    def __init__(self, limit):
        self.key = uuid4().hex
        self.limit = limit
        self.origin = None
        self.session = None

    def add(self, sample, wall_time):
        if sample.state == "unavailable":
            return self.session
        if self.session is None:
            self.origin = sample.at
            self.session = Session(self.key, wall_time, self.limit)
        s = self.session
        now = sample.at - self.origin
        if s.closed or now < s.elapsed:
            raise ValueError("Amostra fora de ordem")
        events = s.events
        if now - s.elapsed > MAX_GAP:
            events = self._interrupt(events)
            events += (Interval(s.elapsed, now, "gap", "interrupted"),)
        failing = sample.state in ("checking", "offline")
        if events and events[-1].outcome == "open":
            last = events[-1]
            # Ao atingir o limite, retrocede à primeira falha dos dois destinos.
            kind = "down" if sample.state == "offline" else last.kind
            events = events[:-1] + (Interval(last.begin, now, kind, "open" if failing else "recovered"),)
        elif failing:
            events += (Interval(now, now, "down" if sample.state == "offline" else "uncertain", "open"),)
        self.session = replace(
            s, elapsed=now, probes=s.probes + 1, missed=s.missed + int(sample.rtt is None), events=events
        )
        return self.session

    @staticmethod
    def _interrupt(events):
        if events and events[-1].outcome == "open":
            return events[:-1] + (replace(events[-1], outcome="interrupted"),)
        return events

    def finish(self):
        if self.session is not None:
            self.session = replace(
                self.session, closed=True, events=self._interrupt(self.session.events)
            )
        return self.session


class Archive:
    """Banco separado do histórico de velocidade. Não armazena endereços de rede."""

    def __init__(self, path=None):
        self.path = path or DATABASE

    def save(self, session):
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        payload = json.dumps(
            [astuple(e) for e in session.events], allow_nan=False, separators=(",", ":")
        )
        with closing(sqlite3.connect(self.path, timeout=0.5)) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS sessions(
                key TEXT PRIMARY KEY, started REAL NOT NULL, threshold INTEGER NOT NULL,
                elapsed REAL NOT NULL, probes INTEGER NOT NULL, missed INTEGER NOT NULL,
                events TEXT NOT NULL, closed INTEGER NOT NULL)""")
            db.execute(
                """INSERT INTO sessions VALUES (?,?,?,?,?,?,?,?)
                ON CONFLICT(key) DO UPDATE SET elapsed=excluded.elapsed,probes=excluded.probes,
                missed=excluded.missed,events=excluded.events,closed=excluded.closed""",
                (
                    session.key,
                    session.started,
                    session.limit,
                    session.elapsed,
                    session.probes,
                    session.missed,
                    payload,
                    session.closed,
                ),
            )

    def entries(self):
        if not self.path.is_file():
            return []
        with closing(sqlite3.connect(self.path, timeout=1)) as db:
            return db.execute("SELECT key,started FROM sessions ORDER BY started DESC").fetchall()

    def load(self, key):
        with closing(sqlite3.connect(self.path, timeout=1)) as db:
            row = db.execute(
                """SELECT key,started,threshold,elapsed,probes,missed,events,closed
                FROM sessions WHERE key=?""",
                (key,),
            ).fetchone()
        if row is None:
            raise ValueError("Sessão indisponível")
        return self.parse_row(row)

    @staticmethod
    def parse_row(row):
        events = tuple(Interval(*values) for values in json.loads(row[6]))
        s = Session(*row[:6], events, bool(row[7]))
        if not (
            isinstance(s.key, str)
            and type(s.limit) is int
            and type(s.probes) is int
            and type(s.missed) is int
            and 0 <= s.started <= s.started + s.elapsed < 253370764800
            and math.isfinite(s.elapsed)
            and 0 <= s.elapsed
            and 0 <= s.missed <= s.probes
            and 2 <= s.limit <= 10
        ):
            raise ValueError("Sessão inválida")
        end = 0
        for e in events:
            if (
                e.kind not in ("down", "uncertain", "gap")
                or e.outcome not in ("open", "interrupted", "recovered")
                or not end <= e.begin <= e.end <= s.elapsed
            ):
                raise ValueError("Intervalo inválido")
            end = e.end
        # Uma gravação parcial nunca se estende até o próximo início do app.
        return replace(s, events=Recorder._interrupt(events))
