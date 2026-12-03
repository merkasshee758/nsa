"""Price check: each flag, and each action (keep, unlink, merge duplicate) with its undo."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from app import db, editor, importer, price_check, report

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "price-check.json"


@pytest.fixture
def conn(tmp_path: Path) -> sqlite3.Connection:
    connection = db.connect(tmp_path / "price-check.sqlite")
    importer.import_file(connection, FIXTURE)
    yield connection
    connection.close()


def _id(conn, table, name):
    return conn.execute(f"SELECT id FROM {table} WHERE name = ?", (name,)).fetchone()[0]


def _link(conn, listing_id, rule_id):
    return conn.execute(
        "SELECT r.id FROM relationships r JOIN listings l ON l.workspace_id = r.workspace_id "
        "AND l.external_id = r.source_external_id JOIN rules ru ON ru.workspace_id = r.workspace_id "
        "AND ru.external_id = r.target_external_id WHERE l.id = ? AND ru.id = ?", (listing_id, rule_id)).fetchone()[0]


def _flags(conn, listing_name, flag=None):
    return [f for f in price_check.find_flags(conn)
            if f["listing_name"] == listing_name and (flag is None or f["flag"] == flag)]


# ---- the four flags

def test_weekly_price_stored_per_night_is_flagged_as_importer_unsafe(conn) -> None:
    (item,) = _flags(conn, "Villa Pine", "weekly_per_unit")
    assert item["rule_name"] == "Villa Pine weekly rate"
    assert item["amount"] == "3000.00" and item["frequency"] == "per_night"
    assert item["importer_unsafe"] is True
    assert "not converted" in item["why"].lower()


def test_duplicate_rate_on_one_listing_keeps_the_one_named_after_it(conn) -> None:
    (item,) = _flags(conn, "Villa Pine", "possible_duplicate")
    assert item["rule_name"] == "High season weekly price"
    assert item["keeper_name"] == "Villa Pine – High season weekly rate" and item["keeper_named"] is True
    # Side by side: the fields the page shows before a merge.
    assert item["amount"] == item["keeper_amount"] == "4000.00"
    assert item["frequency"] == item["keeper_frequency"] == "flat"
    assert item["season"] == item["keeper_season"] == "no season dates"


def test_same_amount_but_different_fees_are_not_flagged(conn) -> None:
    # Lost keys and Late arrival fee both cost $50, but they are different charges.
    assert _flags(conn, "Cottage Rose", "possible_duplicate") == []


def test_high_season_and_low_season_at_the_same_price_are_not_flagged(conn) -> None:
    assert _flags(conn, "Cottage Ash", "possible_duplicate") == []


def test_name_comparison_decides_what_counts_as_the_same_price(conn) -> None:
    from app import price_check as pc
    assert pc.similar_names("High season weekly price", "Villa Pine – High season weekly rate", "Villa Pine")
    assert not pc.similar_names("Lost keys", "Late arrival fee", "Cottage Rose")
    assert not pc.similar_names("High season rate", "Low season rate", "Cottage Ash")
    assert not pc.similar_names("Rate", "Price", "Cottage Ash")  # no meaningful words left


def test_price_named_after_another_listing_is_flagged(conn) -> None:
    (item,) = _flags(conn, "Cottage Rose", "may_belong_elsewhere")
    assert item["rule_name"] == "Villa Pine sunset price"
    assert item["other_listing_name"] == "Villa Pine"


def test_a_clean_listing_has_no_flags(conn) -> None:
    assert _flags(conn, "Cottage Ash") == []


# ---- the actions, each undoable

def test_keep_hides_the_flag_and_undo_brings_it_back(conn) -> None:
    listing = _id(conn, "listings", "Villa Pine")
    rule = _id(conn, "rules", "Villa Pine weekly rate")
    editor.keep_price_flag(conn, listing, rule, "weekly_per_unit")
    assert _flags(conn, "Villa Pine", "weekly_per_unit") == []
    editor.undo_last(conn, listing)
    assert len(_flags(conn, "Villa Pine", "weekly_per_unit")) == 1


def test_keep_is_refused_for_a_price_that_is_not_flagged(conn) -> None:
    listing = _id(conn, "listings", "Cottage Ash")
    rule = _id(conn, "rules", "Cottage Ash rate")
    with pytest.raises(editor.EditError, match="not flagged"):
        editor.keep_price_flag(conn, listing, rule, "weekly_per_unit")


def test_unlink_removes_the_flagged_price_from_this_listing_and_undo_restores_it(conn) -> None:
    listing = _id(conn, "listings", "Cottage Rose")
    rule = _id(conn, "rules", "Villa Pine sunset price")
    editor.unlink_rule(conn, listing, _link(conn, listing, rule))
    assert _flags(conn, "Cottage Rose", "may_belong_elsewhere") == []
    editor.undo_last(conn, listing)
    assert len(_flags(conn, "Cottage Rose", "may_belong_elsewhere")) == 1


def test_merge_duplicate_removes_only_the_copy_and_undo_restores_it(conn) -> None:
    listing = _id(conn, "listings", "Villa Pine")
    copy = _id(conn, "rules", "High season weekly price")
    named = _id(conn, "rules", "Villa Pine – High season weekly rate")
    editor.merge_duplicate(conn, listing, _link(conn, listing, copy))
    assert _flags(conn, "Villa Pine", "possible_duplicate") == []
    linked = {r["name"] for r in editor.listing_detail(conn, listing)["rules"]}
    assert "Villa Pine – High season weekly rate" in linked and "High season weekly price" not in linked
    assert conn.execute("SELECT COUNT(*) FROM rules WHERE id = ?", (named,)).fetchone()[0] == 1
    editor.undo_last(conn, listing)
    assert len(_flags(conn, "Villa Pine", "possible_duplicate")) == 1


def test_merge_is_refused_for_a_price_that_is_not_a_duplicate(conn) -> None:
    listing = _id(conn, "listings", "Villa Pine")
    weekly = _id(conn, "rules", "Villa Pine weekly rate")
    with pytest.raises(editor.EditError, match="not flagged"):
        editor.merge_duplicate(conn, listing, _link(conn, listing, weekly))


def test_every_action_is_logged_in_the_listing_history_and_activity_log(conn) -> None:
    listing = _id(conn, "listings", "Villa Pine")
    rule = _id(conn, "rules", "Villa Pine weekly rate")
    editor.keep_price_flag(conn, listing, rule, "weekly_per_unit")
    history = editor.listing_detail(conn, listing)["history"]
    assert "price check: kept" in history[0]["summary"]
    assert conn.execute("SELECT COUNT(*) FROM activity_log WHERE message LIKE 'price check: kept%'").fetchone()[0] == 1


# ---- counts, the workspace list, and the report

def test_workspace_list_shows_the_open_price_check_count(conn) -> None:
    ws = conn.execute("SELECT id FROM workspaces").fetchone()[0]
    row = editor.workspaces(conn)["items"][0]
    assert row["id"] == ws and row["price_check"] == len(price_check.find_flags(conn))
    listing = _id(conn, "listings", "Villa Pine")
    editor.keep_price_flag(conn, listing, _id(conn, "rules", "Villa Pine weekly rate"), "weekly_per_unit")
    assert editor.workspaces(conn)["items"][0]["price_check"] == row["price_check"] - 1


def test_price_check_report_label_says_what_is_counted(tmp_path: Path) -> None:
    counts = report.price_check_report(FIXTURE)
    line = report.format_price_check(counts).splitlines()
    may = next(l for l in line if "may belong to another listing" in l)
    assert "1 links (one per listing and price)" in may
    assert "covering 1 listings and 1 different prices" in may


def test_price_check_counts_for_the_report(tmp_path: Path) -> None:
    counts = report.price_check_report(FIXTURE)
    assert counts["weekly_per_unit"]["items"] == 1
    assert counts["possible_duplicate"]["items"] == 1
    assert counts["may_belong_elsewhere"]["items"] == 1
    assert counts["total"] == 3
    assert "Price check" in report.format_price_check(counts)


def test_undone_price_does_not_make_the_next_import_skip_its_rules(tmp_path: Path) -> None:
    """A deleted rule leaves its field records behind; a new rule must not inherit them and be skipped."""
    usvi_sample = Path(__file__).resolve().parents[1] / "fixtures" / "usvi-shape-sample.json"
    connection = db.connect(tmp_path / "reuse.sqlite")
    try:
        importer.import_file(connection, FIXTURE)
        listing = _id(connection, "listings", "Cottage Ash")
        editor.add_price_rule(connection, listing, "999", "flat", "Temporary")
        editor.undo_last(connection, listing)
        before = connection.execute("SELECT COUNT(*) FROM rules").fetchone()[0]
        importer.import_file(connection, usvi_sample)
        added = connection.execute("SELECT COUNT(*) FROM rules").fetchone()[0] - before
        assert added > 0
        assert connection.execute(
            "SELECT COUNT(*) FROM activity_log WHERE message LIKE 'skipped%'").fetchone()[0] == 0
    finally:
        connection.close()
