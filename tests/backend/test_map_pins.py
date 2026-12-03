"""A dragged map pin saves its coordinates, keeps the typed address, and is recorded as set by hand."""

from __future__ import annotations

from pathlib import Path

import pytest

from app import db, editor, importer

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "locations-sample.json"


@pytest.fixture
def conn(tmp_path: Path):
    path = tmp_path / "pins.sqlite"
    setup = db.connect(path)
    importer.import_file(setup, FIXTURE)
    setup.close()
    connection = db.connect(path)
    yield connection
    connection.close()


def test_a_dragged_head_office_pin_saves_coordinates_and_keeps_the_address(conn) -> None:
    villa = conn.execute("SELECT id FROM listings WHERE name = 'Villa Sample stay'").fetchone()[0]
    before = editor.listing_detail(conn, villa)["locations"]["head_office"]
    address = "1 Harbour Road, Cruz Bay (HQ)"
    editor.set_head_office(conn, villa, {"address": address, "latitude": before["latitude"] or 18.334,
                                         "longitude": before["longitude"] or -64.795})
    detail = editor.set_head_office(conn, villa, {"address": address, "latitude": 18.3395, "longitude": -64.7921})
    head = detail["locations"]["head_office"]
    assert (head["latitude"], head["longitude"], head["address"]) == (18.3395, -64.7921, address)
    source = conn.execute(
        "SELECT source_kind, edited_by_hand FROM field_sources f JOIN locations l ON f.row_id = l.id "
        "WHERE f.table_name = 'locations' AND f.field = 'latitude' AND l.owner_type = 'workspace'").fetchone()
    assert source["source_kind"] == "me" and source["edited_by_hand"] == 1
