"""Diário local. Só dados de apresentação saem daqui, nunca comandos nem destinos a consultar."""

import json
import math
import re
import sqlite3
import time
from contextlib import closing
from dataclasses import astuple, dataclass
from datetime import datetime
from queue import Queue

from PySide6.QtCore import QThread, Signal

from config import JOURNAL_DAYS, SPEED_DAYS
from constants import DATA_DIR, ROUTE_NAME
from workers.connectivity_worker import HISTORY_LIMIT, Reading, Round
from workers.ipv4_route import Route
from workers.speedtest_engine.constants import DB_FILE
from workers.speedtest_engine.latency import Latency, LatencyReport

KEEP_DAYS = 30
LIMIT = 200
CONNECT = "Conectividade"
SPEED = "Teste de velocidade"
TOOL_NAMES = {
    "ping": "Ping",
    "tracert": "Traceroute",
    "nslookup": "Consulta DNS",
    "mtr": ROUTE_NAME,
    "lan": "Rede local",
    "wifi": "Wi-Fi",
    "ports": "Portas TCP",
    "tcp_path": "Caminho TCP",
}


@dataclass(frozen=True)
class Entry:
    at: float
    name: str
    summary: str
    detail: str
    data: object = None


def round_entry(row):
    public = Round(row.stamp, Route(state=row.route.state), *row.checks)
    lines = [
        f"{kind}   ·   {c.detail}   ·   {c.duration}"
        for kind, c in zip(("Gateway", "Internet 1", "Internet 2", "DNS"), row.checks, strict=True)
    ]
    return Entry(row.stamp.timestamp(), CONNECT, row.diagnosis.title, "\n".join(lines), public)


def reading(stamp, payload):
    state, *checks = json.loads(payload)
    if not isinstance(state, str) or len(checks) != 4:
        raise ValueError
    items = []
    for ok, text, ms, refused in checks:
        if (
            ok is not None
            and type(ok) is not bool
            or not isinstance(text, str)
            or type(refused) is not bool
            or (ms is not None and (not math.isfinite(ms) or ms < 0))
        ):
            raise ValueError
        items.append(Reading(ok, text, ms, refused))
    return Round(datetime.fromtimestamp(stamp), Route(state=state), *items)


def recent_speed(path=DB_FILE):
    if not path.is_file():
        return []
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=0.5)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        has_latency = db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='speedtest_latency'"
        ).fetchone()
        phases = (
            "idle_ms,download_ms,upload_ms,idle_count,download_count,upload_count"
            if has_latency
            else "NULL,NULL,NULL,NULL,NULL,NULL"
        )
        join = "LEFT JOIN speedtest_latency ON speedtest_latency.test_id=h.id" if has_latency else ""
        has_method = db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='speedtest_method'"
        ).fetchone()
        metadata = "NULL,NULL,NULL,NULL,NULL,NULL"
        if has_method:
            metadata = "m.method,m.server_id,m.down_bytes,m.up_bytes,m.down_seconds,m.up_seconds"
            join += " LEFT JOIN speedtest_method m ON m.test_id=h.id"
        rows = db.execute(
            f"""SELECT timestamp,server_name,ping,jitter,download,upload,packet_loss,{metadata},{phases}
                          FROM speedtest_history h {join} ORDER BY h.id DESC LIMIT ?""",
            (LIMIT,),
        ).fetchall()
    results = []
    for (
        stamp,
        server,
        ping,
        jitter,
        down,
        up,
        loss,
        method,
        server_id,
        dbs,
        ubs,
        dsec,
        usec,
        *extra,
    ) in rows:
        try:
            at = datetime.fromisoformat(stamp).timestamp()
            if (
                not isinstance(server, str)
                or down is None
                or up is None
                or any(
                    v is not None and (not math.isfinite(v) or v < 0)
                    for v in (ping, jitter, down, up, loss, dbs, ubs, dsec, usec, *extra)
                )
            ):
                continue
            report = None
            if extra[3] is not None:
                report = LatencyReport(*(Latency(int(extra[i + 3]), extra[i]) for i in range(3)))
            match = re.search(r" · ID ([0-9]{1,10})$", server)
            if server_id != "CF" and not re.fullmatch(r"[0-9]{1,10}", str(server_id)):
                server_id = match[1] if match else "—"
            method = method if isinstance(method, str) and method else "Modo não registrado"
            data = dict(
                timestamp=stamp,
                server=server,
                location="",
                server_id=str(server_id),
                transport=method,
                download_bytes=dbs,
                upload_bytes=ubs,
                download_seconds=dsec,
                upload_seconds=usec,
                historical=True,
                saved_date=datetime.fromtimestamp(at).strftime("%d/%m/%Y   %H:%M:%S"),
                latency=report,
                down_mbps=down,
                up_mbps=up,
                jitter_ms=jitter,
                loss_pct=loss,
                ping_ms=ping,
            )
            summary = f"↓ {down:.2f} Mbps     ↑ {up:.2f} Mbps".replace(".", ",")
            details = [server, method, summary]
            transfers = []
            for phase, volume, duration in (("Download", dbs, dsec), ("Upload", ubs, usec)):
                if volume is not None and duration is not None:
                    transfers.append(
                        f"{phase}   {volume / 1e6:.2f} MB em {duration:.2f} s".replace(".", ",")
                    )
            details.extend(transfers)
            data["details"] = "    /    ".join(transfers)
            for name, value, unit in (
                ("Ping médio", ping, "ms"),
                ("Jitter", jitter, "ms"),
                ("Perda", loss, "%"),
            ):
                details.append(
                    name
                    + "    "
                    + (f"{value:.2f} {unit}".replace(".", ",") if value is not None else "—")
                )
            if report:
                for title, phase in zip(("Repouso", "Download", "Upload"), astuple(report), strict=True):
                    count, ms = phase
                    details.append(
                        f"{title}    {ms:g} ms   ·   {count} respostas"
                        if ms is not None
                        else f"{title}    —"
                    )
            results.append(Entry(at, SPEED, summary, "\n".join(details), data))
        except (ValueError, TypeError, OverflowError, OSError):
            continue
    return results


