"""The export buttons' back end and the activity log page: saved exports, refusals, paging, filters and CSV."""

from __future__ import annotations

import csv
import io
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import contract, db, editor, exporter, importer, logbook, main

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "price-check.json"


@pytest.fixture
def conn(tmp_path: Path):
    connection = db.connect(tmp_path / "export-log.sqlite")
    importer.import_file(connection, FIXTURE)
    yield connection
    connection.close()


def _workspace(conn) -> int:
    return conn.execute("SELECT id FROM workspaces").fetchone()[0]


# ---- export

def test_workspace_export_is_saved_with_counts_drafts_and_left_out(conn, tmp_path: Path) -> None:
    result = exporter.save_export(conn, "workspaces", [_workspace(conn)], directory=tmp_path)
    assert Path(result["file"]).exists() and Path(result["report_file"]).exists()
    assert result["counts"]["listings"] == 3
    # Bookable listings with no cancellation policy are exported as drafts, and named in the result.
    assert len(result["drafts"]) == 3
    assert result["left_out"] == [] or all("count" in item for item in result["left_out"])


def test_export_endpoint_returns_the_saved_file_name(conn, tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(exporter, "EXPORTS_DIR", tmp_path / "exports")
    monkeypatch.setenv("NSA_DB_PATH", str(conn.execute("PRAGMA database_list").fetchone()[2]))
    client = TestClient(main.app)
    response = client.post("/api/exports", json={"mode": "workspaces", "ids": [_workspace(conn)]})
    assert response.status_code == 200
    body = response.json()
    assert body["file"].endswith(".json") and Path(body["file"]).exists()
    assert body["counts"]["workspaces"] == 1


def test_refused_export_returns_the_reasons_and_saves_nothing(conn, tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(exporter, "EXPORTS_DIR", tmp_path / "exports")
    monkeypatch.setenv("NSA_DB_PATH", str(conn.execute("PRAGMA database_list").fetchone()[2]))
    monkeypatch.setattr(exporter, "check", lambda data: [
        contract.Problem(where="Price check sample", reason="a test refusal")])
    client = TestClient(main.app)
    response = client.post("/api/exports", json={"mode": "workspaces", "ids": [_workspace(conn)]})
    assert response.status_code == 409
    detail = response.json()["detail"]
    assert "Nothing was saved" in detail["message"]
    assert detail["reasons"] == ["[importer will refuse] Price check sample: a test refusal"]
    assert not (tmp_path / "exports").exists() or not any((tmp_path / "exports").iterdir())
    assert conn.execute("SELECT COUNT(*) FROM activity_log WHERE is_error = 1").fetchone()[0] == 1


def test_export_with_nothing_to_export_is_refused(conn, tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(exporter, "EXPORTS_DIR", tmp_path / "exports")
    monkeypatch.setenv("NSA_DB_PATH", str(conn.execute("PRAGMA database_list").fetchone()[2]))
    client = TestClient(main.app)
    response = client.post("/api/exports", json={"mode": "ready", "ids": []})
    assert response.status_code == 400
    assert "nothing to export" in response.json()["detail"]


# ---- activity log

def _some_activity(conn) -> None:
    listing = conn.execute("SELECT id FROM listings WHERE name = 'Villa Pine'").fetchone()[0]
    rule = conn.execute("SELECT id FROM rules WHERE name = 'Villa Pine weekly rate'").fetchone()[0]
    editor.keep_price_flag(conn, listing, rule, "weekly_per_unit")
    editor.add_price_rule(conn, listing, "400", "flat", "Extra")
    exporter._log(conn, "export refused: test", is_error=True)


def test_log_is_newest_first_and_paged(conn) -> None:
    _some_activity(conn)
    first = logbook.page(conn, limit=2)
    assert first["total"] >= 3 and len(first["items"]) == 2
    assert first["items"][0]["id"] > first["items"][1]["id"]
    second = logbook.page(conn, limit=2, offset=2)
    assert second["items"][0]["id"] < first["items"][1]["id"]


def test_log_filters_by_errors_action_workspace_and_date(conn) -> None:
    _some_activity(conn)
    errors = logbook.page(conn, errors_only=True)["items"]
    assert errors and all(item["error"] for item in errors)
    kept = logbook.page(conn, action="edit")["items"]
    assert kept and all(item["action"] == "edit" for item in kept)
    in_workspace = logbook.page(conn, workspace_id=_workspace(conn))
    assert in_workspace["total"] > 0
    assert all(item["workspace"] == "Price check sample" for item in in_workspace["items"])
    assert logbook.page(conn, workspace_id=999)["total"] == 0
    assert logbook.page(conn, date_from="2999-01-01")["total"] == 0
    assert logbook.page(conn, date_to="2000-01-01")["total"] == 0
    assert "edit" in logbook.page(conn)["actions"]


def test_csv_has_the_same_filters_and_columns(conn) -> None:
    _some_activity(conn)
    text = logbook.csv_text(conn, errors_only=True)
    rows = list(csv.reader(io.StringIO(text)))
    assert rows[0] == logbook.COLUMNS
    assert len(rows) - 1 == logbook.page(conn, errors_only=True)["total"]
    assert all(row[-1] == "True" for row in rows[1:])


def test_log_endpoints_work(conn, monkeypatch) -> None:
    _some_activity(conn)
    monkeypatch.setenv("NSA_DB_PATH", str(conn.execute("PRAGMA database_list").fetchone()[2]))
    client = TestClient(main.app)
    page = client.get("/api/log", params={"errors_only": True, "limit": 5}).json()
    assert page["items"] and page["items"][0]["error"] is True
    csv_response = client.get("/api/log.csv", params={"action": "edit"})
    assert csv_response.status_code == 200
    assert "attachment" in csv_response.headers["content-disposition"]
    assert csv_response.text.splitlines()[0].startswith("id,when,workspace")
