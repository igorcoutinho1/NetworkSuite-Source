"""NDSB 2. Cópia autenticada dos dados lógicos do perfil, sem arquivos nem SQL externos."""

import hashlib
import io
import json
import math
import os
import re
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.argon2 import Argon2id

from config import NOC_DAYS, NOC_DEFAULTS, defaults, parse_settings
from constants import APP_VERSION
from workers.backup_schema import SCHEMAS
from workers.device_history import MAX_DEVICES, Device
from workers.incidents import validate_event
from workers.services import Service
from workers.stability_history import Archive

LEGACY = b"NDSB\x01"
MAGIC = b"NDSB\x02"
HEADER = len(MAGIC) + 16 + 12
MAX_DATA = 128 * 1024 * 1024
MAX_RECORD = 4 * 1024 * 1024
EXT = ".ndsbak"
FILES = ("settings.json", *(f"database/{name}.sqlite" for name in SCHEMAS))


class BackupError(ValueError):
    """Aviso que pode ser mostrado sem expor dados do perfil."""


@dataclass(frozen=True)
class Preview:
    created: datetime
    version: str
    counts: dict
    digest: bytes
    lookup_ip: bool
    show_ip: bool


def _key(password, salt):
    if not 12 <= len(password) <= 256 or not password.strip():
        raise BackupError("Use uma senha de 12 a 256 caracteres.")
    # Segundo perfil recomendado pela RFC 9106. O arquivo não controla o custo.
    return Argon2id(salt=salt, length=32, iterations=3, lanes=4, memory_cost=65536).derive(
        password.encode("utf-8")
    )


def _encrypt(data, password):
    salt, nonce = os.urandom(16), os.urandom(12)
    header = MAGIC + salt + nonce
    return header + AESGCM(_key(password, salt)).encrypt(nonce, data, header)


def _decrypt(blob, password):
    if not blob.startswith((MAGIC, LEGACY)) or not HEADER + 16 < len(blob) <= MAX_DATA + HEADER + 16:
        raise BackupError("Arquivo incompleto, grande demais ou de uma versão incompatível.")
    header = blob[:HEADER]
    try:
        return AESGCM(_key(password, header[-28:-12])).decrypt(header[-12:], blob[HEADER:], header)
    except InvalidTag:
        raise BackupError(
            "Senha incorreta ou arquivo alterado. Confira a senha e a cópia escolhida."
        ) from None


def _layout(db):
    tables = db.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY rowid"
    )
    return {
        name: {row[1]: row[2] for row in db.execute(f'PRAGMA table_info("{name}")')}
        for (name,) in tables
    }


def _settings(root):
    path = root / "settings.json"
    if not path.exists():
        return defaults()
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 65536:
        raise BackupError("Confira o arquivo de configurações deste computador.")
    return parse_settings(json.loads(path.read_bytes()))


def _append(buf, record):
    line = json.dumps(record, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")
    if len(line) > MAX_RECORD or buf.tell() + len(line) + 1 > MAX_DATA:
        raise BackupError("O perfil excede 128 MiB ou contém um registro acima de 4 MiB.")
    buf.write(line + b"\n")


def _snapshot(root):
    buf = io.BytesIO()
    preferences = _settings(root)
    # O destino dos relatórios e a retenção das séries são locais à instalação.
    del preferences["export_path"], preferences["noc_days"]
    _append(buf, [datetime.now(UTC).isoformat(), APP_VERSION, preferences])
    for key, schema in SCHEMAS.items():
        path = root / "database" / f"{key}.sqlite"
        with closing(sqlite3.connect(":memory:")) as template:
            template.executescript(schema)
            layout = _layout(template)
        if not path.exists():
            for table in layout:
                _append(buf, table)
            continue
        if path.is_symlink() or not path.is_file():
            raise BackupError("O perfil contém um caminho de dados inválido.")
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=2)) as db:
            db.execute("PRAGMA trusted_schema=OFF")
            db.execute("BEGIN")
            known = {
                row[0]
                for row in db.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
                )
            }
            if known - layout.keys():
                raise BackupError("O banco contém tabelas de outra versão. A cópia foi interrompida.")
            for table, columns in layout.items():
                _append(buf, table)
                if table not in known:
                    continue
                cursor = db.execute(f'SELECT * FROM "{table}" ORDER BY rowid')
                fields = [field[0] for field in cursor.description]
                if fields != list(columns):
                    raise BackupError("A estrutura dos históricos não corresponde à versão da suíte.")
                for row in cursor:
                    _append(buf, row)
    _append(buf, "end")
    return buf.getvalue()


def _records(stream):
    while line := stream.readline(MAX_RECORD + 1):
        if not line.endswith(b"\n"):
            raise BackupError("Registro incompleto ou muito grande.")
        yield json.loads(line)


