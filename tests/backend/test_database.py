import sqlite3
from pathlib import Path

import pytest

from app import db, store

ALL_TABLES = {
    "sources", "imports", "workspaces", "locations", "identities", "resources", "amenities",
    "rules", "files", "listings", "relationships", "history", "activity_log", "field_sources",
}


@pytest.fixture
def conn(tmp_path: Path) -> sqlite3.Connection:
    connection = db.connect(tmp_path / "test.sqlite")
    yield connection
    connection.close()


def _table_names(conn: sqlite3.Connection) -> set[str]:
    rows = conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
    return {row["name"] for row in rows}


def _scrape(conn, table, values, source_id=None):
    return store.insert(conn, table, values, source_kind="scrape", source_id=source_id)


def _save_one_of_each(conn: sqlite3.Connection) -> dict[str, int]:
    now = store.utc_now()
    ids: dict[str, int] = {}
    ids["source"] = store.insert(conn, "sources", {"kind": "scrape", "label": "us-virgin-islands-001", "created_utc": now})
    ids["import"] = store.insert(conn, "imports", {
        "file_name": "us-virgin-islands-001-enriched-v1.seed-super-2.0.json",
        "imported_utc": now, "workspace_count": 1, "listing_count": 1, "source_id": ids["source"],
    })
    ids["workspace"] = _scrape(conn, "workspaces", {
        "external_id": "ws_belle_vue", "name": "Belle Vue Villa", "import_id": ids["import"],
        "source_id": ids["source"], "created_utc": now, "updated_utc": now,
    })
    ids["location"] = _scrape(conn, "locations", {
        "owner_type": "workspace", "owner_id": ids["workspace"], "address": "Bay Walk Mall, Office 12",
        "city": "Rodney Bay", "country_code": "LC", "latitude": 14.0755, "longitude": -60.9525,
        "source_id": ids["source"],
    })
    ids["identity"] = _scrape(conn, "identities", {
        "workspace_id": ids["workspace"], "email": "owner@bellevuevilla.example",
        "display_name": "Belle Vue Villa", "relation": "owner", "source_id": ids["source"],
    })
    ids["building"] = _scrape(conn, "resources", {
        "workspace_id": ids["workspace"], "external_id": "res_house", "name": "Belle Vue Villa",
        "type": "property", "kind": "building", "subkind": "villa", "capacity": 6,
        "description": "Three-bedroom villa", "source_id": ids["source"], "created_utc": now, "updated_utc": now,
    })
    ids["room"] = _scrape(conn, "resources", {
        "workspace_id": ids["workspace"], "external_id": "res_bed1", "parent_id": ids["building"],
        "name": "Bedroom 1 (primary)", "type": "room", "kind": "space", "subkind": "bedroom",
        "capacity": 2, "source_id": ids["source"], "created_utc": now, "updated_utc": now,
    })
    ids["amenity"] = _scrape(conn, "amenities", {
        "resource_id": ids["room"], "key": "air_conditioning", "quantity": 1,
        "details_json": '{"type": "split", "remote": true}', "confidence": "claimed", "source_id": ids["source"],
    })
    ids["rule"] = _scrape(conn, "rules", {
        "workspace_id": ids["workspace"], "external_id": "rul_rate_low", "name": "Low season rate",
        "type": "pricing", "value_cents": 40000, "value_text": "40000", "currency": "USD",
        "frequency": "per_night", "season": "low", "season_start": "2026-04-16", "season_end": "2026-12-14",
        "min_days": 3, "source_id": ids["source"], "created_utc": now, "updated_utc": now,
    })
    ids["file"] = _scrape(conn, "files", {
        "workspace_id": ids["workspace"], "external_id": "fil_front", "name": "villa-front.jpg",
        "url": "https://example.com/villa-front.jpg", "photo_type": "cover", "permission": "allowed",
        "source_id": ids["source"],
    })
    ids["listing"] = _scrape(conn, "listings", {
        "workspace_id": ids["workspace"], "external_id": "lst_villa", "name": "Belle Vue Villa Stay",
        "category": "stay", "primary_category": "stays", "description": "Three-bedroom villa",
        "booking_mode": "request_only", "is_bookable": 1, "lifecycle_state": "active",
        "rule_ids_json": '["rul_rate_low"]', "composition_json": "[]", "status": "in_progress",
        "source_id": ids["source"], "created_utc": now, "updated_utc": now,
    })
    ids["relationship"] = _scrape(conn, "relationships", {
        "workspace_id": ids["workspace"], "source_type": "listing", "source_external_id": "lst_villa",
        "target_type": "rule", "target_external_id": "rul_rate_low", "role": None,
    })
    ids["history"] = store.insert(conn, "history", {
        "listing_id": ids["listing"], "changed_utc": now, "snapshot_json": "{}", "note": "first save",
    })
    ids["log"] = store.insert(conn, "activity_log", {
        "created_local": store.local_now(), "created_utc": now, "action": "import",
        "workspace_id": ids["workspace"], "file_name": "us-virgin-islands-001", "message": "loaded 1 workspace",
    })
    return ids


