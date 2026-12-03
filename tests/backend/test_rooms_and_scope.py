"""A listing shows only the resources it uses; removal is refused when another listing uses them; amenities fit
where they go; rooms can be made from a description; space attributes and 'not on the list' details can be edited."""

from __future__ import annotations

from pathlib import Path

import pytest

from app import db, editor, importer

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "villas-sample.json"


@pytest.fixture
def conn(tmp_path: Path):
    connection = db.connect(tmp_path / "villas.sqlite")
    importer.import_file(connection, FIXTURE)
    yield connection
    connection.close()


def _lid(conn, name: str) -> int:
    return conn.execute("SELECT id FROM listings WHERE name = ?", (name,)).fetchone()[0]


def _rid(conn, name: str) -> int:
    return conn.execute("SELECT id FROM resources WHERE name = ? ORDER BY id", (name,)).fetchone()[0]


def _top_names(detail: dict) -> list[str]:
    return [r["name"] for r in detail["resources"]]


def _find(nodes: list[dict], name: str) -> dict:
    for node in nodes:
        if node["name"] == name:
            return node
        found = _find(node["rooms"], name) if node["rooms"] else None
        if found:
            return found
    raise AssertionError(f"{name} is not on the page")


def test_bay_house_shows_only_its_own_building_and_rooms(conn) -> None:
    detail = editor.listing_detail(conn, _lid(conn, "Bay House"))
    assert _top_names(detail) == ["Bay House"]
    bay = detail["resources"][0]
    assert sorted(r["name"] for r in bay["rooms"]) == ["Bedroom 1", "Pool"]


def test_a_resource_used_by_another_listing_cannot_be_removed(conn) -> None:
    bay_listing = _lid(conn, "Bay House")
    hill = _rid(conn, "Hill House")
    # Make Bay House also use Hill House (a shared resource), as a second listing link.
    workspace = conn.execute("SELECT workspace_id FROM listings WHERE id = ?", (bay_listing,)).fetchone()[0]
    conn.execute("INSERT INTO relationships (workspace_id, source_type, source_external_id, target_type, target_external_id) "
                 "VALUES (?, 'listing', 'l_bay', 'resource', 'res_hill')", (workspace,))
    conn.commit()
    detail = editor.listing_detail(conn, bay_listing)
    assert "Hill House" in _top_names(detail)
    with pytest.raises(editor.EditError, match="also used by Hill House"):
        editor.remove_room(conn, bay_listing, hill)
    assert _rid(conn, "Hill House") == hill


def test_a_room_inside_your_own_building_can_be_removed_and_undone(conn) -> None:
    listing = _lid(conn, "Bay House")
    bedroom = _rid(conn, "Bedroom 1")
    detail = editor.remove_room(conn, listing, bedroom)
    assert "Bedroom 1" not in [r["name"] for r in _find(detail["resources"], "Bay House")["rooms"]]
    restored = editor.undo_last(conn, listing)
    assert "Bedroom 1" in [r["name"] for r in _find(restored["resources"], "Bay House")["rooms"]]


def test_an_amenity_that_does_not_fit_the_place_is_refused(conn) -> None:
    listing = _lid(conn, "Bay House")
    bedroom = _rid(conn, "Bedroom 1")
    # Wi-Fi goes on the property, vessels and vehicles, never on a bedroom.
    with pytest.raises(editor.EditError, match="cannot be added to a bedroom"):
        editor.add_amenity(conn, listing, bedroom, "wi_fi", None, None)
    catalog = next(r for r in editor.listing_detail(conn, listing)["resources"] if r["name"] == "Bay House")
    bed = _find(catalog["rooms"], "Bedroom 1")
    keys = {item["key"] for item in bed["catalog"]}
    assert "king_bed" in keys and "wi_fi" not in keys and "vehicle" not in " ".join(keys)


def test_hot_tub_details_are_checked_and_a_custom_detail_is_kept(conn) -> None:
    listing = _lid(conn, "Bay House")
    pool = _rid(conn, "Pool")
    detail = editor.add_amenity(conn, listing, pool, "hot_tub", None,
                                {"seats": 6, "heated": True, "jets": 10,
                                 "not_on_the_list": [{"name": "Mood lights", "value": "blue"}]})
    newest = [a for a in _find(detail["resources"], "Bay House")["rooms"][1]["amenities"] if a["key"] == "hot_tub"][-1]
    amenity = newest
    assert amenity["details"]["seats"] == 6 and amenity["details"]["heated"] is True
    assert amenity["details"]["not_on_the_list"] == [{"name": "Mood lights", "value": "blue"}]
    with pytest.raises(editor.EditError, match="must be a number"):
        editor.add_amenity(conn, listing, pool, "hot_tub", None, {"seats": "many"})


