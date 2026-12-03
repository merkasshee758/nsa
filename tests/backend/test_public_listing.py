import json
from pathlib import Path

import pytest

from app import bulk, db, importer

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "public-listing.json"


@pytest.fixture
def conn(tmp_path: Path):
    connection = db.connect(tmp_path / "public.sqlite")
    job = importer.import_file(connection, FIXTURE)
    yield connection, job.import_id
    connection.close()


def _public_rules(conn, workspace: str) -> int:
    return conn.execute(
        "SELECT COUNT(*) FROM rules r JOIN workspaces w ON w.id = r.workspace_id "
        "WHERE w.name = ? AND r.name = 'Public listing'", (workspace,)).fetchone()[0]


def test_import_makes_public_listing_with_value_public_an_access_policy_and_logs_it(conn) -> None:
    connection, _ = conn
    row = connection.execute("SELECT subtype FROM rules WHERE name = 'Public listing' AND external_id = 'pl'").fetchone()
    assert row["subtype"] == "access"
    usvi_form = connection.execute("SELECT subtype FROM rules WHERE external_id = 'pl3'").fetchone()
    assert usvi_form["subtype"] == "access"  # no value at all, as in the USVI file
    value = connection.execute("SELECT value_text FROM rules WHERE external_id = 'pl3'").fetchone()
    assert value["value_text"] == "public"  # the empty value is set to public and logged
    lines = connection.execute("SELECT message FROM activity_log WHERE action = 'import change'").fetchall()
    assert any("'house_rules' changed to 'access'" in line["message"] for line in lines)
    assert any("value set to 'public'" in line["message"] for line in lines)


def test_bulk_action_links_the_existing_policy_and_never_adds_a_second_one(conn) -> None:
    connection, import_id = conn
    result = bulk.apply_standard_access(connection, import_id)
    assert result["listings"] == 2 and result["workspaces"] == 2  # "Second" and "Lone"
    assert _public_rules(connection, "Has public listing") == 1  # no second copy
    assert _public_rules(connection, "No public listing") == 1  # the one workspace without one gets one
    assert _public_rules(connection, "Public listing without a value") == 1
    dupes = connection.execute(
        "SELECT COUNT(*) FROM (SELECT workspace_id FROM rules WHERE name = 'Public listing' "
        "GROUP BY workspace_id HAVING COUNT(*) > 1)").fetchone()[0]
    assert dupes == 0


def test_undo_removes_only_what_the_bulk_action_added(conn) -> None:
    connection, import_id = conn
    action = bulk.apply_standard_access(connection, import_id)["action_id"]
    bulk.undo_bulk(connection, action)
    assert _public_rules(connection, "Has public listing") == 1  # the existing policy is untouched
    assert _public_rules(connection, "No public listing") == 0
    assert connection.execute("SELECT COUNT(*) FROM relationships WHERE target_external_id = 'pl' "
                              "AND source_external_id = 'villa'").fetchone()[0] == 1