# ---------------------------------------------------------------- schema and round trip

def test_all_tables_are_created(conn) -> None:
    assert ALL_TABLES <= _table_names(conn)


def test_fresh_database_is_at_the_latest_version(conn) -> None:
    assert conn.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION


def test_wal_mode_is_on_for_a_file_database(conn) -> None:
    assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"


def test_save_and_read_back_one_of_each(conn) -> None:
    ids = _save_one_of_each(conn)
    assert store.get(conn, "sources", ids["source"])["kind"] == "scrape"
    assert store.get(conn, "imports", ids["import"])["workspace_count"] == 1
    assert store.get(conn, "workspaces", ids["workspace"])["external_id"] == "ws_belle_vue"
    location = store.get(conn, "locations", ids["location"])
    assert (location["owner_type"], location["country_code"], location["latitude"]) == ("workspace", "LC", 14.0755)
    assert store.get(conn, "identities", ids["identity"])["relation"] == "owner"
    building = store.get(conn, "resources", ids["building"])
    assert (building["kind"], building["subkind"], building["parent_id"]) == ("building", "villa", None)
    assert store.get(conn, "resources", ids["room"])["parent_id"] == ids["building"]
    amenity = store.get(conn, "amenities", ids["amenity"])
    assert (amenity["key"], amenity["quantity"], amenity["confidence"]) == ("air_conditioning", 1, "claimed")
    rule = store.get(conn, "rules", ids["rule"])
    assert rule["value_cents"] == 40000 and rule["value_text"] == "40000" and rule["currency"] == "USD"
    assert store.get(conn, "files", ids["file"])["url"].startswith("https://")
    listing = store.get(conn, "listings", ids["listing"])
    assert listing["status"] == "in_progress" and listing["is_bookable"] == 1
    link = store.get(conn, "relationships", ids["relationship"])
    assert (link["source_type"], link["target_external_id"]) == ("listing", "rul_rate_low")
    assert store.get(conn, "history", ids["history"])["note"] == "first save"
    assert store.get(conn, "activity_log", ids["log"])["action"] == "import"


def test_data_survives_closing_and_reopening(tmp_path: Path) -> None:
    path = tmp_path / "reopen.sqlite"
    first = db.connect(path)
    ids = _save_one_of_each(first)
    first.close()
    second = db.connect(path)
    assert store.get(second, "listings", ids["listing"])["name"] == "Belle Vue Villa Stay"
    second.close()


# ---------------------------------------------------------------- 1. values kept exactly

def test_policy_rule_value_text_survives_save_and_reload(tmp_path: Path) -> None:
    path = tmp_path / "policy.sqlite"
    first = db.connect(path)
    workspace = _scrape(first, "workspaces", {"name": "W", "created_utc": store.utc_now(), "updated_utc": store.utc_now()})
    rule_id = _scrape(first, "rules", {
        "workspace_id": workspace, "external_id": "rul_cancel", "name": "Cancellation",
        "type": "policy", "subtype": "cancellation", "value_text": "moderate",
        "created_utc": store.utc_now(), "updated_utc": store.utc_now(),
    })
    first.close()
    second = db.connect(path)
    rule = store.get(second, "rules", rule_id)
    assert rule["value_text"] == "moderate"
    assert rule["value_cents"] is None
    second.close()


