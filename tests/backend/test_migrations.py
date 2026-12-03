import sqlite3
from pathlib import Path

import pytest

from app import db, store


def _version(conn: sqlite3.Connection) -> int:
    return conn.execute("PRAGMA user_version").fetchone()[0]


def _build_old_database(path: Path) -> None:
    """A database exactly as migration 1 left it, with real-looking data in it."""
    old = sqlite3.connect(str(path))
    old.executescript(db.SCHEMA_V1)
    old.execute("PRAGMA user_version = 1")
    old.execute("INSERT INTO sources (id, kind, label, created_utc) VALUES (1, 'scrape', 'us-virgin-islands-001', '2026-12-01T00:00:00Z')")
    old.execute("INSERT INTO workspaces (id, name, source_id, created_utc, updated_utc) VALUES (1, 'Belle Vue Villa', 1, 'x', 'x')")
    old.execute("INSERT INTO resources (id, workspace_id, external_id, name, kind, subkind, created_utc, updated_utc) "
                "VALUES (1, 1, 'res_house', 'Belle Vue Villa', 'building', 'villa', 'x', 'x')")
    old.execute("INSERT INTO resources (id, workspace_id, external_id, parent_id, name, kind, subkind, created_utc, updated_utc) "
                "VALUES (2, 1, 'res_bed1', 1, 'Bedroom 1', 'space', 'bedroom', 'x', 'x')")
    old.execute("INSERT INTO amenities (id, resource_id, key, quantity, details_json, confidence, source_id) "
                "VALUES (1, 2, 'air_conditioning', 1, '{\"type\": \"split\"}', 'claimed', 1)")
    old.execute("INSERT INTO rules (id, workspace_id, external_id, name, type, value_cents, currency, frequency, "
                "season_start, season_end, source_id, created_utc, updated_utc) "
                "VALUES (1, 1, 'rul_rate_low', 'Low season rate', 'pricing', 40000, 'USD', 'per_night', "
                "'2026-04-16', '2026-12-14', 1, 'x', 'x')")
    old.execute("INSERT INTO rules (id, workspace_id, external_id, name, type, subtype, created_utc, updated_utc) "
                "VALUES (2, 1, 'rul_cancel', 'Cancellation', 'policy', 'cancellation', 'x', 'x')")
    old.commit()
    old.close()


def test_upgrading_an_old_database_keeps_all_its_data(tmp_path: Path) -> None:
    path = tmp_path / "old.sqlite"
    _build_old_database(path)

    conn = db.connect(path)
    assert _version(conn) == db.SCHEMA_VERSION

    workspace = store.get(conn, "workspaces", 1)
    assert workspace["name"] == "Belle Vue Villa" and workspace["source_id"] == 1

    room = store.get(conn, "resources", 2)
    assert room["parent_id"] == 1 and room["subkind"] == "bedroom"

    amenity = store.get(conn, "amenities", 1)
    assert (amenity["resource_id"], amenity["key"], amenity["quantity"]) == (2, "air_conditioning", 1)
    assert amenity["details_json"] == '{"type": "split"}'
    assert amenity["listing_id"] is None and amenity["original_name"] is None

    price = store.get(conn, "rules", 1)
    assert price["value_cents"] == 40000
    assert price["value_text"] == "40000", "existing prices get their text value filled in"

    policy = store.get(conn, "rules", 2)
    assert policy["subtype"] == "cancellation" and policy["value_text"] is None
    conn.close()


def test_upgraded_database_accepts_the_new_fields(tmp_path: Path) -> None:
    path = tmp_path / "old-new.sqlite"
    _build_old_database(path)
    conn = db.connect(path)
    listing_id = store.insert(conn, "listings", {
        "workspace_id": 1, "external_id": "lst_1", "name": "Stay", "created_utc": "x", "updated_utc": "x",
    }, source_kind="scrape")
    amenity_id = store.insert(conn, "amenities", {"listing_id": listing_id, "original_name": "Pool", "description": "Shared pool"},
                              source_kind="scrape")
    rule_id = store.insert(conn, "rules", {"workspace_id": 1, "external_id": "rul_x", "name": "Access", "type": "policy",
                                           "subtype": "access", "value_text": "public", "created_utc": "x", "updated_utc": "x"},
                           source_kind="scrape")
    assert store.get(conn, "amenities", amenity_id)["listing_id"] == listing_id
    assert store.get(conn, "rules", rule_id)["value_text"] == "public"
    conn.close()


def test_upgrade_remembers_its_version_and_does_not_run_twice(tmp_path: Path) -> None:
    path = tmp_path / "twice.sqlite"
    _build_old_database(path)
    db.connect(path).close()
    conn = db.connect(path)
    assert _version(conn) == db.SCHEMA_VERSION
    assert store.get(conn, "workspaces", 1)["name"] == "Belle Vue Villa"
    conn.close()


def test_failed_migration_changes_nothing(tmp_path: Path) -> None:
    conn = sqlite3.connect(str(tmp_path / "failing.sqlite"))
    conn.row_factory = sqlite3.Row
    broken = [(1, db.SCHEMA_V1), (2, "ALTER TABLE does_not_exist ADD COLUMN x TEXT;")]
    with pytest.raises(sqlite3.OperationalError):
        db.apply_migrations(conn, broken)
    # Migration 1 went through and is kept. Migration 2 left nothing behind.
    assert _version(conn) == 1
    tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    assert "workspaces" in tables and "field_sources" not in tables
    conn.close()


def test_migration_that_breaks_links_is_rolled_back(tmp_path: Path) -> None:
    path = tmp_path / "breaks.sqlite"
    _build_old_database(path)
    conn = sqlite3.connect(str(path))
    conn.row_factory = sqlite3.Row
    with pytest.raises(RuntimeError, match="broken link"):
        db.apply_migrations(conn, [(2, "DELETE FROM workspaces;")])
    assert _version(conn) == 1
    assert conn.execute("SELECT COUNT(*) FROM workspaces").fetchone()[0] == 1
    assert conn.execute("SELECT COUNT(*) FROM resources").fetchone()[0] == 2
    conn.close()


def test_migrations_are_numbered_in_order() -> None:
    numbers = [number for number, _ in db.MIGRATIONS]
    assert numbers == sorted(numbers) == list(range(1, len(numbers) + 1))
    assert db.SCHEMA_VERSION == numbers[-1]
