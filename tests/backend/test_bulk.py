import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import bulk, db, importer, scoring, store
from app.main import app

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "scoring-cases.json"
NEEDS_ACCESS = ["Ride", "Unlinked stay", "Guessed"]


@pytest.fixture
def conn(tmp_path: Path):
    connection = db.connect(tmp_path / "bulk.sqlite")
    importer.import_file(connection, FIXTURE)
    yield connection
    connection.close()


def _import_id(conn) -> int:
    return conn.execute("SELECT MAX(id) FROM imports").fetchone()[0]


def _missing(conn, name: str) -> list[str]:
    return json.loads(conn.execute("SELECT missing_json FROM listings WHERE name = ?", (name,)).fetchone()[0])


def _access_rules(conn, workspace_name: str) -> int:
    return conn.execute(
        "SELECT COUNT(*) FROM rules ru JOIN workspaces w ON w.id = ru.workspace_id "
        "WHERE w.name = ? AND ru.subtype = 'access'", (workspace_name,)).fetchone()[0]


def test_standard_access_is_added_only_to_listings_that_have_none(conn) -> None:
    result = bulk.apply_standard_access(conn, _import_id(conn))
    assert result["listings"] == 3 and result["workspaces"] == 3
    for name in NEEDS_ACCESS:
        assert "No public access policy" not in _missing(conn, name), name
    # The complete stay already had an access policy: its workspace gets no new rule.
    assert _access_rules(conn, "Score complete stay") == 1


def test_the_new_policy_has_the_standard_content(conn) -> None:
    bulk.apply_standard_access(conn, _import_id(conn))
    rule = conn.execute("SELECT * FROM rules WHERE external_id = 'jvp_standard_public_access'").fetchone()
    assert rule["name"] == "Public listing"
    assert rule["type"] == "policy" and rule["subtype"] == "access"
    assert rule["value_text"] == "public"
    assert rule["description"] == "Anyone can view and request to book"


def test_source_is_recorded_as_bulk_standard_access_policy(conn) -> None:
    bulk.apply_standard_access(conn, _import_id(conn))
    row = conn.execute(
        "SELECT fs.source_kind, s.kind, s.label FROM field_sources fs JOIN sources s ON s.id = fs.source_id "
        "WHERE fs.table_name = 'rules' AND fs.field = 'name' AND fs.row_id = ("
        "SELECT id FROM rules WHERE external_id = 'jvp_standard_public_access' LIMIT 1)").fetchone()
    assert row["source_kind"] == "bulk" and row["kind"] == "bulk"
    assert row["label"] == "standard access policy"


def test_one_log_line_with_the_count(conn) -> None:
    result = bulk.apply_standard_access(conn, _import_id(conn))
    lines = conn.execute("SELECT message FROM activity_log WHERE action = 'bulk action'").fetchall()
    assert len(lines) == 1
    assert "3 listings in 3 workspaces" in lines[0]["message"]
    assert result["action_id"] is not None


def test_running_it_again_adds_nothing(conn) -> None:
    bulk.apply_standard_access(conn, _import_id(conn))
    again = bulk.apply_standard_access(conn, _import_id(conn))
    assert again == {"action_id": None, "listings": 0, "workspaces": 0}


def test_undo_removes_the_whole_action_and_restores_the_scores(conn) -> None:
    before = {name: _missing(conn, name) for name in NEEDS_ACCESS}
    action = bulk.apply_standard_access(conn, _import_id(conn))["action_id"]
    bulk.undo_bulk(conn, action)
    assert {name: _missing(conn, name) for name in NEEDS_ACCESS} == before
    assert conn.execute("SELECT COUNT(*) FROM rules WHERE external_id = 'jvp_standard_public_access'").fetchone()[0] == 0
    assert conn.execute("SELECT undone_utc FROM bulk_actions WHERE id = ?", (action,)).fetchone()[0]
    assert conn.execute("SELECT COUNT(*) FROM activity_log WHERE action = 'bulk action undone'").fetchone()[0] == 1


def test_undo_twice_is_refused(conn) -> None:
    action = bulk.apply_standard_access(conn, _import_id(conn))["action_id"]
    bulk.undo_bulk(conn, action)
    with pytest.raises(bulk.BulkError, match="already undone"):
        bulk.undo_bulk(conn, action)


def test_undo_is_refused_when_a_person_has_edited_part_of_it(conn) -> None:
    action = bulk.apply_standard_access(conn, _import_id(conn))["action_id"]
    rule_id = conn.execute("SELECT id FROM rules WHERE external_id = 'jvp_standard_public_access' LIMIT 1").fetchone()[0]
    store.set_by_hand(conn, "rules", rule_id, "description", "Our own wording")
    with pytest.raises(bulk.BulkError, match="by hand"):
        bulk.undo_bulk(conn, action)


def test_api_adds_and_undoes_the_policy(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("NSA_DB_PATH", str(tmp_path / "api.sqlite"))
    conn = db.connect(tmp_path / "api.sqlite")
    import_id = importer.import_file(conn, FIXTURE).import_id
    conn.close()
    client = TestClient(app)
    applied = client.post(f"/api/imports/{import_id}/standard-access")
    assert applied.status_code == 200 and applied.json()["listings"] == 3
    action_id = applied.json()["action_id"]
    assert client.post(f"/api/bulk-actions/{action_id}/undo").status_code == 200
    assert client.post(f"/api/bulk-actions/{action_id}/undo").status_code == 409
    assert client.post("/api/imports/9999/standard-access").status_code == 404


def test_report_after_the_policy_has_no_listing_missing_it() -> None:
    from app import report
    summary = report.score_report(FIXTURE, standard_access=True)
    assert "No public access policy" not in dict(summary["top_missing"])
