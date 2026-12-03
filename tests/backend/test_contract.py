import json
from pathlib import Path

import pytest

from app.contract import IMPORTER_REFUSES, OUR_STANDARD, check_export, check_file, load_accepted, main

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "contract-problems.json"
REFERENCE = Path(__file__).resolve().parents[2] / "reference"

ACCEPTED = load_accepted()

# Each deliberate problem in contract-problems.json: the reason it must produce and its severity.
EXPECTED = {
    "Missing price": ("is a price rule with no price", IMPORTER_REFUSES),
    "Price in dollars": ("is not a whole number of cents", IMPORTER_REFUSES),
    "Price as a number": ("must be text such as", IMPORTER_REFUSES),
    "Missing currency": ("needs a 3-letter currency code", IMPORTER_REFUSES),
    "Missing cancellation": ("has no cancellation policy", IMPORTER_REFUSES),
    "Missing access policy": ("has no visible-to-guests policy", OUR_STANDARD),
    "Photo to missing room": ("'res_missing_room', which does not exist", IMPORTER_REFUSES),
    "Seat as resource": ("Seats are not resources", IMPORTER_REFUSES),
    "Http photo": ("must be an https address", IMPORTER_REFUSES),
    "Unknown amenity": ("'jacuzzi', which is not in the accepted amenity list", OUR_STANDARD),
    "Quantity on uncounted amenity": ("not a counted amenity", OUR_STANDARD),
    "Bad amenity detail": ("'gold' is not allowed", OUR_STANDARD),
    "Nested four levels": ("nested 4 levels deep", IMPORTER_REFUSES),
    "Latitude without longitude": ("not both", IMPORTER_REFUSES),
    "Bad listing category": ("category 'boats' is not allowed", IMPORTER_REFUSES),
    "Duplicate id": ("is used more than once", IMPORTER_REFUSES),
    "Bad check-in time": ("must be a time as HH:MM", OUR_STANDARD),
    "Season ends before start": ("season ends before it starts", OUR_STANDARD),
    "Link to missing listing": ("'lst_gone', which does not exist", IMPORTER_REFUSES),
    "Duplicate name": ("two rules have the same name", IMPORTER_REFUSES),
    "Duplicate amenity on a room": ("is listed more than once", IMPORTER_REFUSES),
    "Misspelled field": ("unknown field 'is_bokable'", IMPORTER_REFUSES),
}


def _fixture_problems():
    return check_file(FIXTURE, ACCEPTED)


def _for_workspace(problems, name):
    return [p for p in problems if p.where == f"Workspace '{name}'"]


def _seed() -> dict:
    return json.loads((REFERENCE / "seed-super.json").read_text(encoding="utf-8"))


def _season_rule(data: dict) -> dict:
    return next(r for r in data["workspaces"][0]["rules"] if r["id"] == "rul_rate_low")


def _house(data: dict) -> dict:
    return data["workspaces"][0]["resources"][0]


def test_seed_super_passes_every_check() -> None:
    assert check_export(_seed(), ACCEPTED) == []


def test_control_workspace_in_fixture_passes() -> None:
    assert _for_workspace(_fixture_problems(), "Control - clean") == []


@pytest.mark.parametrize("workspace_name", sorted(EXPECTED))
def test_each_deliberate_problem_has_its_reason_and_label(workspace_name: str) -> None:
    expected_text, expected_severity = EXPECTED[workspace_name]
    problems = _for_workspace(_fixture_problems(), workspace_name)
    matches = [p for p in problems if expected_text in p.reason]
    assert matches, f"expected a reason containing {expected_text!r} for {workspace_name!r}, got {[p.reason for p in problems]}"
    assert matches[0].severity == expected_severity


def test_fixture_covers_exactly_the_expected_cases() -> None:
    data = json.loads(FIXTURE.read_text(encoding="utf-8"))
    names = {w["name"] for w in data["workspaces"]} - {"Control - clean"}
    assert names == set(EXPECTED)


