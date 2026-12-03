"""Calendar and pricing: each day's price from the rules, the order when prices overlap, warnings, blocks,
dated cancellation policies, and what the export leaves out."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest

from app import calendar_pricing as cal, db, editor, exporter, importer

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "villas-sample.json"


@pytest.fixture
def conn(tmp_path: Path):
    connection = db.connect(tmp_path / "calendar.sqlite")
    importer.import_file(connection, FIXTURE)
    yield connection
    connection.close()


def _bay(conn) -> int:
    return conn.execute("SELECT id FROM listings WHERE name = 'Bay House'").fetchone()[0]


def _day(month: dict, iso: str) -> dict:
    return next(d for d in month["days"] if d["date"] == iso)


def test_default_weekend_season_and_dates_prices_are_chosen_in_that_order(conn) -> None:
    listing = _bay(conn)
    cal.change(conn, listing, "default_price", {"amount": "300"})
    cal.change(conn, listing, "weekend_price", {"amount": "400", "days": "friday,saturday"})
    editor.add_price_rule(conn, listing, "500", "per_night", name="March season", scope="season",
                          season_start="2027-03-01", season_end="2027-03-10")
    cal.change(conn, listing, "dates_price", {"start": "2027-03-08", "end": "2027-03-09", "amount": "650"})

    march = cal.month(conn, listing, 2027, 3)
    assert _day(march, "2027-03-20")["price"] is not None
    # Far from the season: the weekend price if it is a Friday or Saturday, else the default.
    friday = _day(march, "2027-03-26")
    assert friday["source"] == "weekend" and friday["price"] == "400.00"
    monday = _day(march, "2027-03-22")
    assert monday["source"] == "default" and monday["price"] == "300.00"
    # Inside the season the season beats the weekend price.
    assert _day(march, "2027-03-02")["source"] == "season" and _day(march, "2027-03-02")["price"] == "500.00"
    # The dates price beats the season.
    assert _day(march, "2027-03-08")["source"] == "dates" and _day(march, "2027-03-08")["price"] == "650.00"
    assert march["unit"] == "per_night"


def test_two_seasons_at_the_same_level_on_one_day_warn(conn) -> None:
    listing = _bay(conn)
    editor.add_price_rule(conn, listing, "500", "per_night", name="A", scope="season",
                          season_start="2027-03-01", season_end="2027-03-10")
    editor.add_price_rule(conn, listing, "550", "per_night", name="B", scope="season",
                          season_start="2027-03-05", season_end="2027-03-06")
    march = cal.month(conn, listing, 2027, 3)
    assert _day(march, "2027-03-05")["warning"] is True
    assert _day(march, "2027-03-02")["warning"] is False


def test_blocked_days_keep_their_price_and_say_blocked(conn) -> None:
    listing = _bay(conn)
    cal.change(conn, listing, "default_price", {"amount": "300"})
    cal.change(conn, listing, "blocked", {"start": "2027-03-15", "end": "2027-03-16"})
    march = cal.month(conn, listing, 2027, 3)
    assert _day(march, "2027-03-15")["blocked"] is True
    assert _day(march, "2027-03-15")["price"] == "300.00"
    assert _day(march, "2027-03-17")["blocked"] is False


def test_past_days_are_marked_past(conn) -> None:
    listing = _bay(conn)
    cal.change(conn, listing, "default_price", {"amount": "300"})
    old = cal.month(conn, listing, 2001, 1)
    assert all(d["past"] for d in old["days"])
    future = cal.month(conn, listing, 2099, 1)
    assert not any(d["past"] for d in future["days"])


def test_a_season_can_be_applied_to_chosen_days_and_removed(conn) -> None:
    listing = _bay(conn)
    cal.change(conn, listing, "default_price", {"amount": "300"})
    editor.add_price_rule(conn, listing, "480", "per_night", name="Summer", scope="season",
                          season_start="2027-07-01", season_end="2027-08-31", min_days=3)
    season = next(r for r in cal.month(conn, listing, 2027, 7)["seasons"])
    cal.change(conn, listing, "apply_season", {"rule_id": season["id"], "start": "2027-07-10", "end": "2027-07-12"})
    july = cal.month(conn, listing, 2027, 7)
    assert _day(july, "2027-07-11")["source"] == "dates" and _day(july, "2027-07-11")["price"] == "480.00"
    cal.change(conn, listing, "remove_season", {"start": "2027-07-10", "end": "2027-07-12"})
    assert _day(cal.month(conn, listing, 2027, 7), "2027-07-11")["source"] == "season"


def test_default_settings_hold_minimum_and_maximum_nights(conn) -> None:
    listing = _bay(conn)
    cal.change(conn, listing, "default_price", {"amount": "300"})
    cal.change(conn, listing, "default_settings", {"min_days": "2", "max_days": "30"})
    default = cal.month(conn, listing, 2027, 3)["default"]
    assert (default["min_days"], default["max_days"]) == (2, 30)


def test_a_bad_weekday_is_refused_in_plain_words(conn) -> None:
    with pytest.raises(editor.EditError, match="is not a day of the week"):
        cal.change(conn, _bay(conn), "weekend_price", {"amount": "400", "days": "funday"})


def test_a_dated_cancellation_shows_on_the_calendar_and_is_left_out_of_the_export(conn, tmp_path: Path) -> None:
    listing = _bay(conn)
    cal.change(conn, listing, "default_price", {"amount": "300"})
    fixes_before = editor.listing_detail(conn, listing).get("fixes", [])
    cal.change(conn, listing, "cancellation", {"level": "strict", "start": "2027-03-01", "end": "2027-03-03"})
    march = cal.month(conn, listing, 2027, 3)
    assert _day(march, "2027-03-02")["cancellation"] == "strict"
    assert _day(march, "2027-03-05")["cancellation"] is None

    # The dated policy does not change the count of default cancellation policies.
    assert editor.listing_detail(conn, listing).get("fixes", []) == fixes_before

    ws = conn.execute("SELECT workspace_id FROM listings WHERE id = ?", (listing,)).fetchone()[0]
    result = exporter.save_export(conn, "workspaces", [ws], directory=tmp_path)
    exported = json.loads(Path(result["file"]).read_text(encoding="utf-8"))
    text = json.dumps(exported)
    assert "Cancellation 2027-03-01 to 2027-03-03" not in text
    left = [item for item in result["left_out"] if item["what"] == "date-specific cancellation policies"]
    assert left and left[0]["count"] == 1
    assert "Tony" in left[0]["reason"]


def test_a_cancellation_must_be_flexible_moderate_or_strict(conn) -> None:
    with pytest.raises(editor.EditError, match="Flexible, Moderate or Strict"):
        cal.change(conn, _bay(conn), "cancellation", {"level": "generous", "start": "2027-03-01", "end": "2027-03-02"})


def test_the_calendar_refuses_a_month_that_does_not_exist(conn) -> None:
    with pytest.raises(editor.EditError, match="between 1 and 12"):
        cal.month(conn, _bay(conn), 2027, 13)


def test_day_dates_are_real_days(conn) -> None:
    march = cal.month(conn, _bay(conn), 2027, 3)
    assert len(march["days"]) == 31 and march["days"][0]["date"] == date(2027, 3, 1).isoformat()


def test_a_weekly_rate_and_a_flat_fee_are_never_nightly_prices(conn) -> None:
    # Stored the way the real database stores them: one flat charge each, with the week in the name.
    listing = _bay(conn)
    editor.add_price_rule(conn, listing, "6720", "flat", name="Low season weekly rate, 1-6 people")
    editor.add_price_rule(conn, listing, "250", "flat", name="Lost keys", kind="fee")
    month = cal.month(conn, listing, 2027, 3)

    assert [w["amount"] for w in month["weekly"]] == ["6720.00"]
    assert all(d["price"] != "6720.00" for d in month["days"])
    assert all(d["price"] != "250.00" for d in month["days"])
    assert month["default"] is None or month["default"]["amount"] != "6720.00"

    fees = [r for r in editor.listing_detail(conn, listing)["rules"] if r["name"] == "Lost keys"]
    assert fees and fees[0]["kind"] == "fee"