@pytest.mark.parametrize("value", ["public", "blocked", "moderate", "Yes, 2 nights minimum", "08:00-16:00"])
def test_non_pricing_values_are_kept_exactly(conn, value: str) -> None:
    now = store.utc_now()
    workspace = _scrape(conn, "workspaces", {"name": "W", "created_utc": now, "updated_utc": now})
    rule_id = _scrape(conn, "rules", {
        "workspace_id": workspace, "external_id": "r", "name": "Rule", "type": "policy",
        "value_text": value, "created_utc": now, "updated_utc": now,
    })
    assert store.get(conn, "rules", rule_id)["value_text"] == value


# ---------------------------------------------------------------- 2. old-format amenities

def test_old_format_amenity_on_a_listing_keeps_its_fields(conn) -> None:
    now = store.utc_now()
    workspace = _scrape(conn, "workspaces", {"name": "W", "created_utc": now, "updated_utc": now})
    listing = _scrape(conn, "listings", {
        "workspace_id": workspace, "external_id": "lst_1", "name": "Villa", "created_utc": now, "updated_utc": now,
    })
    amenity_id = _scrape(conn, "amenities", {
        "listing_id": listing, "external_id": "amn_12", "original_name": "Ceiling Fan",
        "category": "Comfort", "description": "Fan in every room",
    })
    amenity = store.get(conn, "amenities", amenity_id)
    assert amenity["listing_id"] == listing and amenity["resource_id"] is None
    assert (amenity["external_id"], amenity["original_name"], amenity["category"]) == ("amn_12", "Ceiling Fan", "Comfort")
    assert amenity["description"] == "Fan in every room" and amenity["key"] is None


def test_amenity_must_belong_to_exactly_one_resource_or_listing(conn) -> None:
    now = store.utc_now()
    workspace = _scrape(conn, "workspaces", {"name": "W", "created_utc": now, "updated_utc": now})
    listing = _scrape(conn, "listings", {"workspace_id": workspace, "external_id": "l", "name": "L", "created_utc": now, "updated_utc": now})
    resource = _scrape(conn, "resources", {"workspace_id": workspace, "external_id": "r", "name": "R", "created_utc": now, "updated_utc": now})
    with pytest.raises(sqlite3.IntegrityError):
        _scrape(conn, "amenities", {"key": "pool"})
    with pytest.raises(sqlite3.IntegrityError):
        _scrape(conn, "amenities", {"key": "pool", "resource_id": resource, "listing_id": listing})


def test_amenity_needs_a_key_or_an_original_name(conn) -> None:
    now = store.utc_now()
    workspace = _scrape(conn, "workspaces", {"name": "W", "created_utc": now, "updated_utc": now})
    resource = _scrape(conn, "resources", {"workspace_id": workspace, "external_id": "r", "name": "R", "created_utc": now, "updated_utc": now})
    with pytest.raises(sqlite3.IntegrityError):
        _scrape(conn, "amenities", {"resource_id": resource})


# ---------------------------------------------------------------- 3. field sources and hand edits

def test_every_saved_field_records_its_source(conn) -> None:
    now = store.utc_now()
    workspace = _scrape(conn, "workspaces", {"name": "W", "created_utc": now, "updated_utc": now})
    resource = _scrape(conn, "resources", {
        "workspace_id": workspace, "external_id": "res_house", "name": "Villa", "kind": "building", "created_utc": now, "updated_utc": now,
    })
    source = field_source_for(conn, "resources", resource, "kind")
    assert source["source_kind"] == "scrape"
    assert source["edited_by_hand"] == 0 and source["approved_by_hand"] == 0
    assert field_source_for(conn, "resources", resource, "name")["source_kind"] == "scrape"


def field_source_for(conn, table, row_id, name):
    return store.field_source(conn, table, row_id, name)