def test_misspelled_field_is_reported_with_its_exact_path() -> None:
    data = json.loads(FIXTURE.read_text(encoding="utf-8"))
    index = next(i for i, w in enumerate(data["workspaces"]) if w["name"] == "Misspelled field")
    problems = check_file(FIXTURE, ACCEPTED)
    expected = f"unknown field 'is_bokable' at workspaces[{index}].listings[0].is_bokable"
    assert any(expected in p.reason and p.severity == IMPORTER_REFUSES for p in problems)


def test_unknown_field_inside_a_room_gets_its_path() -> None:
    data = _seed()
    data["workspaces"][0]["resources"][0]["spaces"][0]["colour"] = "red"
    problems = check_export(data, ACCEPTED)
    assert any(
        "unknown field 'colour' at workspaces[0].resources[0].spaces[0].colour" in p.reason
        and p.severity == IMPORTER_REFUSES
        for p in problems
    )


def test_unknown_top_level_field_is_refused() -> None:
    data = _seed()
    data["notes"] = "not allowed"
    problems = check_export(data, ACCEPTED)
    assert any("unknown field 'notes' at notes" in p.reason and p.severity == IMPORTER_REFUSES for p in problems)


def test_price_as_text_passes() -> None:
    data = _seed()
    assert data["workspaces"][0]["rules"][0]["value"] == "40000"
    assert check_export(data, ACCEPTED) == []


def test_price_as_json_number_is_refused() -> None:
    data = _seed()
    data["workspaces"][0]["rules"][0]["value"] = 40000
    problems = check_export(data, ACCEPTED)
    assert any("must be text" in p.reason and p.severity == IMPORTER_REFUSES for p in problems)


def test_duplicate_resource_name_ignores_case_and_extra_spaces() -> None:
    data = _seed()
    house = data["workspaces"][0]["resources"][0]
    house["spaces"][1]["name"] = "  BEDROOM   1 (PRIMARY) "
    problems = check_export(data, ACCEPTED)
    assert any("two resources have the same name" in p.reason and p.severity == IMPORTER_REFUSES for p in problems)


def test_same_amenity_in_two_different_rooms_is_fine() -> None:
    # Seed-super already has air conditioning in more than one room. That must pass.
    assert check_export(_seed(), ACCEPTED) == []


def test_wrong_schema_version_fails() -> None:
    data = _seed()
    data["schema_version"] = "1.0"
    assert any("schema_version must be" in p.reason for p in check_export(data, ACCEPTED))


def test_amenity_with_no_key_is_refused() -> None:
    data = _seed()
    _house(data)["amenities"] = ["pool"]
    problems = check_export(data, ACCEPTED)
    assert any("has an amenity with no key" in p.reason and p.severity == IMPORTER_REFUSES for p in problems)


def test_amenity_quantity_as_text_is_refused() -> None:
    data = _seed()
    _house(data)["amenities"].append({"key": "backup_generator", "quantity": "2"})
    problems = check_export(data, ACCEPTED)
    assert any("quantity '2' must be a whole number" in p.reason and p.severity == IMPORTER_REFUSES for p in problems)


def test_amenity_details_as_a_list_is_refused() -> None:
    data = _seed()
    _house(data)["amenities"].append({"key": "water", "details": ["drinkable"]})
    problems = check_export(data, ACCEPTED)
    assert any("details must be an object" in p.reason and p.severity == IMPORTER_REFUSES for p in problems)


def test_yes_no_detail_must_be_true_or_false() -> None:
    data = _seed()
    _house(data)["amenities"].append({"key": "water", "details": {"drinkable": "yes"}})
    problems = check_export(data, ACCEPTED)
    assert any("detail 'drinkable': 'yes' must be true or false" in p.reason for p in problems)


def test_season_field_of_wrong_type_is_refused() -> None:
    data = _seed()
    _season_rule(data)["season_start"] = 20260416
    problems = check_export(data, ACCEPTED)
    assert any("season_start must be text" in p.reason and p.severity == IMPORTER_REFUSES for p in problems)


def test_min_days_as_text_is_refused() -> None:
    data = _seed()
    _season_rule(data)["min_days"] = "3"
    problems = check_export(data, ACCEPTED)
    assert any("min_days '3' must be a whole number" in p.reason and p.severity == IMPORTER_REFUSES for p in problems)


