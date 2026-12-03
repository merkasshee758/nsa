"""One cancellation policy per listing, 24-hour times, and people with roles."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app import db, editor, exporter, importer

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "policies-times-people.json"


@pytest.fixture
def conn(tmp_path: Path):
    connection = db.connect(tmp_path / "policies.sqlite")
    importer.import_file(connection, FIXTURE)
    yield connection
    connection.close()


def _listing(conn, name: str) -> int:
    return conn.execute("SELECT id FROM listings WHERE name = ?", (name,)).fetchone()[0]


def _workspace(conn) -> int:
    return conn.execute("SELECT id FROM workspaces WHERE name = 'Policy and times sample'").fetchone()[0]


def _missing(detail: dict) -> list[str]:
    return detail["missing"]


def _link_id(conn, listing_id: int, rule_name: str) -> int:
    return conn.execute(
        "SELECT r.id FROM relationships r JOIN rules ru ON ru.workspace_id = r.workspace_id "
        "AND ru.external_id = r.target_external_id JOIN listings l ON l.workspace_id = r.workspace_id "
        "AND l.external_id = r.source_external_id WHERE l.id = ? AND ru.name = ? AND r.target_type = 'rule'",
        (listing_id, rule_name)).fetchone()[0]


# ---------- cancellation policies ----------

def test_two_cancellation_policies_is_a_missing_item_and_one_is_fine(conn) -> None:
    two = editor.listing_detail(conn, _listing(conn, "Villa Two Policies"))
    assert "2 cancellation policies: choose one" in _missing(two)
    one = editor.listing_detail(conn, _listing(conn, "Villa One Policy"))
    assert not any("cancellation" in m for m in _missing(one))


def test_unlinking_one_of_two_cancellation_policies_clears_the_item(conn) -> None:
    listing = _listing(conn, "Villa Two Policies")
    detail = editor.unlink_rule(conn, listing, _link_id(conn, listing, "Strict cancellation"))
    assert not any("cancellation" in m for m in _missing(detail))


def test_export_refuses_a_listing_with_two_cancellation_policies_and_does_not_number_them(conn, tmp_path: Path) -> None:
    ws = _workspace(conn)
    folder = tmp_path / "exports"
    with pytest.raises(exporter.ExportRefused) as refused:
        exporter.save_export(conn, "workspaces", [ws], directory=folder)
    reasons = [p.reason for p in refused.value.problems]
    assert any("2 cancellation policies: choose one" in r for r in reasons)
    assert not folder.exists() or list(folder.iterdir()) == []  # nothing saved


def test_repeated_names_that_are_not_cancellations_are_still_numbered(conn) -> None:
    rules = [{"name": "House rules", "subtype": "house_rules"}, {"name": "House rules", "subtype": "house_rules"},
             {"name": "House rules", "subtype": "house_rules"}]
    renamed = exporter._make_rule_names_unique(rules)
    assert [r["name"] for r in rules] == ["House rules", "House rules (2)", "House rules (3)"]
    assert len(renamed) == 2 and all(item["kind"] == "name" for item in renamed)


def test_repeated_cancellation_names_are_never_numbered(conn) -> None:
    rules = [{"name": "Flexible", "subtype": "cancellation"}, {"name": "Flexible", "subtype": "cancellation"}]
    assert exporter._make_rule_names_unique(rules) == []
    assert [r["name"] for r in rules] == ["Flexible", "Flexible"]


# ---------- check-in and check-out times ----------

def test_import_converts_12_hour_times_and_logs_the_change(conn) -> None:
    rule = conn.execute("SELECT check_in_time, check_out_time FROM rules WHERE name = 'Stay times'").fetchone()
    assert (rule["check_in_time"], rule["check_out_time"]) == ("16:00", "11:00")
    changes = conn.execute("SELECT message, is_error FROM activity_log WHERE action = 'time converted'").fetchall()
    assert any("'04:00 PM' changed to 24-hour '16:00'" in c["message"] for c in changes)
    assert all(c["is_error"] == 0 for c in changes)


def test_unreadable_time_is_left_as_it_is_and_flagged(conn) -> None:
    rule = conn.execute("SELECT check_in_time FROM rules WHERE name = 'Odd times'").fetchone()
    assert rule["check_in_time"] == "around noon"
    flagged = conn.execute(
        "SELECT message, is_error FROM activity_log WHERE message LIKE '%around noon%'").fetchall()
    assert flagged and flagged[0]["is_error"] == 1


def _keep_one_cancellation(conn) -> None:
    """Villa Two has two cancellation policies, which the export refuses. Unlink the extra one for these tests."""
    listing = _listing(conn, "Villa Two Policies")
    editor.unlink_rule(conn, listing, _link_id(conn, listing, "Strict cancellation"))


def test_export_sends_24_hour_times_and_logs_the_change(conn, tmp_path: Path) -> None:
    _keep_one_cancellation(conn)
    # The import already converts. A 12-hour value stored without going through the import is converted on export.
    conn.execute("UPDATE rules SET check_in_time = '04:00 PM' WHERE name = 'Stay times'")
    conn.commit()
    ws = _workspace(conn)
    result = exporter.save_export(conn, "workspaces", [ws], directory=tmp_path / "exports")
    exported = json.loads(Path(result["file"]).read_text(encoding="utf-8"))
    rules = {r["name"]: r for w in exported["workspaces"] for r in w["rules"]}
    assert rules["Stay times"]["check_in_time"] == "16:00"
    assert rules["Stay times"]["check_out_time"] == "11:00"
    assert rules["Odd times"]["check_in_time"] == "around noon"  # unreadable: left as it is
    assert any(item["kind"] == "time" and item["was"].endswith("04:00 PM") and item["now"].endswith("16:00")
               for item in result["adjusted"])
    logs = conn.execute("SELECT message, is_error FROM activity_log WHERE message LIKE 'export:%time%'").fetchall()
    assert any("cannot be read" in row["message"] and row["is_error"] == 1 for row in logs)


# ---------- people ----------

def test_a_workspace_without_an_owner_is_missing_the_required_owner(conn) -> None:
    ws = _workspace(conn)
    owner = conn.execute("SELECT id FROM identities WHERE relation = 'owner'").fetchone()[0]
    editor.remove_person(conn, ws, owner)
    detail = editor.listing_detail(conn, _listing(conn, "Villa One Policy"))
    assert "No owner: add one under Identities" in _missing(detail)


def test_people_can_be_added_edited_changed_and_removed(conn) -> None:
    ws = _workspace(conn)
    people = editor.add_person(conn, ws, {"name": "Ben Sample", "email": "ben@example.com", "phone": "",
                                          "role": "viewer"})
    ben = next(p for p in people if p["name"] == "Ben Sample")
    assert ben["role"] == "viewer" and ben["role_name"] == "Viewer"
    people = editor.edit_person(conn, ws, ben["id"], {"role": "administrator", "phone": "+1 340 555 0199"})
    ben = next(p for p in people if p["id"] == ben["id"])
    assert ben["role"] == "administrator" and ben["phone"] == "+1 340 555 0199"
    grants = conn.execute("SELECT grants_json FROM identities WHERE id = ?", (ben["id"],)).fetchone()[0]
    assert json.loads(grants) == [{"relation": "administrator"}]
    assert all(p["id"] != ben["id"] for p in editor.remove_person(conn, ws, ben["id"]))


def test_people_validation_refuses_bad_roles_and_emails(conn) -> None:
    ws = _workspace(conn)
    with pytest.raises(editor.EditError, match="role is one of"):
        editor.add_person(conn, ws, {"name": "X", "email": "", "phone": "", "role": "boss"})
    with pytest.raises(editor.EditError, match="email does not look"):
        editor.add_person(conn, ws, {"name": "X", "email": "not-an-email", "phone": "", "role": "member"})
    with pytest.raises(editor.EditError, match="needs a name"):
        editor.add_person(conn, ws, {"name": "  ", "email": "", "phone": "", "role": "member"})


def test_people_appear_on_the_listing_page_and_the_export_uses_grants(conn, tmp_path: Path) -> None:
    _keep_one_cancellation(conn)
    detail = editor.listing_detail(conn, _listing(conn, "Villa One Policy"))
    assert {p["name"] for p in detail["people"]} == {"Owner Sample", "Ana Sample"}
    ws = _workspace(conn)
    result = exporter.save_export(conn, "workspaces", [ws], directory=tmp_path / "exports")
    exported = json.loads(Path(result["file"]).read_text(encoding="utf-8"))
    identities = exported["workspaces"][0]["identities"]
    owner = next(i for i in identities if i["display_name"] == "Owner Sample")
    assert owner["email"] == "owner@example.com" and owner["grants"] == [{"relation": "owner"}]
    ana = next(i for i in identities if i["display_name"] == "Ana Sample")
    assert "phone" not in ana and ana["grants"] == [{"relation": "manager"}]  # phone is not in the team's shape
    assert any(item["what"] == "phone numbers on people" and item["count"] == 1 for item in result["left_out"])


# ---------- dashboard data ----------

def test_fixes_show_what_is_wrong_not_just_missing(conn) -> None:
    two = editor.listing_detail(conn, _listing(conn, "Villa Two Policies"))
    assert {"section": "policies", "text": "2 cancellation policies: choose one"} in two["fixes"]
    one = editor.listing_detail(conn, _listing(conn, "Villa One Policy"))
    assert any(f["section"] == "policies" and "around noon" in f["text"] for f in one["fixes"])
    assert not any(f["section"] == "pricing" for f in one["fixes"])


def test_workspace_listings_carry_their_allowed_cover_photo(conn) -> None:
    editor.add_approved_source(conn, "pine-photos.com")
    listing = _listing(conn, "Villa One Policy")
    detail = editor.add_photos(conn, listing, ["https://pine-photos.com/front.jpg"])
    editor.set_cover(conn, listing, detail["photos"][0]["id"])
    ws = _workspace(conn)
    row = next(r for r in editor.workspace_listings(conn, ws)["items"] if r["name"] == "Villa One Policy")
    assert row["cover_url"] == "https://pine-photos.com/front.jpg"
    other = next(r for r in editor.workspace_listings(conn, ws)["items"] if r["name"] == "Villa Two Policies")
    assert other["cover_url"] is None


# ---------- people can be undone ----------

def test_people_add_edit_remove_and_role_changes_can_each_be_undone(conn) -> None:
    ws = _workspace(conn)
    editor.add_person(conn, ws, {"name": "Cara Sample", "email": "cara@example.com", "phone": "", "role": "member"})
    cara = next(p for p in editor.people(conn, ws) if p["name"] == "Cara Sample")
    editor.edit_person(conn, ws, cara["id"], {"name": "Cara Renamed"})
    editor.edit_person(conn, ws, cara["id"], {"role": "administrator"})
    editor.remove_person(conn, ws, cara["id"])
    assert all(p["name"] != "Cara Renamed" for p in editor.people(conn, ws))

    history = editor.people_history(conn, ws)
    assert [h["summary"].split(":")[0] for h in history[:3]] == ["person removed", "person edited", "person edited"]
    # Undo the removal: Cara comes back under the same id, with her latest name and role.
    back = editor.undo_people(conn, ws)
    restored = next(p for p in back if p["id"] == cara["id"])
    assert restored["name"] == "Cara Renamed" and restored["role"] == "administrator"
    # Undo the role change, then the rename: the same person, each step put back.
    assert next(p for p in editor.undo_people(conn, ws) if p["id"] == cara["id"])["role"] == "member"
    assert next(p for p in editor.undo_people(conn, ws) if p["id"] == cara["id"])["name"] == "Cara Sample"
    # Undo the add: Cara is gone.
    assert all(p["id"] != cara["id"] for p in editor.undo_people(conn, ws))
    # Nothing else in the people history is left to undo (the import itself is not in it).
    with pytest.raises(editor.EditError, match="no change to people"):
        editor.undo_people(conn, ws)


def test_people_undo_shows_in_the_workspace_history(conn) -> None:
    ws = _workspace(conn)
    editor.add_person(conn, ws, {"name": "Dee Sample", "email": "", "phone": "", "role": "viewer"})
    entry = editor.people_history(conn, ws)[0]
    assert "Dee Sample" in entry["summary"] and entry["undone"] is False
    editor.undo_people(conn, ws)
    assert editor.people_history(conn, ws)[0]["undone"] is True
    assert editor.workspace_detail(conn, ws)["people_history"][0]["undone"] is True


# ---------- large workspaces: the server pages, filters and searches ----------

LARGE = Path(__file__).resolve().parents[1] / "fixtures" / "large-workspace.json"


def test_a_500_listing_workspace_is_paged_and_searched_on_the_server(tmp_path: Path) -> None:
    connection = db.connect(tmp_path / "large.sqlite")
    try:
        importer.import_file(connection, LARGE)
        ws = connection.execute("SELECT id FROM workspaces WHERE name = 'Large sample'").fetchone()[0]
        first = editor.workspace_listings(connection, ws)
        assert first["total"] == 500 and len(first["items"]) == 24 and first["items"][0]["name"] == "Lot 001"
        second = editor.workspace_listings(connection, ws, offset=24)
        assert second["items"][0]["name"] == "Lot 025"
        found = editor.workspace_listings(connection, ws, search="Lot 417")
        assert [i["name"] for i in found["items"]] == ["Lot 417"]
        assert editor.workspace_listings(connection, ws, status="ready")["total"] == 0
        assert editor.workspace_listings(connection, ws, status="not_ready")["total"] == 500
        middle = next(i["id"] for i in first["items"] if i["name"] == "Lot 010")
        strip = editor.workspace_listings(connection, ws, around=middle)
        assert [i["name"] for i in strip["items"]] == ["Lot 007", "Lot 008", "Lot 009", "Lot 010", "Lot 011", "Lot 012", "Lot 013"]
        assert editor.workspace_detail(connection, ws)["total"] == 500
    finally:
        connection.close()
