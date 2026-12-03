"""The exporter changes two things so the importer accepts the file, and says so: unknown attributes are
left out, and rules with the same name get a number. The database keeps the originals."""

from __future__ import annotations

import json
from pathlib import Path

from app import contract, db, exporter, importer

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "price-check.json"


def test_rule_names_that_repeat_get_a_number_and_the_first_keeps_its_name() -> None:
    rules = [{"name": "House rules"}, {"name": "house  rules "}, {"name": "House rules (2)"}, {"name": "Lost keys"}]
    renamed = exporter._make_rule_names_unique(rules)
    assert [r["name"] for r in rules] == ["House rules", "house  rules  (3)", "House rules (2)", "Lost keys"]
    assert renamed == [{"kind": "name", "was": "house  rules ", "now": "house  rules  (3)"}]


def test_unknown_attributes_are_kept_and_noted_as_our_standard() -> None:
    known = next(iter(contract._seed_field_names() & {"bedrooms", "bathrooms"}))
    resources = [{"name": "Villa", "attributes": {known: 4, "max_guests": 12}, "spaces": [
        {"name": "Bedroom 1", "attributes": {"max_guests": 2}}]}]
    details, attributes = exporter._strip_unsent(resources)
    assert resources[0]["attributes"] == {known: 4, "max_guests": 12}
    assert resources[0]["spaces"][0]["attributes"] == {"max_guests": 2}
    assert (details, attributes) == (0, 0)


def test_export_sends_the_second_same_named_rule_with_a_number(tmp_path: Path) -> None:
    conn = db.connect(tmp_path / "adjust.sqlite")
    try:
        importer.import_file(conn, FIXTURE)
        conn.execute("UPDATE rules SET name = 'Cottage Ash high season rate' WHERE external_id = 'pr_ash_low'")
        conn.execute("UPDATE rules SET name = 'Cottage Ash high season rate' WHERE external_id = 'pr_ash_high'")
        ws = conn.execute("SELECT id FROM workspaces").fetchone()[0]
        result = exporter.save_export(conn, "workspaces", [ws], directory=tmp_path)
        names = [r["name"] for r in json.loads(Path(result["file"]).read_text(encoding="utf-8"))["workspaces"][0]["rules"]]
        assert names.count("Cottage Ash high season rate") == 1
        assert "Cottage Ash high season rate (2)" in names
        assert any(item["now"] == "Cottage Ash high season rate (2)" for item in result["adjusted"])
        # The database keeps both names as they were.
        assert conn.execute("SELECT COUNT(*) FROM rules WHERE name = 'Cottage Ash high season rate'").fetchone()[0] == 2
        refusals = [p for p in contract.check_file(result["file"]) if p.severity == contract.IMPORTER_REFUSES]
        assert refusals == []
    finally:
        conn.close()
