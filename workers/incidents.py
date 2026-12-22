"""Incidentes do painel, derivados apenas das rodadas completas do monitor."""

import math
from dataclasses import dataclass
from uuid import uuid4

from workers.services import Service

SCHEMA = """
CREATE TABLE IF NOT EXISTS noc_events(
    id TEXT PRIMARY KEY, device TEXT NOT NULL REFERENCES devices(id) ON DELETE CASCADE,
    kind TEXT NOT NULL, start REAL NOT NULL, last REAL NOT NULL, seconds REAL NOT NULL,
    recovered INTEGER NOT NULL, samples INTEGER NOT NULL, limit_ms INTEGER,
    protocol TEXT, port INTEGER);
CREATE INDEX IF NOT EXISTS noc_events_last ON noc_events(last);
"""

MAX_SHOWN = 250


@dataclass(frozen=True)
class Rules:
    losses: int = 3
    slow_ms: int = 100
    slow_samples: int = 3
    failures: int = 3

    @classmethod
    def load(cls, config):
        return cls(
            *(
                config.get(key)
                for key in ("noc_losses", "noc_latency_ms", "noc_slow_samples", "noc_failures")
            )
        )


@dataclass(frozen=True)
class Change:
    key: str
    kind: str
    start: float
    last: float
    seconds: float
    recovered: bool
    samples: int
    limit_ms: int | None
    protocol: str | None
    port: int | None
    opened: bool

    def notice(self):
        if not (self.recovered or self.opened):
            return None
        if self.kind == "slow":
            text = "latência normalizada" if self.recovered else f"latência acima de {self.limit_ms} ms"
        else:
            status = "voltou a responder" if self.recovered else "falhou"
            text = f"{self.protocol} {self.port} · {status}"
        return self.recovered, text


class Sequence:
    """Uma observação desconhecida encerra a evidência, sem inventar uma recuperação."""

    def __init__(self, count, *, limit_ms=None, service=None):
        self.required = count
        self.limit_ms = limit_ms
        self.service = service
        self.reset()

    def reset(self):
        self.first = None
        self.last = None
        self.count = 0
        self.key = None

    def observe(self, sample, failed, max_gap):
        if self.last is not None:
            delta = sample.at - self.last.at
            if not 0 <= delta <= max_gap or abs(sample.wall - self.last.wall - delta) >= 2:
                self.reset()
        if failed is None:
            self.reset()
            return None
        self.last = sample
        if failed:
            if not self.count:
                self.first = sample
            self.count += 1
            if self.count < self.required:
                return None
        elif not self.key:
            self.reset()
            return None
        opened = self.key is None
        if opened:
            self.key = uuid4().hex
        event = Change(
            self.key,
            "service" if self.service else "slow",
            self.first.wall,
            sample.wall,
            sample.at - self.first.at,
            not failed,
            self.required,
            self.limit_ms,
            self.service.protocol if self.service else None,
            self.service.port if self.service else None,
            opened,
        )
        if not failed:
            self.reset()
        return event


class Watch:
    def __init__(self, rules, service):
        self.slow = Sequence(rules.slow_samples, limit_ms=rules.slow_ms)
        self.service = Sequence(rules.failures, service=service) if service else None

    def observe(self, sample, health, max_gap):
        high = (
            sample.rtt > self.slow.limit_ms if sample.state == "ok" and sample.rtt is not None else None
        )
        changes = [self.slow.observe(sample, high, max_gap)]
        if self.service:
            failed = None if health is None or health.ok is None else not health.ok
            changes.append(self.service.observe(sample, failed, max_gap))
        return tuple(c for c in changes if c is not None)


def save(db, track):
    for item in track.changes:
        db.execute(
            """INSERT INTO noc_events VALUES(?,?,?,?,?,?,?,?,?,?,?)
            ON CONFLICT(id) DO UPDATE SET last=excluded.last,seconds=excluded.seconds,
            recovered=excluded.recovered""",
            (
                item.key,
                track.device.key,
                item.kind,
                item.start,
                item.last,
                item.seconds,
                item.recovered,
                item.samples,
                item.limit_ms,
                item.protocol,
                item.port,
            ),
        )


def validate_event(row):
    key, _, kind, start, last, seconds, recovered, count, latency, protocol, port = row
    if not (
        key
        and 0 <= start <= last < 253370764800
        and 0 <= seconds
        and math.isfinite(seconds)
        and recovered in (0, 1)
        and 2 <= count <= 10
    ):
        raise ValueError("Incidente inválido.")
    if kind == "service" and latency is None:
        Service(protocol, port)
    elif not (
        kind == "slow"
        and protocol is None
        and port is None
        and latency is not None
        and 5 <= latency <= 5000
    ):
        raise ValueError("Regra de incidente inválida.")


@dataclass(frozen=True)
class Occurrence:
    key: str
    device: str
    name: str
    kind: str
    start: float
    last: float
    seconds: float
    state: str
    reason: str


CATEGORIES = {"icmp": "Perda ICMP", "slow": "Latência alta", "service": "Serviço"}
STATUS = {"open": "Em aberto", "recovered": "Recuperado", "interrupted": "Sem confirmação"}


def reference(item):
    return item.key[:10].upper() + (
        f"-{item.key.split('-')[-1]}" if item.kind == "icmp" and "-" in item.key else ""
    )


def load_events(db, start, now, selected, active, *, full=False):
    # Priorizar abertos preserva incidentes longos mesmo quando a lista fica cheia.
    keys = [f"{key[0]}-{key[1]}" if isinstance(key, tuple) else key for key in active]
    bound = ",".join("?" for _ in keys) or "NULL"
    rows = db.execute(
        f"""
        WITH combined AS (
          SELECT i.run || '-' || i.seq AS ref,r.device,'icmp' AS kind,
              i.start,i.end AS last,i.seconds,i.recovered,NULL AS samples,NULL AS limit_ms,
              NULL AS protocol,NULL AS port FROM incidents i JOIN runs r ON i.run=r.id
          UNION ALL
          SELECT id,device,kind,start,last,seconds,recovered,samples,limit_ms,protocol,port FROM noc_events
        )
        SELECT ref,device,d.name,kind,start,last,seconds,recovered,samples,limit_ms,protocol,port,
               ref IN ({bound}) AS live, count(*) OVER()
        FROM combined JOIN devices d ON device=d.id
        WHERE last>=? AND start<=? AND (? IS NULL OR device=?)
        ORDER BY live DESC,start DESC,ref LIMIT ?
        """,
        (*keys, start, now, selected, selected, -1 if full else MAX_SHOWN),
    )
    items = []
    total = 0
    for (
        ref,
        device,
        name,
        kind,
        first,
        last,
        elapsed,
        recovered,
        count,
        limit,
        proto,
        port,
        live,
        total_rows,
    ) in rows:
        total = total_rows
        state = "recovered" if recovered else "open" if live else "interrupted"
        if kind == "icmp":
            reason = "Sem resposta ICMP"
        elif kind == "slow":
            reason = f"Acima de {limit} ms por {count} rodadas"
        else:
            reason = f"{proto} {port} · {count} falhas seguidas"
        items.append(Occurrence(ref, device, name, kind, first, last, elapsed, state, reason))
    return tuple(items), total
