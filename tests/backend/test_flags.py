from pathlib import Path

import pytest

from app import db, exporter, importer, report, scoring, store

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "bookable-flags.json"


@pytest.fixture
def conn(tmp_path: Path):
    connection = db.connect(tmp_path / "flags.sqlite")
    importer.import_file(connection, FIXTURE)
    yield connection
    connection.close()


def _id(conn, name):
    return conn.execute("SELECT id FROM listings WHERE name = ?", (name,)).fetchone()[0]


def test_tour_the_file_marks_not_bookable_with_no_price_is_scored_bookable_and_guessed(conn) -> None:
    result = scoring.score_listing(conn, _id(conn, "Tour without price"))
    assert result.bookable is True and result.bookable_guessed is True
    assert "No price yet" in result.missing


def test_rental_the_file_marks_not_bookable_with_no_price_is_scored_bookable_and_guessed(conn) -> None:
    result = scoring.score_listing(conn, _id(conn, "Rental without price"))
    assert result.listing_type == "rental"
    assert result.bookable is True and result.bookable_guessed is True


def test_tour_not_bookable_but_with_a_price_keeps_the_file_flag(conn) -> None:
    result = scoring.score_listing(conn, _id(conn, "Tour with price"))
    assert result.bookable is False and result.bookable_guessed is False


def test_restaurant_keeps_the_file_flag_even_with_no_price(conn) -> None:
    result = scoring.score_listing(conn, _id(conn, "Restaurant without price"))
    assert result.bookable is False and result.bookable_guessed is False


def test_a_hand_set_flag_is_kept_over_the_guess(conn) -> None:
    row = _id(conn, "Tour without price")
    store.set_by_hand(conn, "listings", row, "is_bookable", 0)
    result = scoring.score_listing(conn, row)
    assert result.bookable is False and result.bookable_guessed is False


def test_export_sends_the_file_flag_not_the_guess(conn) -> None:
    ws = conn.execute("SELECT id FROM workspaces WHERE name = 'Flags'").fetchone()[0]
    scoring.refresh_workspace(conn, ws)
    data, _report, _ids = exporter.build_export(conn, "workspaces", [ws])
    flags = {l["name"]: l["is_bookable"] for l in data["workspaces"][0]["listings"]}
    assert flags["Tour without price"] is False
    assert flags["Bookable tour with cancellation"] is True


def test_bookable_without_cancellation_is_exported_as_draft_and_listed(conn) -> None:
    ws = conn.execute("SELECT id FROM workspaces WHERE name = 'Flags'").fetchone()[0]
    data, rep, _ids = exporter.build_export(conn, "workspaces", [ws])
    lifecycle = {l["name"]: l["lifecycle_state"] for l in data["workspaces"][0]["listings"]}
    assert lifecycle["Bookable tour without cancellation"] == "draft"
    assert lifecycle["Bookable tour with cancellation"] == "active"
    assert rep["drafts"] == ["Flags: Bookable tour without cancellation"]
    assert "draft until a cancellation policy is added" in exporter.format_report(rep, [], "x.json")
    assert not any(p.severity == "importer will refuse" for p in exporter.check(data))


def test_breakdown_shows_the_guessed_count(conn) -> None:
    rows = report.bookable_by_type(conn)
    tour = next(e for e in rows if e["type"] == "tour")
    assert tour["guessed_bookable"] >= 1
    assert "Bookable guessed" in report.format_by_type(rows)