def maintain_speed(path, days, *, clear=False, now=None):
    if type(days) is not int or days not in SPEED_DAYS:
        raise ValueError("Prazo de retenção inválido.")
    if not (days or clear) or not path.is_file():
        return
    cutoff = datetime.fromtimestamp((time.time() if now is None else now) - days * 86400).isoformat()
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=rw", uri=True, timeout=1)) as db, db:
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA secure_delete=ON")
        db.execute("BEGIN IMMEDIATE")
        if clear:
            db.execute("DELETE FROM speedtest_history")
        else:
            db.execute("DELETE FROM speedtest_history WHERE datetime(timestamp)<datetime(?)", (cutoff,))


class Journal:
    def __init__(self, path=None, speed=None):
        self.path = path or DATA_DIR / "database" / "checks.sqlite"
        self.speed = speed or DB_FILE

    def query(self, write=None, clear=None, now=None, days=KEEP_DAYS):
        if type(days) is not int or days not in JOURNAL_DAYS:
            raise ValueError("Prazo do diário inválido.")
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        now = time.time() if now is None else now
        with closing(sqlite3.connect(self.path, timeout=0.5)) as db, db:
            db.execute("PRAGMA trusted_schema=OFF")
            db.execute("PRAGMA secure_delete=ON")
            db.execute("""CREATE TABLE IF NOT EXISTS checks(
                id INTEGER PRIMARY KEY, stamp REAL, name TEXT, summary TEXT, detail TEXT, payload TEXT)""")
            if clear:
                if clear == ROUTE_NAME:
                    db.execute("DELETE FROM checks WHERE name IN (?, ?)", (ROUTE_NAME, "MTR"))
                elif clear == CONNECT or clear in TOOL_NAMES.values():
                    db.execute("DELETE FROM checks WHERE name=?", (clear,))
                elif clear == "all":
                    db.execute("DELETE FROM checks")
                else:
                    raise ValueError("Seleção inválida.")
            if write:
                payload = None
                if write.name == CONNECT:
                    row = write.data
                    payload = json.dumps(
                        [row.route.state, *(astuple(c) for c in row.checks)], allow_nan=False
                    )
                db.execute(
                    "INSERT INTO checks(stamp,name,summary,detail,payload) VALUES(?,?,?,?,?)",
                    (write.at, write.name, write.summary[:480], write.detail[:24000], payload),
                )
            db.execute("DELETE FROM checks WHERE stamp<?", (now - days * 86400,))
            for op, limit in (("=", HISTORY_LIMIT), ("<>", LIMIT)):
                db.execute(
                    f"""DELETE FROM checks WHERE id IN
                    (SELECT id FROM checks WHERE name {op} ? ORDER BY id DESC LIMIT -1 OFFSET ?)""",
                    (CONNECT, limit),
                )
            saved = []
            for stamp, name, summary, detail, payload in db.execute(
                "SELECT stamp,name,summary,detail,payload FROM checks ORDER BY id DESC LIMIT ?",
                (LIMIT + HISTORY_LIMIT,),
            ):
                try:
                    datetime.fromtimestamp(stamp)
                    if not all(isinstance(t, str) for t in (name, summary, detail)):
                        continue
                    data = reading(stamp, payload) if name == CONNECT else None
                    if name == "MTR":
                        name = ROUTE_NAME
                    saved.append(Entry(stamp, name, summary, detail, data))
                except (ValueError, TypeError, OverflowError, OSError):
                    continue
            return saved


class JournalWorker(QThread):
    changed = Signal(object, bool, str)
    speed_removed = Signal()
    rounds_removed = Signal()

    def __init__(self, parent, store=None):
        super().__init__(parent)
        self.store = store or Journal()
        self.jobs = Queue()
        self.closing = False

    def submit(self, kind, entry=None):
        if not self.closing:
            self.jobs.put((kind, entry))

    def finish(self):
        if not self.closing:
            self.closing = True
            self.jobs.put(None)

    def run(self):
        saved = []
        speed = []
        errors = {}
        days, speed_days = KEEP_DAYS, 0
        while (job := self.jobs.get()) is not None:
            kind, entry = job
            if kind in ("startup", "policy") and entry is not None:
                days, speed_days = entry
                entry = None
            if kind in ("startup", "speed", "reload", "policy", "clear_speed"):
                try:
                    maintain_speed(self.store.speed, speed_days, clear=kind == "clear_speed")
                    speed = recent_speed(self.store.speed)
                    if kind == "clear_speed":
                        self.speed_removed.emit()
                    errors.pop(SPEED, None)
                except (sqlite3.Error, OSError, ValueError):
                    errors[SPEED] = "Histórico de velocidade indisponível."
            if kind not in ("speed", "clear_speed"):
                try:
                    if kind == "clear":
                        saved = self.store.query(clear=entry, days=days)
                        if entry in (CONNECT, "all"):
                            self.rounds_removed.emit()
                    else:
                        saved = self.store.query(
                            write=entry, clear=CONNECT if kind == CONNECT else None, days=days
                        )
                    errors.pop(CONNECT, None)
                except (sqlite3.Error, OSError, TypeError, ValueError):
                    errors[CONNECT] = "Não foi possível acessar o diário de verificações."
            entries = sorted(saved + speed, key=lambda r: r.at, reverse=True)
            self.changed.emit(entries, kind == "startup", " ".join(errors.values()))
