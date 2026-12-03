"""Address lookup (OpenStreetMap Nominatim). The live service is never called here: a fake stands in for it."""

from __future__ import annotations

from pathlib import Path

import pytest

from app import db, geocode


@pytest.fixture
def conn(tmp_path: Path):
    connection = db.connect(tmp_path / "geo.sqlite")
    yield connection
    connection.close()


@pytest.fixture
def fake_service(monkeypatch):
    calls: list[str] = []

    def fake(query: str):
        calls.append(query)
        return [{"name": "1 Harbour Road, Cruz Bay", "latitude": 18.3376, "longitude": -64.7935}]

    monkeypatch.setattr(geocode, "fetch", fake)
    return calls


def test_a_search_returns_results_and_is_cached(conn, fake_service) -> None:
    first = geocode.search(conn, "1  Harbour Road,   Cruz Bay")
    assert first["cached"] is False and first["results"][0]["latitude"] == 18.3376
    again = geocode.search(conn, "1 harbour road, cruz bay")
    assert again["cached"] is True
    assert fake_service == ["1 Harbour Road, Cruz Bay"], "the same address must not be looked up twice"


def test_an_empty_search_is_refused_and_sends_nothing(conn, fake_service) -> None:
    with pytest.raises(ValueError):
        geocode.search(conn, "   ")
    assert fake_service == []


def test_a_failed_lookup_is_logged_and_nothing_is_cached(conn, monkeypatch) -> None:
    def broken(query: str):
        raise OSError("no network")

    monkeypatch.setattr(geocode, "fetch", broken)
    with pytest.raises(geocode.LookupUnavailable):
        geocode.search(conn, "Nowhere Road")
    row = conn.execute("SELECT action, is_error, message FROM activity_log").fetchone()
    assert row["action"] == "address lookup" and row["is_error"] == 1
    assert "Nowhere Road" in row["message"]
    assert conn.execute("SELECT COUNT(*) FROM geocode_cache").fetchone()[0] == 0


def test_the_lookup_cache_table_exists_after_migration(conn) -> None:
    assert conn.execute("PRAGMA user_version").fetchone()[0] >= 14
    assert conn.execute("SELECT COUNT(*) FROM geocode_cache").fetchone()[0] == 0
