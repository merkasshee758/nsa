"""The four location levels: business head office, each villa or car, guest points, and the copy to a meeting point.
Each must survive a save, a reload and the export."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app import db, editor, exporter, importer

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "locations-sample.json"


@pytest.fixture
def db_path(tmp_path: Path) -> Path:
    path = tmp_path / "locations.sqlite"
    conn = db.connect(path)
    importer.import_file(conn, FIXTURE)
    conn.close()
    return path


def _open(path: Path):
    return db.connect(path)


def _listing(conn, name: str) -> int:
    return conn.execute("SELECT id FROM listings WHERE name = ?", (name,)).fetchone()[0]


def _points(detail: dict) -> dict[str, dict]:
    return {p["role"]: p for p in detail["locations"]["points"]}


def test_car_rental_keeps_its_pickup_and_dropoff_separately(db_path: Path) -> None:
    conn = _open(db_path)
    try:
        car = _listing(conn, "Jeep Sample rental")
        detail = editor.listing_detail(conn, car)
        assert _points(detail)["pickup"]["address"] == "Cruz Bay ferry dock"
        assert _points(detail)["dropoff"]["address"] == "Red Hook ferry dock"
        pickup = _points(detail)["pickup"]["id"]
        editor.edit_point(conn, car, pickup, {"address": "Cruz Bay ferry dock, gate B", "latitude": 18.3376,
                                              "longitude": -64.7946})
    finally:
        conn.close()

    # Reload: a new connection, as a page refresh would make.
    conn = _open(db_path)
    try:
        car = _listing(conn, "Jeep Sample rental")
        after = editor.listing_detail(conn, car)
        assert _points(after)["pickup"]["address"] == "Cruz Bay ferry dock, gate B"
        assert _points(after)["pickup"]["latitude"] == 18.3376
        assert _points(after)["dropoff"]["address"] == "Red Hook ferry dock"
        assert _points(after)["dropoff"]["latitude"] == 18.319
    finally:
        conn.close()


def test_villa_keeps_the_office_and_the_villa_locations_apart_through_export(db_path: Path, tmp_path: Path) -> None:
    conn = _open(db_path)
    try:
        villa = _listing(conn, "Villa Sample stay")
        detail = editor.set_head_office(conn, villa, {"address": "1 Harbour Road, Cruz Bay (HQ)", "latitude": 18.334,
                                                      "longitude": -64.795})
        assert detail["locations"]["head_office"]["address"] == "1 Harbour Road, Cruz Bay (HQ)"
        assert detail["locations"]["resources"][0]["location"]["address"] == "North Shore Road 12"
        ws = conn.execute("SELECT workspace_id FROM listings WHERE id = ?", (villa,)).fetchone()[0]
        result = exporter.save_export(conn, "workspaces", [ws], directory=tmp_path)
    finally:
        conn.close()
    exported = json.loads(Path(result["file"]).read_text(encoding="utf-8"))["workspaces"][0]
    assert exported["location"]["address"] == "1 Harbour Road, Cruz Bay (HQ)"
    villa_file = next(r for r in exported["resources"] if r["name"] == "Villa Sample")
    assert villa_file["location"]["address"] == "North Shore Road 12"
    assert villa_file["location"]["latitude"] == 18.352


def test_the_jeep_pickup_and_dropoff_are_exported_with_their_roles(db_path: Path, tmp_path: Path) -> None:
    conn = _open(db_path)
    try:
        car = _listing(conn, "Jeep Sample rental")
        ws = conn.execute("SELECT workspace_id FROM listings WHERE id = ?", (car,)).fetchone()[0]
        result = exporter.save_export(conn, "workspaces", [ws], directory=tmp_path)
    finally:
        conn.close()
    exported = json.loads(Path(result["file"]).read_text(encoding="utf-8"))["workspaces"][0]
    listing = next(l for l in exported["listings"] if l["name"] == "Jeep Sample rental")
    roles = {loc["role"]: loc["address"] for loc in listing["locations"]}
    assert roles == {"pickup": "Cruz Bay ferry dock", "dropoff": "Red Hook ferry dock"}


def test_a_guest_point_needs_a_known_role_and_nothing_is_created_for_you(db_path: Path) -> None:
    conn = _open(db_path)
    try:
        villa = _listing(conn, "Villa Sample stay")
        assert editor.listing_detail(conn, villa)["locations"]["points"] == []  # no meeting point created
        with pytest.raises(editor.EditError, match="meeting point, a pickup or a dropoff"):
            editor.add_point(conn, villa, "applicability", {"address": "x"})
    finally:
        conn.close()


def test_use_the_villas_location_as_the_meeting_point_then_undo(db_path: Path) -> None:
    conn = _open(db_path)
    try:
        villa = _listing(conn, "Villa Sample stay")
        resource = editor.listing_detail(conn, villa)["locations"]["resources"][0]["id"]
        detail = editor.copy_resource_as_meeting_point(conn, villa, resource)
        (point,) = detail["locations"]["points"]
        assert point["role"] == "meeting_point"
        assert point["address"] == "North Shore Road 12" and point["latitude"] == 18.352
        # The coordinates check (on the guest points) now passes.
        assert next(c["passed"] for c in detail["checks"] if c["key"] == "coordinates") is True
        assert editor.undo_last(conn, villa)["locations"]["points"] == []
    finally:
        conn.close()


def test_the_villa_location_check_and_the_office_change_are_undoable(db_path: Path) -> None:
    conn = _open(db_path)
    try:
        villa = _listing(conn, "Villa Sample stay")
        editor.set_head_office(conn, villa, {"address": "Moved office", "latitude": 18.33, "longitude": -64.79})
        assert editor.undo_last(conn, villa)["locations"]["head_office"]["address"] == "1 Harbour Road, Cruz Bay"
    finally:
        conn.close()


def test_the_main_villa_location_is_a_nice_to_have_that_counts(db_path: Path) -> None:
    conn = _open(db_path)
    try:
        villa = _listing(conn, "Villa Sample stay")
        checks = {c["key"]: c for c in editor.listing_detail(conn, villa)["checks"]}
        assert checks["resource_location"]["passed"] is True and checks["resource_location"]["required"] is False
        assert checks["coordinates"]["passed"] is False
        assert checks["coordinates"]["missing"] == "No location on the map"
    finally:
        conn.close()


def test_a_villa_without_its_own_location_cannot_be_copied(db_path: Path) -> None:
    conn = _open(db_path)
    try:
        villa = _listing(conn, "Villa Sample stay")
        resource = editor.listing_detail(conn, villa)["locations"]["resources"][0]["id"]
        editor.set_resource_location(conn, villa, resource, {"address": None, "latitude": None, "longitude": None})
        with pytest.raises(editor.EditError, match="no location of its own yet"):
            editor.copy_resource_as_meeting_point(conn, villa, resource)
    finally:
        conn.close()


def test_extra_locations_on_a_villa_are_left_out_and_counted(db_path: Path, tmp_path: Path) -> None:
    conn = _open(db_path)
    try:
        villa = _listing(conn, "Villa Sample stay")
        resource = editor.listing_detail(conn, villa)["locations"]["resources"][0]["id"]
        conn.execute("INSERT INTO locations (owner_type, owner_id, address) VALUES ('resource', ?, 'Second gate')", (resource,))
        conn.commit()
        ws = conn.execute("SELECT workspace_id FROM listings WHERE id = ?", (villa,)).fetchone()[0]
        result = exporter.save_export(conn, "workspaces", [ws], directory=tmp_path)
    finally:
        conn.close()
    assert any(item["what"].startswith("extra locations") and item["count"] == 1 for item in result["left_out"])
