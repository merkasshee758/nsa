from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import db, editor, importer
from app.main import app

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "usvi-shape-sample.json"


@pytest.fixture
def conn(tmp_path: Path):
    connection = db.connect(tmp_path / "editor.sqlite")
    importer.import_file(connection, FIXTURE)
    yield connection
    connection.close()


def _lid(conn, name: str) -> int:
    return conn.execute("SELECT id FROM listings WHERE name = ?", (name,)).fetchone()[0]


def _cottage(conn) -> int:
    return _lid(conn, "Cottage")


def test_price_in_dollars_is_saved_as_cents_and_clears_the_missing_item(conn) -> None:
    lid = _cottage(conn)
    before = editor.listing_detail(conn, lid)
    assert "No price yet" in before["required_missing"]
    after = editor.add_price_rule(conn, lid, "400", "per_night")
    assert "No price yet" not in after["required_missing"]
    rule = next(r for r in after["rules"] if r["frequency"] == "per_night")
    assert rule["amount"] == "400.00"
    stored = conn.execute("SELECT value_text, value_cents, currency FROM rules WHERE id = ?",
                          (rule["id"],)).fetchone()
    assert stored["value_text"] == "40000" and stored["value_cents"] == 40000 and stored["currency"] == "USD"


def test_price_with_cents_and_bad_input(conn) -> None:
    lid = _cottage(conn)
    detail = editor.add_price_rule(conn, lid, "399.50", "flat")
    assert detail["rules"][0]["amount"] == "399.50"
    with pytest.raises(editor.EditError, match="two decimal places"):
        editor.add_price_rule(conn, lid, "12.345", "flat")
    with pytest.raises(editor.EditError, match="number of dollars"):
        editor.add_price_rule(conn, lid, "lots", "flat")
    with pytest.raises(editor.EditError, match="way to charge a price"):
        editor.add_price_rule(conn, lid, "10", "monthly")


def test_undo_takes_back_the_last_change_only(conn) -> None:
    lid = _cottage(conn)
    editor.add_price_rule(conn, lid, "400", "per_night")
    editor.set_listing_fields(conn, lid, {"description": "A quiet cottage."})
    back_one = editor.undo_last(conn, lid)
    assert back_one["description"] != "A quiet cottage."
    assert len(back_one["rules"]) == 1
    back_two = editor.undo_last(conn, lid)
    assert back_two["rules"] == []
    assert "No price yet" in back_two["required_missing"]
    with pytest.raises(editor.EditError, match="nothing to undo"):
        editor.undo_last(conn, lid)


def test_history_lists_changes_and_each_change_logs_one_line(conn) -> None:
    lid = _cottage(conn)
    editor.set_listing_fields(conn, lid, {"name": "Cottage two"})
    detail = editor.listing_detail(conn, lid)
    assert detail["history"][0]["summary"] == "listing 'Cottage': name set"
    lines = conn.execute("SELECT COUNT(*) FROM activity_log WHERE action = 'edit' AND listing_id = ?", (lid,)).fetchone()[0]
    assert lines == 1


def test_listing_name_cannot_be_emptied(conn) -> None:
    with pytest.raises(editor.EditError, match="cannot be empty"):
        editor.set_listing_fields(conn, _cottage(conn), {"name": "   "})


def test_type_must_be_one_of_the_teams_types_and_is_marked_by_hand(conn) -> None:
    lid = _cottage(conn)
    with pytest.raises(editor.EditError, match="not one of the team's types"):
        editor.set_listing_fields(conn, lid, {"listing_type": "boats"})
    detail = editor.set_listing_fields(conn, lid, {"listing_type": "tour"})
    assert detail["listing_type"] == "tour" and detail["type_guessed"] is False


def test_bookable_flag_set_by_hand_is_not_marked_guessed(conn) -> None:
    lid = _cottage(conn)
    detail = editor.set_listing_fields(conn, lid, {"is_bookable": False})
    assert detail["is_bookable"] is False and detail["is_bookable_guessed"] is False


