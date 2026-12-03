"""Start-up backups: a copy is made before the database opens, the newest 10 are kept, and other files are never touched."""

import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from app import backup, serve


def _database(path: Path, rows: int) -> Path:
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE listings (id INTEGER PRIMARY KEY, name TEXT)")
    conn.executemany("INSERT INTO listings (name) VALUES (?)", [(f"listing {n}",) for n in range(rows)])
    conn.commit()
    conn.close()
    return path


def test_a_backup_is_a_full_copy_of_the_database(tmp_path: Path) -> None:
    db = _database(tmp_path / "nsa.sqlite", rows=7)
    made = backup.make_backup(db, tmp_path / "backups", now=datetime(2026, 12, 3, 9, 15, 0))
    assert made is not None and made.name == "nsa-2026-12-03-091500.sqlite"
    conn = sqlite3.connect(made)
    assert conn.execute("SELECT COUNT(*) FROM listings").fetchone()[0] == 7
    conn.close()


def test_no_database_means_no_backup_and_no_folder(tmp_path: Path) -> None:
    assert backup.make_backup(tmp_path / "nothing.sqlite", tmp_path / "backups") is None
    assert not (tmp_path / "backups").exists()


def test_the_newest_ten_are_kept_and_older_ones_are_deleted(tmp_path: Path) -> None:
    db = _database(tmp_path / "nsa.sqlite", rows=1)
    start = datetime(2026, 12, 1, 8, 0, 0)
    for day in range(12):
        backup.make_backup(db, tmp_path / "backups", now=start + timedelta(hours=day))
    names = sorted(p.name for p in (tmp_path / "backups").iterdir())
    assert len(names) == 10
    oldest_kept = (start + timedelta(hours=2)).strftime("nsa-%Y-%m-%d-%H%M%S.sqlite")
    newest = (start + timedelta(hours=11)).strftime("nsa-%Y-%m-%d-%H%M%S.sqlite")
    assert names[0] == oldest_kept
    assert names[-1] == newest


def test_files_that_are_not_backups_are_never_deleted(tmp_path: Path) -> None:
    db = _database(tmp_path / "nsa.sqlite", rows=1)
    folder = tmp_path / "backups"
    folder.mkdir()
    (folder / "nsa-2026-12-03.sqlite").write_text("an older hand-made copy")
    (folder / "notes.txt").write_text("keep me")
    start = datetime(2026, 12, 1, 8, 0, 0)
    for day in range(14):
        backup.make_backup(db, folder, now=start + timedelta(hours=day))
    assert (folder / "nsa-2026-12-03.sqlite").exists()
    assert (folder / "notes.txt").exists()


def test_the_backup_is_made_before_the_server_starts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    db = _database(tmp_path / "nsa.sqlite", rows=3)
    monkeypatch.setenv("NSA_DB_PATH", str(db))
    seen: dict[str, bool] = {}

    def fake_run(app: object, **options: object) -> None:
        seen["backup_existed"] = any((tmp_path / "backups").glob("nsa-*.sqlite"))

    monkeypatch.setattr(serve.uvicorn, "run", fake_run)
    assert serve.main() == 0
    assert seen["backup_existed"] is True


def test_a_failed_backup_stops_the_start(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    db = _database(tmp_path / "nsa.sqlite", rows=3)
    monkeypatch.setenv("NSA_DB_PATH", str(db))
    (tmp_path / "backups").write_text("a file where the folder should be")
    started: list[bool] = []
    monkeypatch.setattr(serve.uvicorn, "run", lambda app, **options: started.append(True))
    assert serve.main() == 1
    assert started == []
    assert "did not start" in capsys.readouterr().err
