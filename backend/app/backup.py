"""Copies the database into a backups folder each time the app starts, keeping the newest 10.

Uses SQLite's own backup method, so a copy is safe even while the database is in use.
Only files named like nsa-2026-12-03-091500.sqlite are ever deleted; anything else in the folder is left alone.
"""

import re
import sqlite3
from datetime import datetime
from pathlib import Path

KEEP = 10
BACKUP_NAME = re.compile(r"^nsa-\d{4}-\d{2}-\d{2}-\d{6}\.sqlite$")


def make_backup(db_path: Path, backup_dir: Path, now: datetime | None = None) -> Path | None:
    """Copy the database to backup_dir. Returns the new file, or None when there is no database yet."""
    if not db_path.is_file():
        return None
    backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = (now or datetime.now()).strftime("%Y-%m-%d-%H%M%S")
    target = backup_dir / f"nsa-{stamp}.sqlite"
    if target.exists():  # a second start within the same second: that copy is already there
        return target
    source = sqlite3.connect(str(db_path))
    copy = sqlite3.connect(str(target))
    try:
        source.backup(copy)
    finally:
        copy.close()
        source.close()
    prune(backup_dir)
    return target


def prune(backup_dir: Path, keep: int = KEEP) -> list[Path]:
    """Delete the oldest backups so that only the newest `keep` remain. Returns the files removed."""
    backups = sorted(path for path in backup_dir.iterdir() if path.is_file() and BACKUP_NAME.match(path.name))
    removed = backups[:-keep] if len(backups) > keep else []
    for path in removed:
        path.unlink()
    return removed