def test_location_needs_latitude_and_longitude_together(conn) -> None:
    lid = _cottage(conn)
    with pytest.raises(editor.EditError, match="filled in together"):
        editor.add_point(conn, lid, "meeting_point", {"address": "Beach road", "latitude": 18.3, "longitude": None})
    detail = editor.add_point(conn, lid, "meeting_point", {"address": "Beach road", "latitude": 18.3, "longitude": -64.8})
    assert detail["locations"]["points"][0]["latitude"] == 18.3
    assert detail["locations"]["points"][0]["address"] == "Beach road"
    # Nothing is created as a meeting point until it is asked for: the points list is only what was added.
    assert [p["role"] for p in detail["locations"]["points"]] == ["meeting_point"]
    cleared = editor.undo_last(conn, lid)
    assert cleared["locations"]["points"] == []


def test_owner_contact_is_saved_and_checked(conn) -> None:
    lid = _cottage(conn)
    with pytest.raises(editor.EditError, match="email"):
        editor.set_owner(conn, lid, {"email": "not-an-email"})
    detail = editor.set_owner(conn, lid, {"email": "owner@example.com", "phone": "340-555-0100"})
    assert detail["owner"]["email"] == "owner@example.com" and detail["owner"]["phone"] == "340-555-0100"


def test_cancellation_policy_is_added_and_fixes_the_missing_item(conn) -> None:
    lid = _cottage(conn)
    assert "No cancellation policy" in editor.listing_detail(conn, lid)["required_missing"]
    detail = editor.add_cancellation_policy(conn, lid, "Full refund up to 7 days before arrival")
    assert "No cancellation policy" not in detail["required_missing"]
    assert any(r["subtype"] == "cancellation" for r in detail["rules"])


def test_link_and_unlink_an_existing_rule(conn) -> None:
    lid = _cottage(conn)
    ws = conn.execute("SELECT workspace_id FROM listings WHERE id = ?", (lid,)).fetchone()[0]
    rule = conn.execute("SELECT id FROM rules WHERE name = 'Cottage rate' AND workspace_id = ?", (ws,)).fetchone()[0]
    for link in editor.listing_detail(conn, lid)["rules"]:  # start unlinked, so the test controls the links
        editor.unlink_rule(conn, lid, link["link_id"])
    linked = editor.link_rule(conn, lid, rule)
    assert [r["name"] for r in linked["rules"]] == ["Cottage rate"]
    with pytest.raises(editor.EditError, match="already on this listing"):
        editor.link_rule(conn, lid, rule)
    unlinked = editor.unlink_rule(conn, lid, linked["rules"][0]["link_id"])
    assert unlinked["rules"] == []


def test_rooms_add_rename_remove_and_undo(conn) -> None:
    lid = _cottage(conn)
    house = conn.execute("SELECT id FROM resources WHERE name = 'Cottage'").fetchone()[0]
    detail = editor.add_room(conn, lid, house, "Bedroom 1", "bedroom")
    building = next(r for r in detail["resources"] if r["id"] == house)
    room = next(r for r in building["rooms"] if r["name"] == "Bedroom 1")
    renamed = editor.rename_room(conn, lid, room["id"], "Main bedroom")
    assert any(r["name"] == "Main bedroom" for r in next(b for b in renamed["resources"] if b["id"] == house)["rooms"])
    removed = editor.remove_room(conn, lid, room["id"])
    assert not any(r["name"] == "Main bedroom" for r in next(b for b in removed["resources"] if b["id"] == house)["rooms"])
    restored = editor.undo_last(conn, lid)
    assert any(r["name"] == "Main bedroom" for r in next(b for b in restored["resources"] if b["id"] == house)["rooms"])


def test_room_type_must_be_on_the_list(conn) -> None:
    lid = _cottage(conn)
    house = conn.execute("SELECT id FROM resources WHERE name = 'Cottage'").fetchone()[0]
    with pytest.raises(editor.EditError, match="not a space type"):
        editor.add_room(conn, lid, house, "Hot tub room", "jacuzzi_room")


