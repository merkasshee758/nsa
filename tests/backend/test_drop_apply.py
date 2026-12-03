from pathlib import Path

import pytest

from app import db, drop_apply, editor, importer, rebuild, store
from app.main import app  # noqa: F401  (ensures routes import cleanly)

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "usvi-shape-sample.json"
DROP_FIX = Path(__file__).resolve().parents[1] / "fixtures" / "drop"


@pytest.fixture
def conn(tmp_path: Path):
    connection = db.connect(tmp_path / "drop-apply.sqlite")
    importer.import_file(connection, FIXTURE)
    yield connection
    connection.close()


def _lid(conn, name: str) -> int:
    return conn.execute("SELECT id FROM listings WHERE name = ?", (name,)).fetchone()[0]


def _pasted(text: str | None = None) -> dict:
    body = text if text is not None else (DROP_FIX / "pasted.txt").read_text(encoding="utf-8")
    return {"name": "pasted.txt", "mime_type": "text/plain", "text": body}


def _without_history(detail: dict) -> dict:
    # History is the change log itself; it records that the drop was undone, so it is compared separately.
    return {k: v for k, v in detail.items() if k != "history"}


def _all_summary_fields(summary: dict) -> set[str]:
    names = {c["field"] for c in summary["filled"]}
    names |= {c["field"] for c in summary["updated"]}
    names |= {c["field"] for c in summary["choices"]}
    return names


def test_drop_fills_and_records_every_piece(conn) -> None:
    lid = _lid(conn, "Cottage")
    detail = drop_apply.apply_drop(conn, lid, [_pasted()])
    summary = detail["drop_summary"]

    assert detail["drop_id"]
    assert summary["files"][0]["kind"] == "pasted_text"
    # Every recognised value ends up as filled, updated or a choice; nothing vanishes.
    fields = _all_summary_fields(summary)
    assert {"name", "capacity", "value_cents", "address", "host_name"} <= fields
    # The team's list has no place for bedrooms, beds or bathrooms yet, so those lines are not understood, with a reason.
    held = [u["reason"] for u in summary["not_understood"] if "no place" in u["reason"] or "team's list" in u["reason"]]
    assert len(held) == 3
    # The drop's original text is kept as a file on the listing, tagged with its kind.
    kept = conn.execute("SELECT drop_kind, extracted_text FROM files WHERE listing_id = ? AND drop_kind IS NOT NULL",
                        (lid,)).fetchall()
    assert len(kept) == 1 and kept[0]["drop_kind"] == "pasted_text"
    assert "Belle Vue Villa" in kept[0]["extracted_text"]


def test_drop_writes_activity_log_entries(conn) -> None:
    lid = _lid(conn, "Cottage")
    drop_apply.apply_drop(conn, lid, [_pasted()])
    actions = {r["action"] for r in conn.execute(
        "SELECT action FROM activity_log WHERE listing_id = ?", (lid,)).fetchall()}
    assert "drop" in actions


def test_hand_typed_value_is_never_overwritten(conn) -> None:
    lid = _lid(conn, "Cottage")
    store.set_by_hand(conn, "listings", lid, "name", "Our own name for the place")
    conn.commit()

    detail = drop_apply.apply_drop(conn, lid, [_pasted()])

    row = conn.execute("SELECT name FROM listings WHERE id = ?", (lid,)).fetchone()
    assert row["name"] == "Our own name for the place"
    choices = [c for c in detail["drop_summary"]["choices"] if c["field"] == "name"]
    assert choices and choices[0]["mine"] == "Our own name for the place"
    assert choices[0]["theirs"] == "Belle Vue Villa"


def test_choice_keep_mine_leaves_value_alone(conn) -> None:
    lid = _lid(conn, "Cottage")
    store.set_by_hand(conn, "listings", lid, "name", "Our own name")
    conn.commit()
    detail = drop_apply.apply_drop(conn, lid, [_pasted()])
    choice = next(c for c in detail["drop_summary"]["choices"] if c["field"] == "name")

    drop_apply.resolve_choice(conn, lid, choice, use_theirs=False)

    row = conn.execute("SELECT name FROM listings WHERE id = ?", (lid,)).fetchone()
    assert row["name"] == "Our own name"


def test_choice_use_theirs_applies_dropped_value(conn) -> None:
    lid = _lid(conn, "Cottage")
    store.set_by_hand(conn, "listings", lid, "name", "Our own name")
    conn.commit()
    detail = drop_apply.apply_drop(conn, lid, [_pasted()])
    choice = next(c for c in detail["drop_summary"]["choices"] if c["field"] == "name")

    drop_apply.resolve_choice(conn, lid, choice, use_theirs=True)

    row = conn.execute("SELECT name FROM listings WHERE id = ?", (lid,)).fetchone()
    assert row["name"] == "Belle Vue Villa"


def test_undo_restores_the_listing_exactly(conn) -> None:
    lid = _lid(conn, "Cottage")
    before = editor.listing_detail(conn, lid)
    detail = drop_apply.apply_drop(conn, lid, [_pasted()])
    drop_id = detail["drop_id"]
    assert editor.listing_detail(conn, lid) != before

    drop_apply.undo_drop(conn, lid, drop_id)

    after = editor.listing_detail(conn, lid)
    assert _without_history(after) == _without_history(before)
    drop_entries = [h for h in after["history"] if h["summary"].startswith("Drop:")]
    assert drop_entries and all(h["undone"] for h in drop_entries)
    assert conn.execute("SELECT COUNT(*) FROM files WHERE listing_id = ? AND drop_kind IS NOT NULL",
                        (lid,)).fetchone()[0] == 0


def test_undo_twice_is_refused(conn) -> None:
    lid = _lid(conn, "Cottage")
    drop_id = drop_apply.apply_drop(conn, lid, [_pasted()])["drop_id"]
    drop_apply.undo_drop(conn, lid, drop_id)
    with pytest.raises(editor.EditError):
        drop_apply.undo_drop(conn, lid, drop_id)


def test_export_rows_exclude_drop_files(conn) -> None:
    lid = _lid(conn, "Cottage")
    detail = drop_apply.apply_drop(conn, lid, [_pasted()])
    ws_id = conn.execute("SELECT workspace_id FROM listings WHERE id = ?", (lid,)).fetchone()[0]

    exported_names = {r["name"] for r in rebuild._rows(conn, "files", ws_id)}
    kept = conn.execute("SELECT name FROM files WHERE listing_id = ? AND drop_kind IS NOT NULL", (lid,)).fetchall()
    assert kept, "the drop should have kept its original"
    assert not any(r["name"] in exported_names for r in kept)


def test_resolve_choice_rejects_unknown_table_or_field(conn) -> None:
    lid = _lid(conn, "Cottage")
    bad_table = {"table": "sqlite_master", "row_id": 1, "field": "name", "mine": "x", "theirs": "y", "label": "x",
                 "source_kind": "pasted_text"}
    with pytest.raises(editor.EditError):
        drop_apply.resolve_choice(conn, lid, bad_table, use_theirs=True)
    bad_field = {"table": "listings", "row_id": lid, "field": "id; DROP TABLE listings", "mine": "x", "theirs": "y",
                 "label": "x", "source_kind": "pasted_text"}
    with pytest.raises(editor.EditError):
        drop_apply.resolve_choice(conn, lid, bad_field, use_theirs=True)
    assert conn.execute("SELECT COUNT(*) FROM listings").fetchone()[0] > 0
