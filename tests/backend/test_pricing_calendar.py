"""Pricing and availability: season rates with dates, extra fees, shared prices, blocked days, check-in times,
guest numbers, minimum stay, and spaces inside spaces."""

from __future__ import annotations

from pathlib import Path

import pytest

from app import db, editor, importer

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "villas-sample.json"


@pytest.fixture
def conn(tmp_path: Path):
    connection = db.connect(tmp_path / "pricing.sqlite")
    importer.import_file(connection, FIXTURE)
    yield connection
    connection.close()


def _lid(conn, name: str) -> int:
    return conn.execute("SELECT id FROM listings WHERE name = ?", (name,)).fetchone()[0]


def _rid(conn, name: str) -> int:
    return conn.execute("SELECT id FROM resources WHERE name = ? ORDER BY id", (name,)).fetchone()[0]


def _rate(detail: dict, name: str) -> dict:
    return next(r for r in detail["rules"] if r["name"] == name)


def test_a_season_rate_keeps_its_dates_and_minimum_stay(conn) -> None:
    listing = _lid(conn, "Bay House")
    detail = editor.add_price_rule(conn, listing, "900", "per_night", name="Winter high season",
                                   season_start="2026-12-15", season_end="2027-04-15", min_days=3)
    rate = _rate(detail, "Winter high season")
    assert (rate["amount"], rate["frequency"], rate["season_start"], rate["season_end"], rate["min_days"]) == \
        ("900.00", "per_night", "2026-12-15", "2027-04-15", 3)
    assert rate["kind"] == "rate"
    assert rate["shared_by"] == 1


def test_a_season_with_last_day_before_first_day_is_refused(conn) -> None:
    with pytest.raises(editor.EditError, match="last day of the season is before"):
        editor.add_price_rule(conn, _lid(conn, "Bay House"), "900", "per_night",
                              season_start="2027-01-10", season_end="2026-12-01")


def test_a_date_that_is_not_a_date_is_refused_in_plain_words(conn) -> None:
    with pytest.raises(editor.EditError, match="must be a date like 2026-12-20"):
        editor.add_price_rule(conn, _lid(conn, "Bay House"), "900", "per_night", season_start="20 Dec")


def test_an_extra_fee_is_a_fee_with_a_charged_when_line(conn) -> None:
    detail = editor.add_price_rule(conn, _lid(conn, "Bay House"), "75", "per_person", name="Extra guest",
                                   kind="fee", description="Charged for each guest over four")
    fee = _rate(detail, "Extra guest")
    assert fee["kind"] == "fee" and fee["description"] == "Charged for each guest over four"


def test_a_price_shared_by_two_listings_says_so(conn) -> None:
    bay, hill = _lid(conn, "Bay House"), _lid(conn, "Hill House")
    detail = editor.add_price_rule(conn, bay, "300", "per_night", name="Shared rate")
    rule_id = _rate(detail, "Shared rate")["id"]
    editor.link_rule(conn, hill, rule_id)
    assert _rate(editor.listing_detail(conn, bay), "Shared rate")["shared_by"] == 2
    assert _rate(editor.listing_detail(conn, hill), "Shared rate")["shared_by"] == 2


def test_season_dates_can_be_set_later_and_are_checked(conn) -> None:
    listing = _lid(conn, "Bay House")
    detail = editor.add_price_rule(conn, listing, "300", "per_night", name="Spring rate")
    rule_id = _rate(detail, "Spring rate")["id"]
    assert _rate(detail, "Spring rate")["season_start"] is None  # no dates yet
    detail = editor.edit_rule(conn, listing, rule_id, {"season_start": "2027-03-01", "season_end": "2027-04-30"})
    assert _rate(detail, "Spring rate")["season_end"] == "2027-04-30"
    with pytest.raises(editor.EditError, match="before the first day"):
        editor.edit_rule(conn, listing, rule_id, {"season_end": "2027-02-01"})


def test_blocked_days_are_kept_and_can_be_undone(conn) -> None:
    listing = _lid(conn, "Bay House")
    detail = editor.add_blocked_dates(conn, listing, "2027-01-10", "2027-01-12")
    blocked = [r for r in detail["rules"] if r["blocked_start"]]
    assert [(r["blocked_start"], r["blocked_end"]) for r in blocked] == [("2027-01-10", "2027-01-12")]
    assert [r for r in editor.undo_last(conn, listing)["rules"] if r["blocked_start"]] == []
    with pytest.raises(editor.EditError, match="last day of the blocked dates is before"):
        editor.add_blocked_dates(conn, listing, "2027-01-12", "2027-01-10")


def test_check_in_and_check_out_times_are_one_rule_and_are_checked(conn) -> None:
    listing = _lid(conn, "Bay House")
    detail = editor.set_listing_times(conn, listing, "15:00", "11:00")
    detail = editor.set_listing_times(conn, listing, "16:00", "11:00")
    times = [r for r in detail["rules"] if r["check_in_time"]]
    assert len(times) == 1 and (times[0]["check_in_time"], times[0]["check_out_time"]) == ("16:00", "11:00")
    with pytest.raises(editor.EditError, match="Check-in time must be a time like 15:00"):
        editor.set_listing_times(conn, listing, "3pm", "11:00")


def test_guests_are_kept_on_the_building_the_listing_uses(conn) -> None:
    listing = _lid(conn, "Bay House")
    detail = editor.set_capacity(conn, listing, _rid(conn, "Bay House"), 8)
    assert next(r for r in detail["resources"] if r["name"] == "Bay House")["capacity"] == 8
    with pytest.raises(editor.EditError, match="not used by this listing"):
        editor.set_capacity(conn, listing, _rid(conn, "Hill House"), 4)
    with pytest.raises(editor.EditError, match="between 1 and 999"):
        editor.set_capacity(conn, listing, _rid(conn, "Bay House"), 0)


def test_a_space_can_be_added_inside_a_space_for_an_en_suite(conn) -> None:
    listing = _lid(conn, "Bay House")
    bedroom = _rid(conn, "Bedroom 1")
    detail = editor.add_room(conn, listing, bedroom, "En-suite", "bathroom")
    bay = next(r for r in detail["resources"] if r["name"] == "Bay House")
    bedroom_node = next(r for r in bay["rooms"] if r["name"] == "Bedroom 1")
    assert [r["name"] for r in bedroom_node["rooms"]] == ["En-suite"]


def test_a_space_in_a_building_another_listing_uses_is_refused(conn) -> None:
    with pytest.raises(editor.EditError, match="not used by this listing"):
        editor.add_room(conn, _lid(conn, "Bay House"), _rid(conn, "Hill House"), "Study", "room")


def test_the_new_space_types_are_accepted(conn) -> None:
    listing = _lid(conn, "Bay House")
    bay = _rid(conn, "Bay House")
    for subkind in ("living_room", "dining_room", "deck", "garden", "garage"):
        editor.add_room(conn, listing, bay, subkind.replace("_", " ").title(), subkind)
    names = [r["name"] for r in next(r for r in editor.listing_detail(conn, listing)["resources"] if r["name"] == "Bay House")["rooms"]]
    assert {"Living Room", "Garage"} <= set(names)
