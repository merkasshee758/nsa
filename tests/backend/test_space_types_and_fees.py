"""Space types on screen versus the importer's fixed list, and an extra-guest fee through the checker.

The importer accepts only the subkinds in tests/fixtures/importer-space-subkinds.json (copied from
services/import/service/seed_schema_v2.go). Screen-only types such as living room are saved as a team subkind
and keep their screen type in the space's attributes."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Iterator

import pytest

from app import contract, db, editor, exporter, importer

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
VILLAS = FIXTURES / "villas-sample.json"
IMPORTER_LIST = json.loads((FIXTURES / "importer-space-subkinds.json").read_text(encoding="utf-8"))["space_subkinds"]


@pytest.fixture
def conn(tmp_path: Path):
    connection = db.connect(tmp_path / "space-types.sqlite")
    importer.import_file(connection, VILLAS)
    yield connection
    connection.close()


def _listing(conn, name: str) -> int:
    return conn.execute("SELECT id FROM listings WHERE name = ?", (name,)).fetchone()[0]


def _building(conn, name: str) -> int:
    return conn.execute("SELECT id FROM resources WHERE name = ? AND parent_id IS NULL ORDER BY id", (name,)).fetchone()[0]


def _walk(node: Any) -> Iterator[dict[str, Any]]:
    if isinstance(node, dict):
        yield node
        for value in node.values():
            yield from _walk(value)
    elif isinstance(node, list):
        for item in node:
            yield from _walk(item)


def _export(conn, ws: int, tmp_path: Path) -> tuple[dict[str, Any], list]:
    result = exporter.save_export(conn, "workspaces", [ws], directory=tmp_path)
    return json.loads(Path(result["file"]).read_text(encoding="utf-8")), contract.check_file(result["file"])


def _refusals(problems) -> list:
    return [p for p in problems if p.severity == contract.IMPORTER_REFUSES]


def test_our_space_list_is_exactly_the_importers_list() -> None:
    assert list(contract.load_accepted()["resource_kinds"]["space"]) == IMPORTER_LIST


def test_a_living_room_and_a_deck_export_with_importer_subkinds_and_pass_the_checker(conn, tmp_path: Path) -> None:
    listing = _listing(conn, "Bay House")
    bay = _building(conn, "Bay House")
    editor.add_room(conn, listing, bay, "Living room", "living_room")
    editor.add_room(conn, listing, bay, "Deck", "deck")
    detail = editor.listing_detail(conn, listing)
    bay_node = next(r for r in detail["resources"] if r["name"] == "Bay House")
    screen_types = {r["name"]: r["screen_type"] for r in bay_node["rooms"]}
    assert screen_types["Living room"] == "living_room" and screen_types["Deck"] == "deck"

    ws = conn.execute("SELECT workspace_id FROM listings WHERE id = ?", (listing,)).fetchone()[0]
    data, problems = _export(conn, ws, tmp_path)
    spaces = {d["name"]: d for d in _walk(data) if d.get("name") in ("Living room", "Deck")}
    assert set(spaces) == {"Living room", "Deck"}
    assert spaces["Living room"]["subkind"] == "room"
    assert spaces["Deck"]["subkind"] == "facility"
    assert spaces["Living room"]["subkind"] in IMPORTER_LIST and spaces["Deck"]["subkind"] in IMPORTER_LIST
    assert spaces["Living room"]["attributes"]["space_type"] == "living_room"
    assert _refusals(problems) == []


def test_a_space_type_outside_the_importer_list_is_refused_on_save(conn) -> None:
    with pytest.raises(editor.EditError, match="not a space type"):
        editor.add_room(conn, _listing(conn, "Bay House"), _building(conn, "Bay House"), "Gym", "gym")


def test_an_extra_guest_fee_exports_and_passes_the_checker(conn, tmp_path: Path) -> None:
    listing = _listing(conn, "Bay House")
    editor.add_price_rule(conn, listing, "75", "per_person", name="Extra guest", kind="fee",
                          description="Charged for each guest over four")
    ws = conn.execute("SELECT workspace_id FROM listings WHERE id = ?", (listing,)).fetchone()[0]
    data, problems = _export(conn, ws, tmp_path)
    fees = [d for d in _walk(data) if d.get("name") == "Extra guest"]
    assert fees, "the fee was not exported"
    assert _refusals(problems) == []