def test_saving_a_tracked_row_without_a_source_is_refused(conn) -> None:
    now = store.utc_now()
    with pytest.raises(ValueError, match="needs a source"):
        store.insert(conn, "workspaces", {"name": "No source", "created_utc": now, "updated_utc": now})


def test_unknown_source_kind_is_refused(conn) -> None:
    now = store.utc_now()
    with pytest.raises(ValueError, match="unknown source"):
        store.insert(conn, "workspaces", {"name": "W", "created_utc": now, "updated_utc": now}, source_kind="guess")


def test_typed_value_is_marked_as_edited_by_hand(conn) -> None:
    now = store.utc_now()
    workspace = _scrape(conn, "workspaces", {"name": "W", "created_utc": now, "updated_utc": now})
    resource = _scrape(conn, "resources", {"workspace_id": workspace, "external_id": "r", "name": "R", "capacity": 4, "created_utc": now, "updated_utc": now})
    store.set_by_hand(conn, "resources", resource, "capacity", 6)
    assert store.get(conn, "resources", resource)["capacity"] == 6
    source = store.field_source(conn, "resources", resource, "capacity")
    assert source["source_kind"] == "me" and source["edited_by_hand"] == 1


def test_import_never_overwrites_a_hand_edited_field(conn) -> None:
    now = store.utc_now()
    workspace = _scrape(conn, "workspaces", {"name": "W", "created_utc": now, "updated_utc": now})
    resource = _scrape(conn, "resources", {"workspace_id": workspace, "external_id": "r", "name": "R", "created_utc": now, "updated_utc": now})
    store.set_by_hand(conn, "resources", resource, "capacity", 6)
    result = store.fill_from_import(conn, "resources", resource, {"capacity": 9}, source_kind="scrape")
    assert "capacity" not in result.written
    assert ("capacity", "edited or approved by hand") in result.skipped
    assert store.get(conn, "resources", resource)["capacity"] == 6


def test_import_fills_only_empty_fields_and_records_its_source(conn) -> None:
    now = store.utc_now()
    workspace = _scrape(conn, "workspaces", {"name": "W", "created_utc": now, "updated_utc": now})
    resource = _scrape(conn, "resources", {"workspace_id": workspace, "external_id": "r", "name": "Villa", "created_utc": now, "updated_utc": now})
    result = store.fill_from_import(
        conn, "resources", resource,
        {"name": "Other name", "kind": "building", "subkind": "villa", "capacity": 6},
        source_kind="pdf",
    )
    assert sorted(result.written) == ["capacity", "kind", "subkind"]
    assert ("name", "already has a value") in result.skipped
    row = store.get(conn, "resources", resource)
    assert row["name"] == "Villa" and row["kind"] == "building" and row["capacity"] == 6
    assert store.field_source(conn, "resources", resource, "kind")["source_kind"] == "pdf"
    assert store.field_source(conn, "resources", resource, "kind")["edited_by_hand"] == 0


def test_import_cannot_claim_to_be_a_person(conn) -> None:
    now = store.utc_now()
    workspace = _scrape(conn, "workspaces", {"name": "W", "created_utc": now, "updated_utc": now})
    resource = _scrape(conn, "resources", {"workspace_id": workspace, "external_id": "r", "name": "R", "created_utc": now, "updated_utc": now})
    with pytest.raises(ValueError, match="cannot use the source 'me'"):
        store.fill_from_import(conn, "resources", resource, {"capacity": 2}, source_kind="me")


def test_approving_a_field_records_the_approval(conn) -> None:
    now = store.utc_now()
    workspace = _scrape(conn, "workspaces", {"name": "W", "created_utc": now, "updated_utc": now})
    resource = _scrape(conn, "resources", {"workspace_id": workspace, "external_id": "r", "name": "R", "created_utc": now, "updated_utc": now})
    store.approve(conn, "resources", resource, "name")
    assert store.field_source(conn, "resources", resource, "name")["approved_by_hand"] == 1