def test_room_with_rooms_inside_cannot_be_removed(conn) -> None:
    lid = _cottage(conn)
    house = conn.execute("SELECT id FROM resources WHERE name = 'Cottage'").fetchone()[0]
    editor.add_room(conn, lid, house, "Bath", "bathroom")
    inner = conn.execute("SELECT id FROM resources WHERE name = 'Bath'").fetchone()[0]
    editor.add_room(conn, lid, inner, "Tiny closet", "room")
    with pytest.raises(editor.EditError, match="remove those first"):
        editor.remove_room(conn, lid, inner)


def test_amenities_add_edit_remove_and_undo(conn) -> None:
    lid = _cottage(conn)
    house = conn.execute("SELECT id FROM resources WHERE name = 'Cottage'").fetchone()[0]
    with pytest.raises(editor.EditError, match="not in the team's amenity list"):
        editor.add_amenity(conn, lid, house, "jacuzzi", None, None)
    added = editor.add_amenity(conn, lid, house, "wi_fi", None, {"speed_mbps": 100})
    amenity = next(a for a in next(r for r in added["resources"] if r["id"] == house)["amenities"] if a["key"] == "wi_fi")
    assert amenity["details"] == {"speed_mbps": 100}
    removed = editor.remove_amenity(conn, lid, amenity["id"])
    assert not any(a["key"] == "wi_fi" for a in next(r for r in removed["resources"] if r["id"] == house)["amenities"])
    back = editor.undo_last(conn, lid)
    assert any(a["key"] == "wi_fi" for a in next(r for r in back["resources"] if r["id"] == house)["amenities"])


def test_quantity_only_for_counted_amenities(conn) -> None:
    lid = _cottage(conn)
    house = conn.execute("SELECT id FROM resources WHERE name = 'Cottage'").fetchone()[0]
    with pytest.raises(editor.EditError, match="only for counted"):
        editor.add_amenity(conn, lid, house, "wi_fi", "2", None)
    detail = editor.add_amenity(conn, lid, house, "backup_generator", "2", None)
    amenity = next(a for a in next(r for r in detail["resources"] if r["id"] == house)["amenities"]
                   if a["key"] == "backup_generator")
    assert amenity["quantity"] == 2
    with pytest.raises(editor.EditError, match="whole number"):
        editor.edit_amenity(conn, lid, amenity["id"], {"quantity": "two"})


def test_amenity_details_are_checked_against_the_team_list(conn) -> None:
    lid = _cottage(conn)
    house = conn.execute("SELECT id FROM resources WHERE name = 'Cottage'").fetchone()[0]
    with pytest.raises(editor.EditError, match="not a detail"):
        editor.add_amenity(conn, lid, house, "wi_fi", None, {"colour": "red"})
    with pytest.raises(editor.EditError, match="must be one of"):
        editor.add_amenity(conn, lid, house, "wi_fi", None, {"coverage": "outer_space"})
    with pytest.raises(editor.EditError, match="must be yes or no"):
        editor.add_amenity(conn, lid, house, "water", None, {"drinkable": "yes"})
    detail = editor.add_amenity(conn, lid, house, "wi_fi", None, {"speed_mbps": 50, "coverage": "rooms_only"})
    amenity = next(a for a in next(r for r in detail["resources"] if r["id"] == house)["amenities"] if a["key"] == "wi_fi")
    assert amenity["details"] == {"speed_mbps": 50, "coverage": "rooms_only"}


def test_policy_of_each_kind_is_added_and_its_value_can_be_edited(conn) -> None:
    lid = _cottage(conn)
    detail = editor.add_policy(conn, lid, "house_rules", "Pets", "no", "No pets, please")
    pets = next(r for r in detail["rules"] if r["name"] == "Pets")
    assert pets["subtype"] == "house_rules" and pets["description"] == "No pets, please"
    row = conn.execute("SELECT value_text FROM rules WHERE id = ?", (pets["id"],)).fetchone()
    assert row["value_text"] == "no"
    edited = editor.edit_rule(conn, lid, pets["id"], {"value": "yes, small dogs"})
    assert any(r["name"] == "Pets" for r in edited["rules"])
    assert any(r["subtype"] == "access" for r in editor.add_policy(conn, lid, "access", "", "", "")["rules"])
    with pytest.raises(editor.EditError, match="not a policy kind"):
        editor.add_policy(conn, lid, "weather", "x", "", "")


