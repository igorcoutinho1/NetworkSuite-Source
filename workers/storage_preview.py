"""Prévia somente de leitura das regras de retenção por idade."""

import sqlite3
import time
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from config import JOURNAL_DAYS, NOC_DAYS, SPEED_DAYS


@dataclass(frozen=True)
class Usage:
    name: str
    size: int
    total: int
    expired: int
    policy: str


def preview(folder, journal, speed, noc, *, now=None):
    for days, choices in ((journal, JOURNAL_DAYS), (speed, SPEED_DAYS), (noc, NOC_DAYS)):
        if type(days) is not int or days not in choices:
            raise ValueError("Confira os prazos selecionados.")
    now = time.time() if now is None else now
    cut = datetime.fromtimestamp(now - speed * 86400).isoformat()
    definitions = (
        (
            "checks",
            "Diário e conectividade",
            f"{journal} dias" if journal > 1 else "1 dia",
            (("checks", "stamp<?", now - journal * 86400),),
        ),
        (
            "history",
            "Velocidade",
            f"{speed} dias" if speed else "Sem limite",
            (("speedtest_history", "datetime(timestamp)<datetime(?)" if speed else "", cut),),
        ),
        ("stability", "Estabilidade", "Manual", (("sessions", "", None),)),
        (
            "devices",
            "Equipamentos e NOC",
            f"{noc} dias · medições",
            (
                ("trend", "minute<?", int(now) - noc * 86400),
                ("health", "minute<?", int(now) - noc * 86400),
                ("incidents", "", None),
                ("noc_events", "", None),
                ("runs", "", None),
            ),
        ),
    )
    result = []
    for filename, title, policy, queries in definitions:
        path = Path(folder) / (filename + ".sqlite")
        size = total = expired = 0
        if path.is_file():
            with closing(
                sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=0.7)
            ) as db:
                db.execute("PRAGMA query_only=ON")
                db.execute("PRAGMA trusted_schema=OFF")
                db.execute("BEGIN")
                tables = {t[0] for t in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                for table, rule, value in queries:
                    if table in tables:
                        total += db.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
                        if rule:
                            expired += db.execute(
                                f"SELECT count(*) FROM {table} WHERE {rule}", (value,)
                            ).fetchone()[0]
                for suffix in ("", "-wal", "-shm", "-journal"):
                    try:
                        size += Path(str(path) + suffix).stat().st_size
                    except FileNotFoundError:
                        pass
        result.append(Usage(title, size, total, expired, policy))
    return tuple(result)
