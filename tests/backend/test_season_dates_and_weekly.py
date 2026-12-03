"""Season dates read from rate names (suggestions only until accepted, undoable), dated duplicate prices,
weekly rates on the calendar, and the fee switch."""

from __future__ import annotations

from pathlib import Path

import pytest

from app import calendar_pricing as cal, db, editor, importer, price_check, season_dates, bulk

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "villas-sample.json"


@pytest.fixture
def conn(tmp_path: Path):
    connection = db.connect(tmp_path / "season.sqlite")
    importer.import_file(connection, FIXTURE)
    yield connection
    connection.close()


def _workspace_and_bay(conn) -> tuple[int, int]:
    row = conn.execute("SELECT id, workspace_id FROM listings WHERE name = 'Bay House'").fetchone()
    return row["workspace_id"], row["id"]


@pytest.mark.parametrize("name, start, end", [
    ("Villa Kalorama – Low Season Rates: May 1 -Nov 18th $6,720/week", "2027-05-01", "2027-11-18"),
    ("Villa Kalorama – High Season -Nov. 27 To April 30th * Excludes holidays $8,960/week", "2026-11-27", "2027-04-30"),
    ("Villa Kalorama – Thanksgiving: Nov. 19th to 26th $8,960/week", "2026-11-19", "2026-11-26"),
    ("Villa Kalorama – Christmas and New Years - Dec. 16 to Jan 4 $12,600/week", "2026-12-16", "2027-01-04"),
])
def test_a_date_range_in_the_name_gives_the_coming_season_dates(name, start, end) -> None:
    assert season_dates.parse(name) == {"start": start, "end": end}


@pytest.mark.parametrize("name", [
    "Low season weekly rate, 1–6 people",       # numbers, but no month
    "Late arrival fee after 8 pm",              # a time, not a date range
    "Lost keys",
    "Christmas and New Year weekly rate",       # no dates in the name at all
    "Mar 31 - Feb 30",                          # not a real date
])
def test_a_name_without_a_full_date_range_gives_no_suggestion(name) -> None:
    assert season_dates.parse(name) is None


def test_suggestions_are_shown_then_saved_only_when_accepted_and_can_be_undone(conn) -> None:
    workspace, bay = _workspace_and_bay(conn)
    editor.add_price_rule(conn, bay, "6720", "flat", name="Villa Bay – Low Season Rates: May 1 -Nov 18th $6,720/week")
    suggestion = next(s for s in season_dates.suggestions(conn, workspace) if s["rule_name"].startswith("Villa Bay"))
    assert (suggestion["start"], suggestion["end"]) == ("2027-05-01", "2027-11-18")

    # Nothing is saved until accepted.
    row = conn.execute("SELECT season_start FROM rules WHERE id = ?", (suggestion["rule_id"],)).fetchone()
    assert row["season_start"] is None

    result = season_dates.accept(conn, workspace, [suggestion["rule_id"]])
    row = conn.execute("SELECT season_start, season_end FROM rules WHERE id = ?", (suggestion["rule_id"],)).fetchone()
    assert (row["season_start"], row["season_end"]) == ("2027-05-01", "2027-11-18")
    assert result["action_id"] is not None

    # Undo clears the dates it filled, and the action cannot be undone twice.
    bulk.undo_bulk(conn, result["action_id"])
    row = conn.execute("SELECT season_start, season_end FROM rules WHERE id = ?", (suggestion["rule_id"],)).fetchone()
    assert row["season_start"] is None and row["season_end"] is None
    with pytest.raises(bulk.BulkError):
        bulk.undo_bulk(conn, result["action_id"])


def test_accept_never_overwrites_dates_already_set(conn) -> None:
    workspace, bay = _workspace_and_bay(conn)
    editor.add_price_rule(conn, bay, "700", "flat", name="Summer Rates: Jun 1 - Aug 31 $700/week",
                          season_start="2027-06-05", season_end="2027-08-20")
    rule_id = conn.execute("SELECT id FROM rules WHERE name LIKE 'Summer Rates%'").fetchone()[0]
    assert all(s["rule_id"] != rule_id for s in season_dates.suggestions(conn, workspace))
    result = season_dates.accept(conn, workspace, [rule_id])
    assert result["action_id"] is None
    row = conn.execute("SELECT season_start, season_end FROM rules WHERE id = ?", (rule_id,)).fetchone()
    assert (row["season_start"], row["season_end"]) == ("2027-06-05", "2027-08-20")


def test_two_dated_rates_with_the_same_amount_and_dates_are_possible_duplicates_whatever_their_names(conn) -> None:
    _, bay = _workspace_and_bay(conn)
    editor.add_price_rule(conn, bay, "6720", "flat", name="Low season weekly rate, 1-6 people",
                          season_start="2027-05-01", season_end="2027-11-18")
    editor.add_price_rule(conn, bay, "6720", "flat", name="Something entirely different",
                          season_start="2027-05-01", season_end="2027-11-18")
    flags = [f for f in price_check.find_flags(conn, None) if f["listing_id"] == bay and f["flag"] == "possible_duplicate"]
    assert flags, "two dated rates with the same amount, charge and dates must be flagged"


def test_a_weekly_rate_shows_on_its_days_with_no_nightly_price_and_is_never_divided(conn) -> None:
    _, bay = _workspace_and_bay(conn)
    # A weekly-only listing: the fixture's nightly default price is taken off, so no night has a price.
    default_link = cal.month(conn, bay, 2027, 5)["default"]["link_id"]
    editor.unlink_rule(conn, bay, default_link)
    editor.add_price_rule(conn, bay, "6720", "flat", name="Low season weekly rate",
                          season_start="2027-05-01", season_end="2027-05-20")
    month = cal.month(conn, bay, 2027, 5)
    day = next(d for d in month["days"] if d["date"] == "2027-05-10")
    assert day["price"] is None and day["source"] is None  # no nightly price is invented
    assert day["weekly"]["amount"] == "6720.00"
    assert day["weekly"]["count"] == 1
    # Days outside the dates show no weekly rate.
    assert next(d for d in month["days"] if d["date"] == "2027-05-25")["weekly"] is None


def test_an_imported_flat_charge_counts_as_a_fee_until_it_is_switched_to_a_stay_price(conn) -> None:
    _, bay = _workspace_and_bay(conn)
    editor.add_price_rule(conn, bay, "50", "flat", name="Lost keys", kind="fee")
    rule = next(r for r in editor.listing_detail(conn, bay)["rules"] if r["name"] == "Lost keys")
    assert rule["kind"] == "fee"
    editor.edit_rule(conn, bay, rule["id"], {"kind": "rate"})
    rule = next(r for r in editor.listing_detail(conn, bay)["rules"] if r["name"] == "Lost keys")
    assert rule["kind"] == "rate"
    month = cal.month(conn, bay, 2027, 5)
    assert any(p["name"] == "Lost keys" for p in month["stay_prices"])
