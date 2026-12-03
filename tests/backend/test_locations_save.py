"""One save for all the map's location changes: each role saves to the right place, one log entry, one undo."""

from __future__ import annotations

from pathlib import Path

import pytest

from app import db, editor, importer

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "locations-sample.json"


@pytest.fixture
def conn(tmp_path: Path):
    path = tmp_path / "save.sqlite"
    setup = db.connect(path)
    importer.import_file(setup, FIXTURE)
    setup.close()
    connection = db.connect(path)
    yield connection
    connection.close()


def _listing(conn, name: str) -> int:
    return conn.execute("SELECT id FROM listings WHERE name = ?", (name,)).fetchone()[0]


def _resource(conn, listing_id: int, name: str) -> int:
    return next(r["id"] for r in editor.listing_detail(conn, listing_id)["locations"]["resources"] if r["name"] == name)


def test_each_role_saves_to_its_own_place(conn) -> None:
    villa = _listing(conn, "Villa Sample stay")
    villa_res = _resource(conn, villa, "Villa Sample")
    detail = editor.save_locations(conn, villa, [
        {"op": "head_office", "address": "1 Harbour Road, Cruz Bay", "latitude": 18.3395, "longitude": -64.7921},
        {"op": "resource", "resource_id": villa_res, "address": "North Shore Road 12", "latitude": 18.3541, "longitude": -64.7622},
        {"op": "point", "id": None, "role": "dropoff", "address": "Red Hook ferry dock", "latitude": 18.4, "longitude": -64.8},
    ])
    locations = detail["locations"]
    assert (locations["head_office"]["latitude"], locations["head_office"]["longitude"]) == (18.3395, -64.7921)
    villa_loc = next(r for r in locations["resources"] if r["id"] == villa_res)["location"]
    assert (villa_loc["latitude"], villa_loc["longitude"]) == (18.3541, -64.7622)
    dropoff = [p for p in locations["points"] if p["role"] == "dropoff"]
    assert len(dropoff) == 1 and dropoff[0]["address"] == "Red Hook ferry dock"


def test_one_save_is_one_log_entry_and_one_undo(conn) -> None:
    villa = _listing(conn, "Villa Sample stay")
    before = editor.listing_detail(conn, villa)["locations"]
    editor.save_locations(conn, villa, [
        {"op": "point", "id": None, "role": "pickup", "address": "Cruz Bay ferry dock", "latitude": 18.33, "longitude": -64.79},
        {"op": "head_office", "address": "1 Harbour Road, Cruz Bay", "latitude": 18.1, "longitude": -64.1},
    ])
    entries = conn.execute("SELECT COUNT(*) FROM activity_log WHERE listing_id = ? AND message LIKE '%locations saved%'",
                           (villa,)).fetchone()[0]
    assert entries == 1
    undone = editor.undo_last(conn, villa)["locations"]
    assert undone["points"] == before["points"]
    assert undone["head_office"]["latitude"] == before["head_office"]["latitude"]


def test_a_guest_point_moves_to_a_role_and_removal_is_saved(conn) -> None:
    jeep = _listing(conn, "Jeep Sample rental")
    point = editor.listing_detail(conn, jeep)["locations"]["points"][0]
    detail = editor.save_locations(conn, jeep, [
        {"op": "point", "id": point["id"], "role": "meeting_point", "address": point["address"],
         "latitude": 18.3, "longitude": -64.8},
    ])
    assert sorted(p["role"] for p in detail["locations"]["points"]) == ["dropoff", "meeting_point"]
    detail = editor.save_locations(conn, jeep, [{"op": "remove_point", "id": point["id"]}])
    assert [p["id"] for p in detail["locations"]["points"]] != [point["id"]]
    assert len(detail["locations"]["points"]) == 1


def test_the_imported_spot_is_kept_for_reset(conn) -> None:
    villa = _listing(conn, "Villa Sample stay")
    villa_res = _resource(conn, villa, "Villa Sample")
    editor.save_locations(conn, villa, [{"op": "resource", "resource_id": villa_res, "address": "North Shore Road 12",
                                         "latitude": 18.1, "longitude": -64.1}])
    loc = next(r for r in editor.listing_detail(conn, villa)["locations"]["resources"] if r["id"] == villa_res)["location"]
    assert (loc["latitude"], loc["longitude"]) == (18.1, -64.1)
    assert (loc["imported_latitude"], loc["imported_longitude"]) == (18.352, -64.761)


@pytest.mark.parametrize("change, message", [
    ({"op": "point", "id": None, "role": "headquarters", "address": "x", "latitude": 1, "longitude": 1},
     "a guest point is a meeting point, a pickup or a dropoff"),
    ({"op": "head_office", "address": "x", "latitude": 95, "longitude": 1}, "latitude is outside the range of the world"),
    ({"op": "head_office", "address": "x", "latitude": "18.3", "longitude": 1}, "latitude must be a number"),
    ({"op": "head_office", "address": "x", "latitude": 18.3, "longitude": None},
     "latitude and longitude must be filled in together, or both left empty"),
    ({"op": "delete_everything"}, "that location change is not known"),
])
def test_bad_changes_are_refused_and_nothing_is_saved(conn, change, message) -> None:
    villa = _listing(conn, "Villa Sample stay")
    before = editor.listing_detail(conn, villa)["locations"]
    with pytest.raises(editor.EditError, match=message):
        editor.save_locations(conn, villa, [change])
    assert editor.listing_detail(conn, villa)["locations"] == before


def test_a_villa_not_used_by_the_listing_is_refused(conn) -> None:
    villa = _listing(conn, "Villa Sample stay")
    with pytest.raises(editor.NotFound):
        editor.save_locations(conn, villa, [{"op": "resource", "resource_id": 999999, "address": "x",
                                             "latitude": 1, "longitude": 1}])


def test_an_empty_save_is_refused(conn) -> None:
    with pytest.raises(editor.EditError):
        editor.save_locations(conn, _listing(conn, "Villa Sample stay"), [])
