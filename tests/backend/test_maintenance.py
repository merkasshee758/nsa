"""Clearing leftover field records of deleted rows: only bookkeeping is removed, and it is logged once."""

from __future__ import annotations

from pathlib import Path

from app import db, editor, importer, maintenance

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "price-check.json"


def test_leftover_records_are_removed_and_logged_once(tmp_path: Path) -> None:
    conn = db.connect(tmp_path / "maintenance.sqlite")
    try:
        importer.import_file(conn, FIXTURE)
        listing = conn.execute("SELECT id FROM listings WHERE name = 'Cottage Ash'").fetchone()[0]
        editor.add_price_rule(conn, listing, "999", "flat", "Temporary")
        editor.undo_last(conn, listing)  # leaves the field records of the removed rule behind
        assert maintenance.clear_leftover_field_records(conn) >= 1
        orphans = conn.execute(
            "SELECT COUNT(*) FROM field_sources WHERE table_name = 'rules' AND row_id NOT IN (SELECT id FROM rules)"
        ).fetchone()[0]
        assert orphans == 0
        # Real rows are untouched.
        assert conn.execute("SELECT COUNT(*) FROM rules").fetchone()[0] == 10
        assert conn.execute("SELECT COUNT(*) FROM field_sources WHERE table_name = 'rules'").fetchone()[0] > 0
        assert conn.execute(
            "SELECT COUNT(*) FROM activity_log WHERE action = 'maintenance'").fetchone()[0] == 1
        assert maintenance.clear_leftover_field_records(conn) == 0
    finally:
        conn.close()
