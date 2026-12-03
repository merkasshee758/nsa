"""Drop files never reach the export, and the export still passes the team's accepted values."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app import contract, db, drop_apply, exporter, importer

USVI_SHAPE = Path(__file__).resolve().parents[1] / "fixtures" / "usvi-shape-sample.json"
DROP_FIX = Path(__file__).resolve().parents[1] / "fixtures" / "drop"


@pytest.fixture
def conn(tmp_path: Path):
    connection = db.connect(tmp_path / "drop-export.sqlite")
    yield connection
    connection.close()


def _dropped_workspace(conn):
    importer.import_file(conn, USVI_SHAPE)
    lid = conn.execute("SELECT id FROM listings WHERE name = 'Cottage'").fetchone()[0]
    ws_id = conn.execute("SELECT workspace_id FROM listings WHERE id = ?", (lid,)).fetchone()[0]
    _dropped_workspace_on(conn, lid, ws_id)
    return lid, ws_id


def _dropped_workspace_on(conn, lid, ws_id):
    text = (DROP_FIX / "pasted.txt").read_text(encoding="utf-8")
    photo_bytes = (DROP_FIX / "property-photo.jpg").read_bytes()
    detail = drop_apply.apply_drop(conn, lid, [
        {"name": "pasted text", "text": text},
        {"name": "property-photo.jpg", "mime_type": "image/jpeg", "data": photo_bytes},
    ])
    drop_apply.answer_photo_question(conn, lid, detail["drop_id"], add_as_photo=True)


def test_drop_files_never_reach_the_export(conn) -> None:
    lid, ws_id = _dropped_workspace(conn)
    kept = [r["external_id"] for r in conn.execute(
        "SELECT external_id FROM files WHERE workspace_id = ? AND drop_kind IS NOT NULL", (ws_id,))]
    assert kept, "the drop should have kept its files"

    data, _report, _ids = exporter.build_export(conn, "workspaces", [ws_id])
    text = json.dumps(data)
    for external in kept:
        assert external not in text
    assert "property-photo.jpg" not in text
    assert "pasted text" not in text


def test_the_export_with_a_drop_passes_the_checker(conn) -> None:
    _lid, ws_id = _dropped_workspace(conn)
    data, _report, _ids = exporter.build_export(conn, "workspaces", [ws_id])
    refused = [p for p in exporter.check(data) if p.severity == contract.IMPORTER_REFUSES]
    assert refused == []


def test_the_drop_adds_no_accepted_value_notes_and_clears_a_refusal(conn) -> None:
    importer.import_file(conn, USVI_SHAPE)
    lid = conn.execute("SELECT id FROM listings WHERE name = 'Cottage'").fetchone()[0]
    ws_id = conn.execute("SELECT workspace_id FROM listings WHERE id = ?", (lid,)).fetchone()[0]
    accepted = contract.load_accepted()

    before = [(p.severity, p.reason) for p in contract.check_export(
        exporter.build_export(conn, "workspaces", [ws_id])[0], accepted)]
    _dropped_workspace_on(conn, lid, ws_id)
    after = [(p.severity, p.reason) for p in contract.check_export(
        exporter.build_export(conn, "workspaces", [ws_id])[0], accepted)]

    # A drop must never add a note about a value the team does not accept.
    assert [note for note in after if note not in before] == []
    # The price the drop found clears the importer's refusal that the sample had.
    assert ("importer will refuse", "Listing 'Cottage' is bookable but has no price rule linked to it") in before
    assert not any(sev == "importer will refuse" for sev, _ in after)