def test_workspace_list_search_filter_and_paging(conn) -> None:
    page = editor.workspaces(conn, "", False, 0, 1)
    assert page["total"] == 3 and len(page["items"]) == 1  # the fixture has three workspaces
    assert editor.workspaces(conn, "cottage", False, 0, 10)["total"] == 1
    assert editor.workspaces(conn, "nothing like this", False, 0, 10)["total"] == 0
    assert editor.workspaces(conn, "", True, 0, 10)["total"] == 3  # none of them has a ready listing
    ws = page["items"][0]["id"]
    detail = editor.workspace_detail(conn, ws)
    listed = editor.workspace_listings(conn, ws)
    assert detail["total"] == listed["total"] and listed["items"][0]["top_missing"]


def test_api_edits_a_listing_and_undoes_it(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("NSA_DB_PATH", str(tmp_path / "api-editor.sqlite"))
    conn = db.connect(tmp_path / "api-editor.sqlite")
    importer.import_file(conn, FIXTURE)
    lid = _cottage(conn)
    conn.close()
    client = TestClient(app)
    response = client.post(f"/api/listings/{lid}/price-rules", json={"amount": "250", "frequency": "per_night"})
    assert response.status_code == 200
    assert "No price yet" not in response.json()["required_missing"]
    assert client.post(f"/api/listings/{lid}/undo").status_code == 200
    bad = client.patch(f"/api/listings/{lid}", json={"name": ""})
    assert bad.status_code == 400 and "cannot be empty" in bad.json()["detail"]
    assert client.get("/api/listings/999999").status_code == 404
    assert client.get("/api/workspaces?not_ready=true").json()["total"] == 3


def test_checks_list_names_every_item_and_its_points_add_up_to_the_score(conn) -> None:
    lid = _cottage(conn)
    detail = editor.listing_detail(conn, lid)
    checks = detail["checks"]
    assert checks, "every item on the score list is listed"
    assert all(c["name"] and isinstance(c["points"], float) for c in checks)
    earned = sum(c["points"] for c in checks if c["passed"])
    assert abs(earned - detail["score"]) <= len(checks) * 0.1 + 0.5
    price = next(c for c in checks if c["key"] == "price_rule")
    assert price["name"] == "Price" and not price["passed"]


def test_adding_a_second_price_leaves_the_score_and_the_list_the_same(conn) -> None:
    lid = _cottage(conn)
    editor.add_price_rule(conn, lid, "250", "flat", "First")
    before = editor.listing_detail(conn, lid)
    after = editor.add_price_rule(conn, lid, "300", "flat", "Second")
    assert after["score"] == before["score"]
    assert "price_rule" in {c["key"] for c in after["checks"] if c["passed"]}


def test_cancellation_must_be_one_of_the_team_values(conn) -> None:
    lid = _cottage(conn)
    with pytest.raises(editor.EditError, match="Flexible, Moderate or Strict"):
        editor.add_policy(conn, lid, "cancellation", "", "lenient", "")
    detail = editor.add_policy(conn, lid, "cancellation", "Cancellation policy", "moderate", "Half back")
    assert any(r["subtype"] == "cancellation" and r["value"] == "moderate" for r in detail["rules"])


def test_damage_deposit_must_be_an_amount(conn) -> None:
    lid = _cottage(conn)
    with pytest.raises(editor.EditError, match="amount in dollars"):
        editor.add_policy(conn, lid, "damage", "", "lots", "")
    detail = editor.add_policy(conn, lid, "damage", "Damage deposit", "500", "Breakages")
    deposit = next(r for r in detail["rules"] if r["subtype"] == "damage")
    assert deposit["value"] == "500.00"
