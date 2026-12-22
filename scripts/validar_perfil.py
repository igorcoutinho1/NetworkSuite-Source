"""Ensaia a ida e a volta de um perfil fictício. Não abre o perfil do usuário."""

import argparse
import json
import sqlite3
import sys
import time
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from config import defaults
from workers import noc
from workers.check_history import Entry, Journal
from workers.device_history import Inventory
from workers.profile_backup import create_backup, read_backup
from workers.profile_restore import restore_profile
from workers.services import Service

# Valor público exclusivo do ensaio automatizado com dados fictícios.
FIXTURE_PASSWORD = "somente-perfil-sintetico"
DEVICE = "Rádio de laboratório"
SERVICE = Service("HTTPS", 443)


def run(stage, exchange, root):
    database = root / "database"
    inventory = Inventory(database / "devices.sqlite")
    journal = Journal(database / "checks.sqlite", database / "history.sqlite")
    settings = root / "settings.json"
    destination = str(root / "Relatórios")
    retention = 8 if stage == "retorno" else 15
    settings.write_text(
        json.dumps(
            dict(defaults(), export_path=destination, noc_days=retention, summary_only=stage == "origem")
        ),
        encoding="utf-8",
    )

    if stage == "origem":
        inventory.devices()
        device = inventory.register(DEVICE, "192.0.2.22")
        noc.configure(inventory, device, SERVICE)
        for name in ("Wi-Fi", "MTR", "Rede local"):
            journal.query(Entry(time.time(), name, "Medição", "Sessão de laboratório"))
        create_backup(root, exchange / "ida.ndsbak", FIXTURE_PASSWORD)
        print("Perfil sintético criado com 3 verificações e um serviço.")
        return

    source = exchange / ("ida.ndsbak" if stage == "retorno" else "volta.ndsbak")
    preview = read_backup(source, FIXTURE_PASSWORD)
    journal.query(Entry(time.time(), "Ping", "Antes da restauração", "Perfil de destino"))
    start = time.perf_counter()
    previous = restore_profile(root, source, FIXTURE_PASSWORD, preview.digest)
    elapsed = time.perf_counter() - start
    assert read_backup(previous, FIXTURE_PASSWORD).counts["checks"] == 1
    restored = json.loads(settings.read_bytes())
    assert restored["export_path"] == destination and restored["noc_days"] == retention
    assert restored["summary_only"] is True
    devices = inventory.devices()
    assert len(devices) == 1 and devices[0].name == DEVICE
    assert noc.services(inventory)[devices[0].key][1] == SERVICE
    expected = ["Rede local", "RRT", "Wi-Fi"]
    if stage == "conferir":
        expected.insert(0, "Consulta DNS")
    assert preview.counts["checks"] == len(expected)
    assert [r.name for r in journal.query()] == expected
    for path in database.glob("*.sqlite"):
        with closing(sqlite3.connect(path)) as db:
            assert db.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
            assert not db.execute("PRAGMA foreign_key_check").fetchall()
    print(
        f"{sys.platform} · {len(expected)} verificações · restauração em {elapsed:.3f} s · integridade OK"
    )
    if stage == "retorno":
        journal.query(Entry(time.time(), "Consulta DNS", "Retorno", "Registro de teste"))
        create_backup(root, exchange / "volta.ndsbak", FIXTURE_PASSWORD)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("origem", "retorno", "conferir"))
    parser.add_argument("exchange", type=Path)
    args = parser.parse_args()
    args.exchange.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory() as folder:
        run(args.stage, args.exchange, Path(folder))