def _validate_row(table, columns, row, count):
    if not isinstance(row, list) or len(row) != len(columns):
        raise BackupError("Registro com formato inválido.")
    for field, kind, value in zip(columns, columns.values(), row, strict=True):
        if value is None and field not in {"id", "key", "test_id", "device", "channel", "run", "minute"}:
            continue
        if kind == "INTEGER" and type(value) is int and -(2**63) <= value < 2**63:
            continue
        if kind == "REAL" and type(value) in (int, float) and math.isfinite(value):
            continue
        if kind == "TEXT" and isinstance(value, str) and "\x00" not in value:
            continue
        raise BackupError("O backup contém um valor inválido.")
    if table == "devices":
        if count >= MAX_DEVICES or not row[0]:
            raise BackupError("Cadastro de equipamentos inválido.")
        Device.create(row[1], row[2], row[0])
    elif table == "services":
        Service(*row[2:])
    elif table == "noc_events":
        validate_event(row)
    elif table == "sessions":
        if row[7] not in (0, 1):
            raise BackupError("Sessão de estabilidade inválida.")
        Archive.parse_row(row)


def _unpack(data, digest, target=None, export_path=None, *, legacy=False, noc_days=NOC_DAYS[0]):
    """Reconstrói tabelas conhecidas. A prévia usa apenas bancos em memória."""
    records = _records(io.BytesIO(data))
    created, version, settings = next(records, (None, None, None))
    expected = defaults()
    del expected["export_path"], expected["noc_days"]
    if legacy and isinstance(settings, dict):
        if NOC_DEFAULTS.keys() & settings.keys():
            raise BackupError("Preferências incompatíveis com o formato antigo.")
        settings = {**settings, **NOC_DEFAULTS}
    if (
        not isinstance(version, str)
        or not re.fullmatch(r"[0-9]{1,4}(\.[0-9]{1,4}){2}", version)
        or not isinstance(settings, dict)
        or settings.keys() != expected.keys()
        or any(type(settings[k]) is not type(v) for k, v in expected.items())
    ):
        raise BackupError("Metadados ou preferências incompatíveis.")
    stamp = datetime.fromisoformat(created)
    normalized = parse_settings(settings)
    if stamp.tzinfo is None or any(normalized[k] != v for k, v in settings.items()):
        raise BackupError("Data ou preferências inválidas.")
    if target is not None:
        (target / "database").mkdir(mode=0o700)
        normalized["export_path"] = export_path
        normalized["noc_days"] = noc_days
        (target / "settings.json").write_text(
            json.dumps(normalized, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    counts = {}
    current = next(records, None)
    for key, schema in SCHEMAS.items():
        path = target / "database" / f"{key}.sqlite" if target is not None else ":memory:"
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("PRAGMA trusted_schema=OFF")
            db.execute("PRAGMA foreign_keys=ON")
            db.executescript(schema)
            for table, columns in _layout(db).items():
                if legacy and table == "noc_events":
                    counts[table] = 0
                    continue
                if current != table:
                    raise BackupError("Faltam dados ou há tabelas inesperadas no backup.")
                statement = f'INSERT INTO "{table}" VALUES ({",".join("?" for _ in columns)})'
                counts[table] = 0
                current = next(records, None)
                while isinstance(current, list):
                    _validate_row(table, columns, current, counts[table])
                    db.execute(statement, current)
                    counts[table] += 1
                    current = next(records, None)
    if current != "end" or any(True for _ in records):
        raise BackupError("O backup está incompleto ou contém dados extras.")
    return Preview(
        stamp, version, counts, digest, settings["lookup_public_ip"], settings["show_public_ip"]
    )


def read_backup(path, password, *, digest=None, target=None, export_path=None, noc_days=NOC_DAYS[0]):
    if path.is_symlink() or not path.is_file() or path.suffix.lower() != EXT:
        raise BackupError("Escolha um arquivo de backup .ndsbak.")
    limit = MAX_DATA + HEADER + 16
    if path.stat().st_size > limit:
        raise BackupError("O backup excede o limite de tamanho.")
    with path.open("rb") as file:
        blob = file.read(limit + 1)
    actual = hashlib.sha256(blob).digest()
    if digest is not None and actual != digest:
        raise BackupError("O arquivo mudou depois da verificação. Abra a cópia novamente.")
    return _unpack(
        _decrypt(blob, password),
        actual,
        target,
        export_path,
        legacy=blob.startswith(LEGACY),
        noc_days=noc_days,
    )


def create_backup(root: Path, path: Path, password: str):
    if path.suffix.lower() != EXT:
        raise BackupError("Use a extensão .ndsbak.")
    if path.exists() or path.is_symlink():
        raise BackupError(
            "Já existe um arquivo com esse nome. Escolha outro para manter a cópia anterior."
        )
    if (root / "database").is_symlink():
        raise BackupError("A pasta de dados é um link. Confira o perfil local.")
    blob = _encrypt(_snapshot(root), password)
    digest = hashlib.sha256(blob).digest()
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o600)
    try:
        with os.fdopen(fd, "wb") as file:
            file.write(blob)
            file.flush()
            os.fsync(file.fileno())
        del blob
        return read_backup(path, password, digest=digest)
    except Exception:
        path.unlink(missing_ok=True)
        raise
