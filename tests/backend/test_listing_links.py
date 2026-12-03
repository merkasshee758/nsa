"""The Resources and links section: every link from a listing, and the broken ones flagged.
A link is broken when the record it points to has gone. Reading the list changes nothing."""

from __future__ import annotations

from pathlib import Path

import pytest

from app import db, editor, importer

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "villas-sample.json"


@pytest.fixture
def conn(tmp_path: Path):
    connection = db.connect(tmp_path / "links.sqlite")
    importer.import_file(connection, FIXTURE)
    yield connection
    connection.close()


def _bay_house(conn):
    return conn.execute("SELECT * FROM listings WHERE name = 'Bay House'").fetchone()


def test_a_fresh_import_has_links_and_none_are_broken(conn) -> None:
    detail = editor.listing_detail(conn, _bay_house(conn)["id"])
    assert detail["links"], "the sample listing should link at least one rate, policy or photo"
    assert not [link for link in detail["links"] if link["broken"]]
    assert not [fix for fix in detail["fixes"] if fix["section"] == "links"]


def test_a_rate_whose_record_is_gone_is_flagged_as_broken(conn) -> None:
    listing = _bay_house(conn)
    rule = conn.execute(
        "SELECT ru.id, ru.external_id FROM relationships r JOIN rules ru "
        "ON ru.workspace_id = r.workspace_id AND ru.external_id = r.target_external_id "
        "WHERE r.source_external_id = ? AND r.target_type = 'rule' LIMIT 1", (listing["external_id"],)).fetchone()
    assert rule is not None
    conn.execute("DELETE FROM rules WHERE id = ?", (rule["id"],))
    detail = editor.listing_detail(conn, listing["id"])
    broken = [link for link in detail["links"] if link["broken"]]
    assert broken and broken[0]["kind"] == "Rate or policy"
    assert any(fix["section"] == "links" and "missing" in fix["text"] for fix in detail["fixes"])


def test_reading_the_links_changes_nothing(conn) -> None:
    listing = _bay_house(conn)
    before = conn.execute("SELECT COUNT(*) FROM relationships").fetchone()[0]
    editor.listing_detail(conn, listing["id"])
    assert conn.execute("SELECT COUNT(*) FROM relationships").fetchone()[0] == before
