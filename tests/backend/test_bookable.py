from pathlib import Path

import pytest

from app import db, importer, scoring

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "bookable-cases.json"


@pytest.fixture
def conn(tmp_path: Path):
    connection = db.connect(tmp_path / "bookable.sqlite")
    importer.import_file(connection, FIXTURE)
    yield connection
    connection.close()


def _id(conn, name: str) -> int:
    return conn.execute("SELECT id FROM listings WHERE name = ?", (name,)).fetchone()[0]


def test_bookable_listing_without_a_price_is_missing_the_price(conn) -> None:
    result = scoring.score_listing(conn, _id(conn, "Bookable stay no price"))
    assert result.bookable is True and result.bookable_guessed is False
    assert "No price yet" in result.missing
    assert "No cancellation policy" in result.missing


def test_not_bookable_listing_is_scored_without_the_price_items(conn) -> None:
    result = scoring.score_listing(conn, _id(conn, "Not bookable restaurant"))
    assert result.bookable is False
    assert "No price yet" not in result.missing
    assert "No cancellation policy" not in result.missing
    assert not any(text.startswith("No price per") for text in result.missing)
    # Covers: 10 common items minus the 2 price-related ones (8), plus opening hours and cuisine (2),
    # plus the rule that a not-bookable listing has no price rule (1).
    assert result.required_total == 12  # includes the required owner


def test_not_bookable_listing_with_a_price_rule_is_refused_as_missing(conn) -> None:
    result = scoring.score_listing(conn, _id(conn, "Not bookable with price"))
    assert "Remove the price: a listing that is not bookable cannot have one" in result.missing
    assert result.status != "ready"


def test_missing_bookable_flag_is_guessed_from_the_type(conn) -> None:
    stay = scoring.score_listing(conn, _id(conn, "Guessed stay"))
    assert stay.bookable is True and stay.bookable_guessed is True
    assert "No price yet" in stay.missing               # bookable, so price is required
    restaurant = scoring.score_listing(conn, _id(conn, "Guessed restaurant"))
    assert restaurant.bookable is False and restaurant.bookable_guessed is True
    assert "No price yet" not in restaurant.missing
    event = scoring.score_listing(conn, _id(conn, "Guessed event"))
    assert event.bookable is False and event.bookable_guessed is True


def test_guessed_flag_is_saved_on_the_listing(conn) -> None:
    row = conn.execute("SELECT is_bookable, is_bookable_guessed FROM listings WHERE name = 'Guessed restaurant'").fetchone()
    assert row["is_bookable"] == 0 and row["is_bookable_guessed"] == 1


def test_a_hand_set_bookable_flag_is_not_guessed_again(conn) -> None:
    from app import store
    row_id = _id(conn, "Guessed restaurant")
    store.set_by_hand(conn, "listings", row_id, "is_bookable", 1)
    result = scoring.score_listing(conn, row_id)
    assert result.bookable is True and result.bookable_guessed is False
    assert "No price yet" in result.missing


def test_breakdown_by_type_counts_bookable_and_missing_items(conn) -> None:
    from app import report
    rows = report.bookable_by_type(conn)
    assert sum(e["listings"] for e in rows) == 6
    assert sum(e["bookable"] for e in rows) == conn.execute(
        "SELECT COUNT(*) FROM listings WHERE is_bookable = 1").fetchone()[0]
    # "Not bookable with price" has a price rule linked, so it is not counted as not bookable with no price.
    not_bookable = sum(e["not_bookable"] for e in rows)
    assert sum(e["not_bookable_no_price"] for e in rows) == not_bookable - 1
    # The bookable stay has no price: the breakdown counts it under "No price yet".
    assert any(e["missing"]["No price yet"] >= 1 for e in rows)
    assert "Bookable listings by type" in report.format_by_type(rows)