def test_unknown_field_names_are_refused(conn) -> None:
    now = store.utc_now()
    workspace = _scrape(conn, "workspaces", {"name": "W", "created_utc": now, "updated_utc": now})
    resource = _scrape(conn, "resources", {"workspace_id": workspace, "external_id": "r", "name": "R", "created_utc": now, "updated_utc": now})
    with pytest.raises(ValueError, match="has no field"):
        store.set_by_hand(conn, "resources", resource, "colour; DROP TABLE resources", "red")
    with pytest.raises(ValueError, match="has no field"):
        store.fill_from_import(conn, "resources", resource, {"colour": "red"}, source_kind="scrape")


def test_hand_edits_are_refused_for_tables_without_sources(conn) -> None:
    with pytest.raises(ValueError, match="does not keep field sources"):
        store.set_by_hand(conn, "history", 1, "note", "x")


# ---------------------------------------------------------------- prices and the activity log

def test_prices_must_be_whole_cents(conn) -> None:
    now = store.utc_now()
    workspace = _scrape(conn, "workspaces", {"name": "W", "created_utc": now, "updated_utc": now})
    base = {"workspace_id": workspace, "name": "Rate", "type": "pricing", "created_utc": now, "updated_utc": now}
    with pytest.raises(TypeError, match="whole number of cents"):
        _scrape(conn, "rules", {**base, "external_id": "r1", "value_cents": 400.5})
    with pytest.raises(TypeError, match="whole number of cents"):
        _scrape(conn, "rules", {**base, "external_id": "r2", "value_cents": 40000.0})
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO rules (workspace_id, external_id, name, value_cents, created_utc, updated_utc) "
            "VALUES (?, 'r5', 'Rate', 400.5, 'x', 'x')",
            (workspace,),
        )
    with pytest.raises(sqlite3.IntegrityError):
        _scrape(conn, "rules", {**base, "external_id": "r3", "value_cents": -1})
    assert _scrape(conn, "rules", {**base, "external_id": "r4", "value_cents": 40000}) > 0


def test_activity_log_refuses_edits_and_deletes(conn) -> None:
    log_id = store.insert(conn, "activity_log", {
        "created_local": store.local_now(), "created_utc": store.utc_now(), "action": "edit",
        "message": "original line",
    })
    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        with conn:
            conn.execute("UPDATE activity_log SET message = 'changed' WHERE id = ?", (log_id,))
    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        with conn:
            conn.execute("DELETE FROM activity_log WHERE id = ?", (log_id,))
    assert store.get(conn, "activity_log", log_id)["message"] == "original line"


def test_child_rows_must_point_at_a_real_workspace(conn) -> None:
    now = store.utc_now()
    with pytest.raises(sqlite3.IntegrityError):
        _scrape(conn, "resources", {"workspace_id": 9999, "external_id": "res_x", "name": "Orphan", "created_utc": now, "updated_utc": now})


def test_external_ids_are_unique_inside_a_workspace(conn) -> None:
    now = store.utc_now()
    first = _scrape(conn, "workspaces", {"name": "A", "created_utc": now, "updated_utc": now})
    second = _scrape(conn, "workspaces", {"name": "B", "created_utc": now, "updated_utc": now})
    _scrape(conn, "files", {"workspace_id": first, "external_id": "fil_1", "name": "a.jpg"})
    with pytest.raises(sqlite3.IntegrityError):
        _scrape(conn, "files", {"workspace_id": first, "external_id": "fil_1", "name": "b.jpg"})
    assert _scrape(conn, "files", {"workspace_id": second, "external_id": "fil_1", "name": "c.jpg"}) > 0


def test_database_path_can_be_set_by_environment(tmp_path: Path, monkeypatch) -> None:
    target = tmp_path / "chosen.sqlite"
    monkeypatch.setenv("NSA_DB_PATH", str(target))
    assert db.database_path() == target
    monkeypatch.delenv("NSA_DB_PATH")
    assert db.database_path() == db.DEFAULT_DB_PATH


def test_unknown_table_names_are_refused(conn) -> None:
    with pytest.raises(ValueError):
        store.insert(conn, "users; DROP TABLE workspaces", {"x": 1})
