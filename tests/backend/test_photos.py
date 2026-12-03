"""Photos on a listing: adding links, permission, one cover, removing, undo, scoring and export."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app import bulk, db, editor, exporter, importer

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "price-check.json"
GOOD = "https://photos.example.com/villas/pine-front.jpg"
GOOD_TWO = "https://photos.example.com/villas/pine-pool.jpg"
AIRBNB = "https://a0.muscache.com/im/pictures/villa-front.jpg"


# The sample files' photos come from these websites. A team approves a website before its photos are allowed,
# so the tests approve them first (the list is empty by default).
SAMPLE_PHOTO_SOURCES = ("example.com", "thevillacollection.com", "philovillas.com", "i0.wp.com",
                        "www.antiguayachtshow.com", "www.stjohnsignature.com", "caribbean-getaway.com")


def approve_sample_sources(conn) -> None:
    for domain in SAMPLE_PHOTO_SOURCES:
        editor.add_approved_source(conn, domain)


@pytest.fixture
def conn(tmp_path: Path):
    connection = db.connect(tmp_path / "photos.sqlite")
    approve_sample_sources(connection)
    importer.import_file(connection, FIXTURE)
    yield connection
    connection.close()


def _listing(conn, name: str = "Villa Pine") -> int:
    return conn.execute("SELECT id FROM listings WHERE name = ?", (name,)).fetchone()[0]


def _photo_check(detail: dict) -> bool:
    return next(c["passed"] for c in detail["checks"] if c["key"] == "photo")


def test_adding_an_allowed_photo_ticks_the_photo_item_and_raises_the_score(conn) -> None:
    listing = _listing(conn)
    before = editor.listing_detail(conn, listing)
    assert _photo_check(before) is False
    after = editor.add_photos(conn, listing, [GOOD])
    assert _photo_check(after) is True
    assert after["score"] > before["score"]
    (photo,) = after["photos"]
    assert photo["name"] == "pine-front.jpg" and photo["permission"] == "allowed" and photo["cover"] is False


def test_an_airbnb_link_is_not_allowed_and_does_not_count(conn) -> None:
    listing = _listing(conn)
    before = editor.listing_detail(conn, listing)
    after = editor.add_photos(conn, listing, [AIRBNB])
    (photo,) = after["photos"]
    assert photo["permission"] == "not_allowed"
    assert _photo_check(after) is False
    assert after["score"] == before["score"]


def test_only_https_links_are_accepted_and_nothing_is_added_when_one_is_bad(conn) -> None:
    listing = _listing(conn)
    with pytest.raises(editor.EditError, match="only https links"):
        editor.add_photos(conn, listing, [GOOD, "http://photos.example.com/plain.jpg"])
    assert editor.listing_detail(conn, listing)["photos"] == []
    with pytest.raises(editor.EditError, match="paste at least one photo link"):
        editor.add_photos(conn, listing, ["   "])


def test_a_photo_can_be_marked_not_allowed_and_then_stops_counting(conn) -> None:
    listing = _listing(conn)
    detail = editor.add_photos(conn, listing, [GOOD])
    file_id = detail["photos"][0]["id"]
    assert _photo_check(editor.set_photo_permission(conn, listing, file_id, "not_allowed")) is False
    assert _photo_check(editor.set_photo_permission(conn, listing, file_id, "allowed")) is True
    with pytest.raises(editor.EditError, match="allowed for launch or not allowed"):
        editor.set_photo_permission(conn, listing, file_id, "maybe")


def test_there_is_one_cover_per_listing(conn) -> None:
    listing = _listing(conn)
    detail = editor.add_photos(conn, listing, [GOOD, GOOD_TWO])
    first, second = (p["id"] for p in detail["photos"])
    editor.set_cover(conn, listing, first)
    detail = editor.set_cover(conn, listing, second)
    covers = [p for p in detail["photos"] if p["cover"]]
    assert [p["id"] for p in covers] == [second]
    assert detail["photos"][0]["id"] == second  # the cover is listed first


def test_undo_takes_back_a_cover_an_add_and_a_removal(conn) -> None:
    listing = _listing(conn)
    editor.add_photos(conn, listing, [GOOD])
    file_id = editor.listing_detail(conn, listing)["photos"][0]["id"]
    editor.set_cover(conn, listing, file_id)
    assert editor.undo_last(conn, listing)["photos"][0]["cover"] is False
    assert editor.undo_last(conn, listing)["photos"] == []
    editor.add_photos(conn, listing, [GOOD])
    file_id = editor.listing_detail(conn, listing)["photos"][0]["id"]
    assert editor.remove_photo(conn, listing, file_id)["photos"] == []
    restored = editor.undo_last(conn, listing)["photos"]
    assert [p["url"] for p in restored] == [GOOD]


def test_export_sends_allowed_photos_with_the_cover_first_and_leaves_out_the_rest(conn, tmp_path: Path, monkeypatch) -> None:
    listing = _listing(conn)
    editor.add_photos(conn, listing, [GOOD, GOOD_TWO, AIRBNB])
    photos = editor.listing_detail(conn, listing)["photos"]
    pool = next(p["id"] for p in photos if p["name"] == "pine-pool.jpg")
    editor.set_cover(conn, listing, pool)

    ws = conn.execute("SELECT workspace_id FROM listings WHERE id = ?", (listing,)).fetchone()[0]
    result = exporter.save_export(conn, "workspaces", [ws], directory=tmp_path)
    exported = json.loads(Path(result["file"]).read_text(encoding="utf-8"))
    files = exported["workspaces"][0]["files"]
    urls = [f["url"] for f in files]
    assert urls[0] == GOOD_TWO  # the cover first
    assert GOOD in urls and AIRBNB not in urls
    assert result["counts"]["photos"] == len(files) == 2
    assert any(item["what"] == "photos not allowed for launch" and item["count"] == 1 for item in result["left_out"])
    # The cover is a local marker, not a role the platform gets.
    assert all(r.get("role") is None for r in exported["workspaces"][0]["relationships"])


def test_imported_photos_get_the_same_default_as_pasted_links(conn) -> None:
    # Imports and pasted links share one rule: approved source = allowed, Airbnb = not allowed, else Not set.
    assert editor.photo_permission_for(conn, GOOD) == "allowed"
    assert editor.photo_permission_for(conn, AIRBNB) == "not_allowed"
    assert editor.photo_permission_for(conn, "https://www.airbnb.com/rooms/1/photos/2.jpg") == "not_allowed"
    assert editor.photo_permission_for(conn, "https://pics.unknown-site.org/a.jpg") is None


def test_a_link_from_an_unapproved_site_is_not_set_and_does_not_count(conn) -> None:
    listing = _listing(conn)
    before = editor.listing_detail(conn, listing)
    after = editor.add_photos(conn, listing, ["https://pics.unknown-site.org/pine.jpg"])
    (photo,) = after["photos"]
    assert photo["permission"] is None
    assert _photo_check(after) is False and after["score"] == before["score"]


def test_approved_sources_match_subdomains_and_airbnb_stays_not_allowed(conn) -> None:
    editor.add_approved_source(conn, "approved-pics.org")
    assert editor.photo_permission_for(conn, "https://cdn.approved-pics.org/a.jpg") == "allowed"
    assert editor.photo_permission_for(conn, "https://notapproved-pics.org/a.jpg") is None
    editor.add_approved_source(conn, "muscache.com")
    assert editor.photo_permission_for(conn, AIRBNB) == "not_allowed"


def test_approved_sources_are_checked_and_editable(conn) -> None:
    listing = _listing(conn)
    sources = editor.add_approved_source(conn, "https://WWW.Pine-Photos.com/gallery")
    assert {"domain": "pine-photos.com"} in [{"domain": s["domain"]} for s in sources]
    with pytest.raises(editor.EditError, match="already on the list"):
        editor.add_approved_source(conn, "pine-photos.com")
    with pytest.raises(editor.EditError, match="looks like example.com"):
        editor.add_approved_source(conn, "not a domain")
    detail = editor.add_photos(conn, listing, ["https://pine-photos.com/front.jpg"])
    assert detail["photos"][0]["permission"] == "allowed"
    source_id = next(s["id"] for s in sources if s["domain"] == "pine-photos.com")
    assert all(s["domain"] != "pine-photos.com" for s in editor.remove_approved_source(conn, source_id))


def test_allow_all_marks_not_set_photos_once_and_undo_puts_them_back(conn) -> None:
    listing = _listing(conn)
    editor.add_photos(conn, listing, ["https://pics.unknown-site.org/one.jpg", AIRBNB])
    ws = conn.execute("SELECT workspace_id FROM listings WHERE id = ?", (listing,)).fetchone()[0]
    result = editor.allow_all_photos(conn, ws)
    assert result["photos"] == 1 and result["action_id"] is not None
    perms = {p["url"]: p["permission"] for p in editor.listing_detail(conn, listing)["photos"]}
    assert perms["https://pics.unknown-site.org/one.jpg"] == "allowed"
    assert perms[AIRBNB] == "not_allowed"  # Airbnb is never changed by the bulk action
    assert editor.allow_all_photos(conn, ws)["photos"] == 0  # nothing left to do: no second action
    entry = conn.execute("SELECT message FROM activity_log WHERE action = 'bulk action' ORDER BY id DESC").fetchone()
    assert "1 photos" in entry[0] or "1 photo" in entry[0]

    bulk.undo_bulk(conn, result["action_id"])
    perms = {p["url"]: p["permission"] for p in editor.listing_detail(conn, listing)["photos"]}
    assert perms["https://pics.unknown-site.org/one.jpg"] is None
    assert conn.execute("SELECT undone_utc FROM bulk_actions WHERE id = ?", (result["action_id"],)).fetchone()[0]


def test_allow_all_undo_is_refused_when_a_photo_changed_since(conn) -> None:
    listing = _listing(conn)
    editor.add_photos(conn, listing, ["https://pics.unknown-site.org/one.jpg"])
    ws = conn.execute("SELECT workspace_id FROM listings WHERE id = ?", (listing,)).fetchone()[0]
    result = editor.allow_all_photos(conn, ws)
    file_id = editor.listing_detail(conn, listing)["photos"][0]["id"]
    editor.set_photo_permission(conn, listing, file_id, "not_allowed")
    with pytest.raises(bulk.BulkError, match="changed since"):
        bulk.undo_bulk(conn, result["action_id"])
