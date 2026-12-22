"""Substituição do perfil depois do encerramento das tarefas da suíte."""

import os
import secrets
import shutil
import sqlite3
from contextlib import closing, contextmanager
from datetime import datetime
from pathlib import Path

from workers.profile_backup import (
    EXT,
    FILES,
    BackupError,
    _settings,
    create_backup,
    read_backup,
)

TRANSACTION = ".nds-restore-v1"


def backup_path(root: Path, *, previous=False):
    folder = root / "backups"
    if folder.is_symlink():
        raise BackupError("A pasta de backups é um link. Confira o perfil.")
    folder.mkdir(parents=True, mode=0o700, exist_ok=True)
    name = "Antes-de-restaurar" if previous else "NetworkSuite"
    return folder / f"{name}-{datetime.now():%Y%m%d-%H%M%S}-{secrets.token_hex(3)}{EXT}"


@contextmanager
def _lock(root, *, exclusive):
    # Os leitores podem coexistir. O sistema libera o bloqueio se o processo for encerrado.
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = root / ".profile-lock"
    if path.is_symlink():
        raise BackupError("Bloqueio de perfil inválido.")
    with closing(sqlite3.connect(path, timeout=0.25)) as db:
        try:
            if not db.execute("PRAGMA user_version").fetchone()[0]:
                db.execute("PRAGMA user_version=1")
            if db.execute("PRAGMA journal_mode").fetchone()[0] != "delete":
                raise BackupError("O bloqueio do perfil não está disponível.")
            db.execute("BEGIN EXCLUSIVE" if exclusive else "BEGIN")
            db.execute("SELECT count(*) FROM sqlite_master").fetchone()
        except sqlite3.OperationalError as exc:
            raise BackupError(
                "Perfil em uso. Feche as outras janelas da suíte e tente novamente."
            ) from exc
        yield


def _check_paths(root):
    for relative in (*FILES, "database", TRANSACTION):
        path = root / relative
        if path.is_symlink() or getattr(path, "is_junction", lambda: False)():
            raise BackupError("Há um link na pasta do perfil. A restauração foi interrompida.")
        if relative in FILES and path.exists() and not path.is_file():
            raise BackupError("Caminho de perfil inesperado.")
        if relative.endswith(".sqlite") and any(
            Path(str(path) + suffix).exists() for suffix in ("-wal", "-shm", "-journal")
        ):
            raise BackupError(
                "Banco com gravações pendentes. Feche os outros aplicativos e tente novamente."
            )


def _recover(root):
    # O marcador só existe durante a troca. A recuperação pode ser retomada após outra interrupção.
    stage = root / TRANSACTION
    if not stage.exists():
        return
    _check_paths(root)
    if not (stage / "transaction-v1").is_file():
        raise BackupError("A pasta de recuperação não foi reconhecida. Confira a pasta do perfil.")
    pending = stage / "pending"
    if pending.exists():
        old = stage / "old"
        if old.is_symlink() or (old / "database").is_symlink():
            raise BackupError("Pasta de recuperação inválida.")
        for relative in FILES:
            original = old / relative
            absent = original.with_suffix(".absent")
            live = root / relative
            if original.is_symlink():
                raise BackupError("Cópia temporária inválida.")
            if original.is_file():
                os.replace(original, live)
            elif absent.is_file():
                live.unlink(missing_ok=True)
        pending.unlink()
    shutil.rmtree(stage)


@contextmanager
def profile_session(root):
    # A consulta é feita com o bloqueio ativo para impedir uma corrida com a restauração.
    while True:
        with _lock(root, exclusive=False):
            if not (root / TRANSACTION).exists():
                yield
                return
        with _lock(root, exclusive=True):
            _recover(root)


def _install(root, stage):
    old = stage / "old"
    (old / "database").mkdir(parents=True, mode=0o700)
    (root / "database").mkdir(mode=0o700, exist_ok=True)
    for relative in FILES:
        if not (root / relative).exists():
            (old / relative).with_suffix(".absent").touch()
    pending = stage / "pending"
    pending.touch()
    for relative in FILES:
        live = root / relative
        if live.exists():
            os.replace(live, old / relative)
        os.replace(stage / relative, live)
    pending.unlink()


def restore_profile(root, path, password, digest):
    with _lock(root, exclusive=True):
        _check_paths(root)
        _recover(root)
        stage = root / TRANSACTION
        stage.mkdir(mode=0o700)
        try:
            (stage / "transaction-v1").touch(exist_ok=False)
        except OSError:
            stage.rmdir()
            raise
        try:
            local = _settings(root)
            read_backup(
                path,
                password,
                digest=digest,
                target=stage,
                export_path=local["export_path"],
                noc_days=local["noc_days"],
            )
            previous = backup_path(root, previous=True)
            create_backup(root, previous, password)
            _install(root, stage)
        except Exception:
            _recover(root)
            raise
        shutil.rmtree(stage, ignore_errors=True)
        return previous
