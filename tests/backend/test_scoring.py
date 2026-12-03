import json
from pathlib import Path

import pytest

from app import editor, db, importer, scoring, store

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "scoring-cases.json"
VOCAB = json.loads((Path(__file__).resolve().parents[2] / "reference" / "team-vocabulary.json").read_text())

# One label per pattern that only that pattern's checklist can produce.
PATTERN_LABEL = {
    "departure": "No duration",
    "exclusive": "No price per hour, day, block or group",
    "transport": "No vehicle or vessel added",
    "self_drive": "No make",
    "dispatched": "No staff member or service added",
    "admission": "No venue or place added",
    "covers": "No cuisine",
}


# The sample files' photos come from these websites. A team approves a website before its photos are allowed,
# so the tests approve them first (the list is empty by default).
SAMPLE_PHOTO_SOURCES = ("example.com", "thevillacollection.com", "philovillas.com", "i0.wp.com",
                        "www.antiguayachtshow.com", "www.stjohnsignature.com", "caribbean-getaway.com")


def approve_sample_sources(conn) -> None:
    for domain in SAMPLE_PHOTO_SOURCES:
        editor.add_approved_source(conn, domain)


@pytest.fixture
def conn(tmp_path: Path):
    connection = db.connect(tmp_path / "scoring.sqlite")
    approve_sample_sources(connection)
    importer.import_file(connection, FIXTURE)
    yield connection
    connection.close()


def _listing(conn, name: str) -> dict:
    return dict(conn.execute("SELECT * FROM listings WHERE name = ?", (name,)).fetchone())


def _workspace_id(conn, name: str) -> int:
    return conn.execute("SELECT id FROM workspaces WHERE name = ?", (name,)).fetchone()[0]


def test_complete_listing_is_ready_with_its_score(conn) -> None:
    row = _listing(conn, "Stay")
    assert row["status"] == "ready"
    # All 10 common and 5 stay items pass (70 points). Nice-to-haves: amenities, room photos and
    # seasons pass; type details, accessibility, reviews and the villa's own location have no data.
    # 85 before the "main villa or car has its own location" nice-to-have was added; it is unticked here.
    assert row["score"] == 83
    assert json.loads(row["missing_json"]) == [
        "The main villa, car or boat has no location of its own",
        "No extra details for the type (not in the file format yet)",
        "No accessibility details",
        "No reviews (not in the file format yet)",
    ]


def test_incomplete_listing_is_not_ready_and_lists_required_items_first(conn) -> None:
    row = _listing(conn, "Ride")
    assert row["status"] == "in_progress"           # it has a name and a type, so it is not "not started"
    assert 0 < row["score"] < 30
    missing = json.loads(row["missing_json"])
    assert missing[0] == "No location on the map"
    assert "No price yet" in missing
    assert "No cancellation policy" in missing
    assert "No description" in missing
    # Nice-to-have items come after every required item.
    first_nice = missing.index("No rooms or spaces with amenities")
    assert all(missing.index(label) < first_nice for label in ["No price yet", "No cancellation policy", "No photo"])


def test_each_pattern_has_its_own_checklist(conn) -> None:
    listing_id = _listing(conn, "Stay")["id"]
    for slug, pattern in scoring.pattern_of_type().items():
        if pattern == "stay":
            continue
        conn.execute("UPDATE listings SET listing_type = ?, type_guessed = 0 WHERE id = ?", (slug, listing_id))
        result = scoring.score_listing(conn, listing_id)
        assert result.pattern == pattern, slug
        if pattern in PATTERN_LABEL:
            assert PATTERN_LABEL[pattern] in result.missing, pattern
        assert result.required_total == len(scoring.COMMON_REQUIRED) + len(scoring.PATTERN_REQUIRED[pattern])


def test_stay_pattern_checks_pass_on_the_complete_stay(conn) -> None:
    result = scoring.score_listing(conn, _listing(conn, "Stay")["id"])
    assert result.pattern == "stay"
    assert "No guest capacity" not in result.missing
    assert "No bedrooms listed" not in result.missing
    assert "No check-in and check-out times" not in result.missing


def test_guessed_type_is_marked_and_never_fails_the_listing(conn) -> None:
    row = _listing(conn, "Guessed")
    assert row["listing_type"] == "rental"
    assert row["type_guessed"] == 1
    # The guess does not fail the listing: the only required items it lacks are real gaps (no price).
    missing = json.loads(row["missing_json"])
    assert "No category or type" not in missing
    assert "No price yet" in missing


def test_a_hand_chosen_type_is_no_longer_a_guess(conn) -> None:
    row = _listing(conn, "Guessed")
    store.set_by_hand(conn, "listings", row["id"], "listing_type", "hotel")
    changed = _listing(conn, "Guessed")
    assert changed["listing_type"] == "hotel"
    assert changed["type_guessed"] == 0


def test_ride_with_a_vehicle_is_a_vehicle_rental() -> None:
    assert scoring.guess_type("ride", {"vehicle"}) == "vehicle-rental"
    assert scoring.guess_type("ride", {"vessel"}) == "vessel-rental"
    assert scoring.guess_type("ride", set()) == "private-transfer"
    assert scoring.guess_type("stay", set()) == "rental"
    assert scoring.guess_type(None, set()) is None