def test_rooms_are_created_from_the_description_after_a_preview(conn) -> None:
    listing = _lid(conn, "Ridge House listing")
    ridge = _rid(conn, "Ridge House")
    plan = editor.rooms_plan(conn, listing, ridge, "4 bedrooms, 7 bathrooms")
    assert plan["names"][:4] == ["Bedroom 1", "Bedroom 2", "Bedroom 3", "Bedroom 4"]
    assert plan["names"][4:] == [f"Bathroom {i}" for i in range(1, 8)]
    # The preview saves nothing.
    assert conn.execute("SELECT COUNT(*) FROM resources WHERE parent_id = ?", (ridge,)).fetchone()[0] == 0
    detail = editor.create_rooms(conn, listing, ridge, "4 bedrooms, 7 bathrooms")
    rooms = [r["name"] for r in _find(detail["resources"], "Ridge House")["rooms"]]
    assert rooms == plan["names"]
    kinds = {r["name"]: r["subkind"] for r in _find(detail["resources"], "Ridge House")["rooms"]}
    assert kinds["Bedroom 1"] == "bedroom" and kinds["Bathroom 7"] == "bathroom"
    # One undo takes all of them back.
    undone = editor.undo_last(conn, listing)
    assert _find(undone["resources"], "Ridge House")["rooms"] == []


def test_rooms_from_description_are_refused_when_there_is_nothing_to_read_or_the_building_has_rooms(conn) -> None:
    listing = _lid(conn, "Ridge House listing")
    ridge = _rid(conn, "Ridge House")
    with pytest.raises(editor.EditError, match="no bedroom or bathroom counts"):
        editor.rooms_plan(conn, listing, ridge, "a lovely view")
    with pytest.raises(editor.EditError, match="already has rooms"):
        editor.rooms_plan(conn, _lid(conn, "Bay House"), _rid(conn, "Bay House"), "2 bedrooms")


def test_pool_attributes_can_be_edited_and_unknown_names_are_kept(conn) -> None:
    listing = _lid(conn, "Bay House")
    pool = _rid(conn, "Pool")
    detail = editor.set_space_attributes(conn, listing, pool, {"length_ft": "30", "width_ft": 15,
                                                               "heated": "yes", "fenced": False, "colour": "teal"})
    attributes = _find(detail["resources"], "Bay House")["rooms"][1]
    assert attributes["attributes"] == {"length_ft": 30.0, "width_ft": 15, "heated": True, "fenced": False,
                                        "colour": "teal"}
    # An empty value removes the attribute.
    detail = editor.set_space_attributes(conn, listing, pool, {"length_ft": ""})
    assert "length_ft" not in _find(detail["resources"], "Bay House")["rooms"][1]["attributes"]
    with pytest.raises(editor.EditError, match="must be yes or no"):
        editor.set_space_attributes(conn, listing, pool, {"saltwater": "sometimes"})


def test_only_spaces_linked_to_the_listing_have_attributes_edited(conn) -> None:
    with pytest.raises(editor.EditError, match="not used by this listing"):
        editor.set_space_attributes(conn, _lid(conn, "Bay House"), _rid(conn, "Hill House"), {"x": 1})
    with pytest.raises(editor.EditError, match="not a space"):
        editor.set_space_attributes(conn, _lid(conn, "Bay House"), _rid(conn, "Bay House"), {"x": 1})


def test_a_pool_with_all_its_attributes_and_a_custom_detail_exports_and_passes_the_checker(conn, tmp_path: Path) -> None:
    import json

    from app import contract, exporter

    listing = _lid(conn, "Bay House")
    pool = _rid(conn, "Pool")
    editor.set_space_attributes(conn, listing, pool, {"length_ft": 30, "width_ft": 15, "depth_ft": 6,
                                                      "heated": "yes", "saltwater": "no", "fenced": "yes"})
    hot_tub = conn.execute("SELECT id FROM amenities WHERE resource_id = ? AND key = 'hot_tub'", (pool,)).fetchone()[0]
    editor.edit_amenity(conn, listing, hot_tub,
                        {"details": {"seats": 6, "heated": True,
                                     "not_on_the_list": [{"name": "Mood lights", "value": "blue"}]}})
    workspace = conn.execute("SELECT workspace_id FROM listings WHERE id = ?", (listing,)).fetchone()[0]
    result = exporter.save_export(conn, "workspaces", [workspace], directory=tmp_path)
    exported = json.loads(Path(result["file"]).read_text(encoding="utf-8"))
    bay = next(r for r in exported["workspaces"][0]["resources"] if r["name"] == "Bay House")
    sent_pool = next(s for s in bay["spaces"] if s["name"] == "Pool")
    assert sent_pool["attributes"] == {"length_ft": 30, "width_ft": 15, "depth_ft": 6,
                                       "heated": True, "saltwater": False, "fenced": True}
    hot_tub = next(a for a in sent_pool["amenities"] if a["key"] == "hot_tub")
    assert hot_tub["details"]["not_on_the_list"] == [{"name": "Mood lights", "value": "blue"}]
    # The checker: nothing the importer would refuse. Names in attributes and details are our-standard notes.
    refusals = [p for p in contract.check_file(Path(result["file"])) if p.severity == contract.IMPORTER_REFUSES]
    assert refusals == []
    notes = " ".join(p.reason for p in contract.check_file(Path(result["file"])))
    assert "not_on_the_list" in notes  # the custom detail is a note, not a refusal