def test_departure_times_must_be_a_list_of_text() -> None:
    data = _seed()
    ferry_rule = next(r for r in data["workspaces"][2]["rules"] if r.get("departure_times"))
    ferry_rule["departure_times"] = ["08:00", 16]
    problems = check_export(data, ACCEPTED)
    assert any("departure_times must be a list of text" in p.reason and p.severity == IMPORTER_REFUSES for p in problems)


def test_season_date_in_wrong_format_is_only_our_standard() -> None:
    data = _seed()
    _season_rule(data)["season_start"] = "16/04/2026"
    problems = check_export(data, ACCEPTED)
    assert any("must be a real date as YYYY-MM-DD" in p.reason and p.severity == OUR_STANDARD for p in problems)


def test_main_passes_when_only_our_standard_rules_fail(tmp_path: Path, capsys) -> None:
    data = _seed()
    workspace = data["workspaces"][0]
    access_ids = {r["id"] for r in workspace["rules"] if r.get("subtype") == "access"}
    workspace["rules"] = [r for r in workspace["rules"] if r["id"] not in access_ids]
    workspace["relationships"] = [rel for rel in workspace["relationships"] if rel["target_id"] not in access_ids]
    for listing in workspace["listings"]:
        listing["rule_ids"] = [i for i in listing["rule_ids"] if i not in access_ids]
    path = tmp_path / "only-our-standard.json"
    path.write_text(json.dumps(data), encoding="utf-8")

    exit_code = main(["check", str(path)])
    output = capsys.readouterr().out
    assert exit_code == 0
    assert output.startswith("PASS: the importer will accept this file")
    assert "[our standard]" in output
    assert "FAIL" not in output


def test_main_prints_fail_when_importer_would_refuse(capsys) -> None:
    exit_code = main(["check", str(FIXTURE)])
    output = capsys.readouterr().out
    assert exit_code == 1
    assert output.startswith("FAIL: the importer will refuse")
    assert "[importer will refuse]" in output
    assert "[our standard]" in output


def test_reference_files_are_not_changed_by_the_checker() -> None:
    before = (REFERENCE / "accepted-values.json").read_bytes()
    check_export(_seed(), ACCEPTED)
    assert (REFERENCE / "accepted-values.json").read_bytes() == before


def test_unknown_subtype_is_our_standard_not_a_refusal() -> None:
    data = _seed()
    data["workspaces"][0]["rules"].append({"id": "rul_weird", "name": "Odd rule", "type": "policy",
                                           "subtype": "weird", "description": "x"})
    problems = [p for p in check_export(data, ACCEPTED) if "'weird'" in p.reason]
    assert problems and all(p.severity == OUR_STANDARD for p in problems)


def test_team_subtypes_damage_and_house_rules_are_allowed() -> None:
    data = _seed()
    data["workspaces"][0]["rules"].append({"id": "rul_damage", "name": "Deposit", "type": "policy",
                                           "subtype": "damage", "description": "x"})
    data["workspaces"][0]["rules"].append({"id": "rul_house", "name": "Pets", "type": "policy",
                                           "subtype": "house_rules", "description": "x"})
    assert not any("subtype" in p.reason for p in check_export(data, ACCEPTED))


def test_bookable_without_cancellation_is_refused_unless_draft() -> None:
    data = _seed()
    ws = data["workspaces"][0]
    listing = next(l for l in ws["listings"] if l.get("is_bookable") is True)
    cancel_ids = {r["id"] for r in ws["rules"] if r.get("subtype") == "cancellation"}
    ws["relationships"] = [rel for rel in ws["relationships"]
                           if not (rel["source_id"] == listing["id"] and rel["target_id"] in cancel_ids)]
    refused = [p for p in check_export(data, ACCEPTED) if "no cancellation policy" in p.reason]
    assert refused and all(p.severity == IMPORTER_REFUSES for p in refused)
    listing["lifecycle_state"] = "draft"
    drafts = [p for p in check_export(data, ACCEPTED) if "no cancellation policy" in p.reason
              or "draft" in p.reason]
    assert not any(p.severity == IMPORTER_REFUSES for p in check_export(data, ACCEPTED))
    assert any("draft until a cancellation policy is added" in p.reason and p.severity == OUR_STANDARD for p in drafts)
