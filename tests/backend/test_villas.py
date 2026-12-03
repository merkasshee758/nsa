"""'Mark as villa': a suggestion for stay listings whose name says Villa. Confirmed, logged, undoable.
The dwelling is kept in the tool only and never exported."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app import bulk, db, exporter, importer

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "villas-sample.json"


@pytest.fixture
def conn(tmp_path: Path):
    connection = db.connect(tmp_path / "villas.sqlite")
    importer.import_file(connection, FIXTURE)
    connection.execute("UPDATE listings SET name = 'Sunset Villa' WHERE name = 'Bay House'")
    connection.execute("UPDATE listings SET name = 'Villa shuttle' WHERE name = 'Jeep Sample'")
    yield connection
    connection.close()


def _ws(conn) -> int:
    return conn.execute("SELECT workspace_id FROM listings WHERE name = 'Sunset Villa'").fetchone()[0]


def test_only_stay_listings_with_villa_in_the_name_are_suggested(conn) -> None:
    names = [r["name"] for r in bulk.villa_candidates(conn, _ws(conn))]
    assert names == ["Sunset Villa"]  # the shuttle has "Villa" in its name but is not a stay


def test_marking_needs_confirmation(conn) -> None:
    with pytest.raises(bulk.BulkError, match="confirm"):
        bulk.mark_villas(conn, _ws(conn), confirmed=False)
    assert conn.execute("SELECT dwelling FROM listings WHERE name = 'Sunset Villa'").fetchone()[0] is None


def test_marking_sets_the_dwelling_and_is_logged_and_undoable(conn) -> None:
    result = bulk.mark_villas(conn, _ws(conn), confirmed=True)
    assert result["listings"] == 1
    assert conn.execute("SELECT dwelling FROM listings WHERE name = 'Sunset Villa'").fetchone()[0] == "villa"
    assert bulk.villa_candidates(conn, _ws(conn)) == []
    logged = conn.execute("SELECT message FROM activity_log WHERE record = 'mark_villa'").fetchall()
    assert any("marked as villas" in r["message"] for r in logged)

    undone = bulk.undo_bulk(conn, result["action_id"])
    assert undone == {"listings_restored": 1}
    assert conn.execute("SELECT dwelling FROM listings WHERE name = 'Sunset Villa'").fetchone()[0] is None
    assert any("undone" in r["message"] for r in conn.execute(
        "SELECT message FROM activity_log WHERE record = 'mark_villa'").fetchall())
    with pytest.raises(bulk.BulkError, match="already undone"):
        bulk.undo_bulk(conn, result["action_id"])


def test_review_one_by_one_marks_only_the_chosen_listing(conn) -> None:
    other = conn.execute("SELECT id FROM listings WHERE category = 'stay' AND name != 'Sunset Villa' LIMIT 1").fetchone()[0]
    conn.execute("UPDATE listings SET name = 'Hill Villa' WHERE id = ?", (other,))
    ws = _ws(conn)
    assert len(bulk.villa_candidates(conn, ws)) == 2

    chosen = conn.execute("SELECT id FROM listings WHERE name = 'Hill Villa'").fetchone()[0]
    result = bulk.mark_villas(conn, ws, confirmed=True, listing_ids=[chosen])
    assert result["listings"] == 1
    assert [r["name"] for r in bulk.villa_candidates(conn, ws)] == ["Sunset Villa"]

    assert bulk.mark_villas(conn, ws, confirmed=True, listing_ids=[])["listings"] == 0
    bulk.undo_bulk(conn, result["action_id"])
    assert len(bulk.villa_candidates(conn, ws)) == 2


def test_the_dwelling_is_not_exported(conn, tmp_path: Path) -> None:
    bulk.mark_villas(conn, _ws(conn), confirmed=True)
    ws = _ws(conn)
    result = exporter.save_export(conn, "workspaces", [ws], directory=tmp_path)
    assert "dwelling" not in Path(result["file"]).read_text(encoding="utf-8")
    assert json.loads(Path(result["file"]).read_text(encoding="utf-8"))
