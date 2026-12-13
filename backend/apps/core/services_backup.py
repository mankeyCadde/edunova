"""Database backups (Phase 14): SQLite's online backup API, into settings.BACKUP_DIR (never served).

* A consistent copy is taken while the site keeps running (sqlite3 `Connection.backup`).
* The copy is checked (`PRAGMA integrity_check`) before it is kept; it is written as `<name>.part`
  and renamed only when complete, with owner-only permissions (0600; folder 0700).
* The newest `settings.BACKUP_KEEP` files are kept, older `edunova-*.sqlite3` files are removed.
* Backups are never downloadable through the web: they contain every account's password hash.
  Restore = stop the server and copy a backup over the database file (BACKEND_PROGRESS.md §10).
* Other databases (PostgreSQL) answer 409: use the database's own tools (pg_dump).
"""
import os
import re
import sqlite3
from datetime import datetime
from pathlib import Path

from django.conf import settings
from django.db import connection
from django.utils import timezone

NAME_RE = re.compile(r"^edunova-\d{8}-\d{6}(?:-\d+)?\.sqlite3$")


class BackupUnavailable(Exception):
    pass


def backup_dir() -> Path:
    return Path(settings.BACKUP_DIR)


def _info(path: Path) -> dict:
    stat = path.stat()
    return {"name": path.name, "size": stat.st_size,
            "created_at": datetime.fromtimestamp(stat.st_mtime, tz=timezone.get_current_timezone())}


def list_backups() -> list[dict]:
    folder = backup_dir()
    if not folder.is_dir():
        return []
    files = [p for p in folder.iterdir() if p.is_file() and NAME_RE.match(p.name)]
    return [_info(p) for p in sorted(files, key=lambda p: (p.stat().st_mtime, p.name), reverse=True)]


def _prune(keep: int):
    for old in list_backups()[keep:]:
        (backup_dir() / old["name"]).unlink(missing_ok=True)


def create_backup() -> dict:
    if connection.vendor != "sqlite":
        raise BackupUnavailable("Backups from this page work with SQLite only. Use your database's own backup tool (e.g. pg_dump).")
    folder = backup_dir()
    folder.mkdir(parents=True, exist_ok=True)
    os.chmod(folder, 0o700)
    stamp = timezone.localtime().strftime("%Y%m%d-%H%M%S")
    name, n = f"edunova-{stamp}.sqlite3", 1
    while (folder / name).exists():
        n += 1
        name = f"edunova-{stamp}-{n}.sqlite3"
    final, part = folder / name, folder / f"{name}.part"
    if connection.in_atomic_block:
        # Copying a connection's own database while it holds an open write transaction would wait forever.
        raise RuntimeError("create_backup() must run outside a database transaction (autocommit).")
    connection.ensure_connection()
    target = sqlite3.connect(part)
    try:
        connection.connection.backup(target)
        result = target.execute("PRAGMA integrity_check").fetchone()[0]
    finally:
        target.close()
    if result != "ok":
        part.unlink(missing_ok=True)
        raise BackupUnavailable("The backup copy failed its integrity check and was discarded.")
    os.chmod(part, 0o600)
    os.replace(part, final)
    _prune(max(1, settings.BACKUP_KEEP))
    return _info(final)