def test_price_in_the_workspace_but_not_linked_does_not_count(conn) -> None:
    row = _listing(conn, "Unlinked stay")
    assert "No price yet" in json.loads(row["missing_json"])
    assert row["status"] != "ready"


def test_saving_a_new_link_recalculates_without_being_asked(conn) -> None:
    before = json.loads(_listing(conn, "Unlinked stay")["missing_json"])
    store.insert(conn, "relationships", {
        "workspace_id": _workspace_id(conn, "Score unlinked price"), "source_type": "listing",
        "source_external_id": "l_unlinked", "target_type": "rule", "target_external_id": "p_free",
    }, source_kind="scrape")
    after = json.loads(_listing(conn, "Unlinked stay")["missing_json"])
    assert "No price yet" in before and "No price yet" not in after


def test_saving_a_linked_rule_through_the_normal_save_path_changes_the_score(conn) -> None:
    listing = _listing(conn, "Stay")
    price_rule = conn.execute(
        "SELECT id FROM rules WHERE external_id = 'p1' AND workspace_id = ?", (listing["workspace_id"],)).fetchone()[0]
    store.set_by_hand(conn, "rules", price_rule, "currency", None)
    changed = _listing(conn, "Stay")
    assert changed["score"] < listing["score"]
    assert changed["status"] != "ready"
    assert "A price is missing its amount or how it is charged" in json.loads(changed["missing_json"])


def test_batch_saves_recalculate_once_at_the_end(conn) -> None:
    ws = _workspace_id(conn, "Score unlinked price")
    with store.score_batch(conn):
        store.insert(conn, "relationships", {
            "workspace_id": ws, "source_type": "listing", "source_external_id": "l_unlinked",
            "target_type": "rule", "target_external_id": "p_free",
        }, source_kind="scrape")
        assert "No price yet" in json.loads(_listing(conn, "Unlinked stay")["missing_json"])  # not yet
    assert "No price yet" not in json.loads(_listing(conn, "Unlinked stay")["missing_json"])


def test_cuisine_service_area_and_duration_are_read_from_the_main_resource_attributes(conn) -> None:
    ws = _workspace_id(conn, "Score unlinked price")
    listing_id = _listing(conn, "Unlinked stay")["id"]
    resource_id = conn.execute(
        "SELECT id FROM resources WHERE external_id = 'r_room' AND workspace_id = ?", (ws,)).fetchone()[0]
    store.insert(conn, "relationships", {
        "workspace_id": ws, "source_type": "listing", "source_external_id": "l_unlinked",
        "target_type": "resource", "target_external_id": "r_room",
    }, source_kind="scrape")
    cases = {"cafe": ("cuisine", "No cuisine"), "concierge": ("service_area", "No service area"),
             "tour": ("duration", "No duration")}
    for slug, (key, label) in cases.items():
        conn.execute("UPDATE listings SET listing_type = ?, type_guessed = 0 WHERE id = ?", (slug, listing_id))
        store.set_by_hand(conn, "resources", resource_id, "attributes_json", json.dumps({key: "set"}))
        assert label not in scoring.score_listing(conn, listing_id).missing, slug
        store.set_by_hand(conn, "resources", resource_id, "attributes_json", json.dumps({}))
        assert label in scoring.score_listing(conn, listing_id).missing, slug


def test_every_unit_used_by_a_pattern_is_mapped_to_a_frequency_or_flagged() -> None:
    for pattern in VOCAB["taxonomy"]["patterns"].values():
        for unit in pattern["required_components"]["pricing"]["units"]:
            assert unit in scoring.FREQUENCY_FOR_UNIT or unit in scoring.NO_PRICE_RULE_UNITS, unit
    expected = {"per_ticket": "per_person", "per_seat": "per_person", "per_cover": "per_person",
                "per_trip": "flat", "per_group": "flat", "per_stay": "flat",
                "per_block": "flat", "per_service": "flat"}
    for unit, frequency in expected.items():
        assert scoring.FREQUENCY_FOR_UNIT[unit] == frequency, unit
    for flagged in ["per_week", "per_distance"]:
        assert scoring.FREQUENCY_FOR_UNIT[flagged] is None
    assert scoring.NO_PRICE_RULE_UNITS == {"menu_priced"}


def test_hand_edit_recalculates_the_score(conn) -> None:
    row = _listing(conn, "Stay")
    store.set_by_hand(conn, "listings", row["id"], "description", "")
    changed = _listing(conn, "Stay")
    assert changed["status"] != "ready"
    assert "No description" in json.loads(changed["missing_json"])
    assert changed["score"] < row["score"]


def test_workspace_summary_counts_ready_listings_and_average(conn) -> None:
    ws = _workspace_id(conn, "Score complete stay")
    summary = scoring.workspace_summary(conn, ws)
    assert summary == {"ready": 1, "total": 1, "average": 83}
