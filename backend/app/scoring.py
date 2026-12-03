"""Completeness score for listings (SPEC section 6).

Each listing gets a score from 0 to 100. Required items make up 70 points and nice-to-haves 30.
A listing is "ready" only when every required item passes, whatever its score.

Links count only when they are real: a price counts only if a relationship row ties it to the
listing. A price that is merely somewhere in the workspace does not count.

Some items have no field in the file format yet. They always count as missing, and their label
says so, so nobody is told an item is filled when nothing can fill it.
"""

from __future__ import annotations

import json
import re
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, timezone
from functools import cache
from typing import Any, Callable

from .db import PROJECT_ROOT

VOCABULARY = PROJECT_ROOT / "reference" / "team-vocabulary.json"
REQUIRED_WEIGHT = 70
NICE_WEIGHT = 30
LISTING_CATEGORIES = ("stay", "activity", "event", "dining", "service", "taxi", "ride")
CATEGORY_DEFAULT_TYPE = {
    "stay": "rental",
    "activity": "tour",
    "event": "event",
    "dining": "restaurant",
    "service": "concierge",
    "taxi": "taxi",
}
RIDE_TYPE_BY_RESOURCE_KIND = {"vehicle": "vehicle-rental", "vessel": "vessel-rental"}
PRICE_TEXT = re.compile(r"^[0-9]+$")
ROLE_MEETING_OR_PICKUP = {"meeting_point", "pickup"}

# The price units the team's patterns use, and the frequency the importer accepts for each (SPEC 8.3).
# None means there is no matching frequency yet, so such a unit can never be met from a file.
FREQUENCY_FOR_UNIT: dict[str, str | None] = {
    "per_night": "per_night",
    "per_stay": "flat",
    "per_person": "per_person",
    "per_ticket": "per_person",
    "per_seat": "per_person",
    "per_cover": "per_person",
    "per_group": "flat",
    "per_trip": "flat",
    "per_hour": "per_hour",
    "per_day": "per_day",
    "per_week": None,
    "per_distance": None,
    "per_block": "flat",
    "per_service": "flat",
}
# Menu-priced listings need no price rule at all (SPEC 8.3).
NO_PRICE_RULE_UNITS = {"menu_priced"}


@dataclass
class ListingScore:
    listing_id: int
    listing_type: str | None
    type_guessed: bool
    pattern: str | None
    score: int
    status: str
    missing: list[str]
    required_total: int
    required_passed: int
    bookable: bool = True
    bookable_guessed: bool = False
    required_missing: tuple = ()
    checks: tuple = ()   # every item: name, required, passed, points (what it is worth), missing text

    @property
    def ready(self) -> bool:
        return self.required_passed == self.required_total


@cache
def _vocabulary() -> dict[str, Any]:
    return json.loads(VOCABULARY.read_text(encoding="utf-8"))


@cache
def pattern_of_type() -> dict[str, str]:
    return {item["slug"]: item["pattern"] for item in _vocabulary()["taxonomy"]["types"]}


# ---------------------------------------------------------------- what the checks look at

@dataclass
class _Facts:
    listing: dict[str, Any]
    locations: list[dict[str, Any]]
    rules: list[dict[str, Any]]           # rules really linked to this listing
    resources: list[dict[str, Any]]       # resources really linked to this listing
    spaces: list[dict[str, Any]]          # those resources and everything inside them
    photo_listing: bool                   # a file is linked to the listing
    photo_resource_ids: set[str]          # resources with a linked photo
    identities: list[dict[str, Any]]
    amenity_keys: dict[int, list[str]]    # resource row id -> amenity keys
    resource_locations: dict[int, list[dict[str, Any]]] = field(default_factory=dict)  # resource row id -> its locations

    def pricing(self) -> list[dict[str, Any]]:
        return [r for r in self.rules if r["type"] == "pricing"]

    def priced_with(self, units: set[str]) -> bool:
        return any(_price_complete(r) and r["frequency"] in units for r in self.pricing())

    def attribute(self, name: str) -> bool:
        for resource in self.resources:
            attributes = json.loads(resource["attributes_json"]) if resource["attributes_json"] else {}
            if attributes.get(name) not in (None, "", []):
                return True
        return False


def _price_complete(rule: dict[str, Any]) -> bool:
    return bool(rule["value_text"] and PRICE_TEXT.match(rule["value_text"])
                and rule["currency"] and rule["frequency"])


Check = Callable[[_Facts], tuple[bool, str]]


def _check(ok: bool, missing_label: str) -> tuple[bool, str]:
    return ok, missing_label


def _never(label: str) -> Check:
    return lambda f: (False, label)


def _capacity(label: str) -> Check:
    return lambda f: _check(any((r["capacity"] or 0) > 0 for r in f.resources), label)


def _linked_kind(kinds: set[str], label: str) -> Check:
    return lambda f: _check(any(r["kind"] in kinds for r in f.resources), label)


def _spaces_of(subkind: str, label: str) -> Check:
    return lambda f: _check(any(r["subkind"] == subkind for r in f.spaces), label)


def _price(units: set[str], label: str) -> Check:
    frequencies = {FREQUENCY_FOR_UNIT[u] for u in units} - {None}
    return lambda f: _check(f.priced_with(frequencies), label)


def _both_times(label: str) -> Check:
    """Opening hours are carried by check-in and check-out times on one rule."""
    return lambda f: _check(any(r["check_in_time"] and r["check_out_time"] for r in f.rules), label)


def _event_dates(label: str) -> Check:
    """Event dates are carried by season start and season end on one rule."""
    return lambda f: _check(any(r["season_start"] and r["season_end"] for r in f.rules), label)


def _attr(name: str, label: str) -> Check:
    return lambda f: _check(f.attribute(name), label)


def _roles(roles: set[str], label: str) -> Check:
    return lambda f: _check(any(loc["role"] in roles for loc in f.locations), label)


def _check_times(f: _Facts) -> tuple[bool, str]:
    ok = any(r["check_in_time"] and r["check_out_time"] for r in f.rules)
    return _check(ok, "No check-in and check-out times")


def _name(f: _Facts) -> tuple[bool, str]:
    return _check(bool(f.listing["name"]), "No name")


def _type(f: _Facts) -> tuple[bool, str]:
    return _check(f.listing["_type"] is not None, "No category or type")


def _coordinates(f: _Facts) -> tuple[bool, str]:
    ok = any(loc["latitude"] is not None and loc["longitude"] is not None for loc in f.locations)
    return _check(ok, "No location on the map")


def _main_resource_location(f: _Facts) -> tuple[bool, str]:
    """The main villa, car or boat (the first one linked) has a location of its own."""
    if not f.resources:
        return _check(False, "No villa, car or boat added to this listing")
    main = min(f.resources, key=lambda r: r["id"])
    ok = any(loc["address"] or (loc["latitude"] is not None) for loc in f.resource_locations.get(main["id"], []))
    return _check(ok, "The main villa, car or boat has no location of its own")


def _photo(f: _Facts) -> tuple[bool, str]:
    return _check(f.photo_listing, "No photo")


def _price_rule(f: _Facts) -> tuple[bool, str]:
    if any(_price_complete(r) for r in f.pricing()):
        return _check(True, "")
    if f.pricing():
        return _check(False, "A price is missing its amount or how it is charged")
    return _check(False, "No price yet")


def _cancellation(f: _Facts) -> tuple[bool, str]:
    """Exactly one cancellation policy. None, or more than one, is a missing item."""
    count = sum(1 for r in f.rules if r["subtype"] == "cancellation" and not (r["season_start"] or r["season_end"]))
    if count == 1:
        return _check(True, "No cancellation policy")
    if count == 0:
        return _check(False, "No cancellation policy")
    return _check(False, f"{count} cancellation policies: choose one")


def _owner(f: _Facts) -> tuple[bool, str]:
    return _check(any(i.get("relation") == "owner" for i in f.identities), "No owner: add one under Identities")


def _access(f: _Facts) -> tuple[bool, str]:
    return _check(any(r["subtype"] == "access" for r in f.rules), "No visible-to-guests policy")


def _owner_contact(f: _Facts) -> tuple[bool, str]:
    return _check(any(i["email"] or i["phone"] for i in f.identities), "No owner email or phone")


def _description(f: _Facts) -> tuple[bool, str]:
    return _check(bool((f.listing["description"] or "").strip()), "No description")


def _pickup_and_dropoff(f: _Facts) -> tuple[bool, str]:
    roles = {loc["role"] for loc in f.locations}
    return _check({"pickup", "dropoff"} <= roles, "No pickup and dropoff points")


def _departure_times(f: _Facts) -> tuple[bool, str]:
    return _check(any(r["departure_times_json"] for r in f.rules), "No departure times")




COMMON_REQUIRED: list[tuple[str, Check]] = [
    ("name", _name),
    ("type", _type),
    ("coordinates", _coordinates),
    ("meeting_point", _roles(ROLE_MEETING_OR_PICKUP, "No meeting or pickup point")),
    ("photo", _photo),
    ("price_rule", _price_rule),
    ("cancellation", _cancellation),
    ("access", _access),
    ("owner_contact", _owner_contact),
    ("owner", _owner),
    ("description", _description),
]

PATTERN_REQUIRED: dict[str, list[tuple[str, Check]]] = {
    "stay": [
        ("capacity", _capacity("No guest capacity")),
        ("bedrooms", _spaces_of("bedroom", "No bedrooms listed")),
        ("bathrooms", _spaces_of("bathroom", "No bathrooms listed")),
        ("price_night", _price({"per_night", "per_stay"}, "No price per night or per stay")),
        ("check_times", _check_times),
    ],
    "departure": [
        ("duration", _attr("duration", "No duration")),
        ("group_size", _capacity("No group size")),
        ("price_person_group", _price({"per_person", "per_group"}, "No price per person or per group")),
        ("departure_times", _departure_times),
    ],
    "exclusive": [
        ("boat_or_venue", _linked_kind({"vessel", "vehicle", "aircraft", "venue", "guide", "activity"},
                                       "No boat, vehicle, aircraft, venue, guide or activity added")),
        ("capacity", _capacity("No capacity")),
        ("price_block", _price({"per_hour", "per_day", "per_block", "per_group"},
                               "No price per hour, day, block or group")),
    ],
    "transport": [
        ("vehicle_or_vessel", _linked_kind({"vehicle", "vessel", "aircraft"}, "No vehicle or vessel added")),
        ("pickup_dropoff", _pickup_and_dropoff),
        ("price_seat_trip", _price({"per_seat", "per_trip", "per_distance"},
                                   "No price per seat, trip or distance")),
    ],
    "self_drive": [
        ("make", _attr("make", "No make")),
        ("model", _attr("model", "No model")),
        ("year", _attr("year", "No year")),
        ("seats", _capacity("No seats")),
        ("transmission", _attr("transmission", "No transmission")),
        ("fuel", _attr("fuel", "No fuel type")),
        ("pickup_point", _roles({"pickup"}, "No pickup point")),
        ("pickup_return_hours", _check_times),
        ("price_hour_day_week", _price({"per_hour", "per_day", "per_week"}, "No price per hour, day or week")),
        ("min_driver_age", _attr("min_driver_age", "No minimum driver age")),
    ],
    "dispatched": [
        ("staff_or_service", _linked_kind({"staff", "service"}, "No staff member or service added")),
        ("service_area", _attr("service_area", "No service area")),
        ("price_hour", _price({"per_hour"}, "No price per hour")),
        ("price_person", _price({"per_person"}, "No price per service or person")),
    ],
    "admission": [
        ("event_dates", _event_dates("No event dates (season start and end)")),
        ("venue_or_place", _linked_kind({"event", "place", "venue"}, "No venue or place added")),
        ("price_ticket", _price({"per_ticket"}, "No price per ticket")),
    ],
    "covers": [
        ("opening_hours", _both_times("No opening hours (check-in and check-out times)")),
        ("cuisine", _attr("cuisine", "No cuisine")),
    ],
}


def _any_space_amenities(f: _Facts) -> tuple[bool, str]:
    return _check(any(f.amenity_keys.get(r["id"]) for r in f.spaces), "")


def _any_space_photo(f: _Facts) -> tuple[bool, str]:
    return _check(any(r["external_id"] in f.photo_resource_ids for r in f.spaces), "")


def _seasons(f: _Facts) -> tuple[bool, str]:
    return _check(any(r["season"] or r["season_start"] for r in f.pricing()), "")


def _accessibility(f: _Facts) -> tuple[bool, str]:
    keys = [k for r in f.spaces for k in f.amenity_keys.get(r["id"], [])]
    return _check(any("access" in k or "wheelchair" in k for k in keys), "")


NICE_TO_HAVE: list[tuple[str, Check]] = [
    ("rooms_amenities", lambda f: (_any_space_amenities(f)[0], "No rooms or spaces with amenities")),
    ("room_photos", lambda f: (_any_space_photo(f)[0], "No photos on rooms")),
    ("resource_location", _main_resource_location),
    ("seasons", lambda f: (_seasons(f)[0], "No seasons set")),
    ("type_details", _never("No extra details for the type (not in the file format yet)")),
    ("accessibility", lambda f: (_accessibility(f)[0], "No accessibility details")),
    ("reviews", _never("No reviews (not in the file format yet)")),
]


# ---------------------------------------------------------------- type

def guess_type(category: str | None, resource_kinds: set[str]) -> str | None:
    """The default type for a category. A ride with a vehicle is a vehicle rental."""
    if category == "ride":
        for kind, slug in RIDE_TYPE_BY_RESOURCE_KIND.items():
            if kind in resource_kinds:
                return slug
        return "private-transfer"
    return CATEGORY_DEFAULT_TYPE.get(category or "")


# ---------------------------------------------------------------- scoring

def _facts(conn: sqlite3.Connection, listing: sqlite3.Row) -> _Facts:
    ws = listing["workspace_id"]
    locations = [dict(r) for r in conn.execute(
        "SELECT * FROM locations WHERE owner_type = 'listing' AND owner_id = ?", (listing["id"],))]
    links = conn.execute(
        "SELECT target_type, target_external_id FROM relationships WHERE workspace_id = ? "
        "AND source_type = 'listing' AND source_external_id = ?", (ws, listing["external_id"])).fetchall()
    rule_ids = {r["target_external_id"] for r in links if r["target_type"] == "rule"}
    resource_ids = {r["target_external_id"] for r in links if r["target_type"] == "resource"}
    rules = _by_external(conn, "rules", ws, rule_ids)
    resources = _by_external(conn, "resources", ws, resource_ids)

    spaces: list[dict[str, Any]] = []
    frontier = [r["id"] for r in resources]
    seen: set[int] = set()
    while frontier:
        found = [dict(r) for r in conn.execute(
            f"SELECT * FROM resources WHERE parent_id IN ({','.join('?' * len(frontier))})", frontier)]
        frontier = []
        for row in found:
            if row["id"] not in seen:
                seen.add(row["id"])
                spaces.append(row)
                frontier.append(row["id"])
    spaces = resources + [s for s in spaces if s["id"] not in {r["id"] for r in resources}]

    # Only photos marked allowed for launch count (an unmarked or not-allowed photo does not).
    photo_listing = conn.execute(
        "SELECT 1 FROM relationships r JOIN files f ON f.workspace_id = r.workspace_id "
        "AND f.external_id = r.source_external_id WHERE r.workspace_id = ? AND r.source_type = 'file' "
        "AND r.target_type = 'listing' AND r.target_external_id = ? AND f.permission = 'allowed' LIMIT 1",
        (ws, listing["external_id"])).fetchone() is not None
    photo_resource_ids = {r["target_external_id"] for r in conn.execute(
        "SELECT target_external_id FROM relationships WHERE workspace_id = ? AND source_type = 'file' "
        "AND target_type = 'resource'", (ws,))}
    identities = [dict(r) for r in conn.execute(
        "SELECT email, phone, relation FROM identities WHERE workspace_id = ?", (ws,))]
    amenity_keys: dict[int, list[str]] = {}
    for row in spaces:
        keys = [r["key"] for r in conn.execute(
            "SELECT key FROM amenities WHERE resource_id = ? AND key IS NOT NULL", (row["id"],))]
        if keys:
            amenity_keys[row["id"]] = keys
    resource_locations = {r["id"]: [dict(x) for x in conn.execute(
        "SELECT * FROM locations WHERE owner_type = 'resource' AND owner_id = ? ORDER BY id", (r["id"],))]
        for r in resources}
    return _Facts(
        listing=dict(listing), locations=locations, resource_locations=resource_locations, rules=rules, resources=resources, spaces=spaces,
        photo_listing=photo_listing, photo_resource_ids=photo_resource_ids,
        identities=identities, amenity_keys=amenity_keys,
    )


def _by_external(conn: sqlite3.Connection, table: str, ws: int, ids: set[str]) -> list[dict[str, Any]]:
    if not ids:
        return []
    marks = ",".join("?" * len(ids))
    return [dict(r) for r in conn.execute(
        f"SELECT * FROM {table} WHERE workspace_id = ? AND external_id IN ({marks})", (ws, *sorted(ids)))]


# Tours and rentals are bookable even when the file says no and there is no price: the scrape marks
# them not bookable when it found no price. Other types keep the file's flag.
GUESS_BOOKABLE_WHEN_NO_PRICE = {"tour", "rental"}


def _bookable(listing: sqlite3.Row, type_slug: str | None, pattern: str | None,
              has_price: bool, edited_by_hand: bool) -> tuple[bool, bool]:
    """Whether a listing is bookable, and whether that was guessed.

    A value a person set or approved by hand is kept. Otherwise the file's flag is used, except that a tour
    or rental the file marks not bookable, with no price, is scored as bookable and marked guessed.
    With no file flag at all, the type decides: covers (restaurants, bars, cafes) and events are not
    bookable; everything else is. A type that is not known counts as bookable.
    """
    if edited_by_hand and listing["is_bookable"] is not None:
        return bool(listing["is_bookable"]), False
    file_value = listing["file_is_bookable"]
    if file_value is not None:
        if not file_value and type_slug in GUESS_BOOKABLE_WHEN_NO_PRICE and not has_price:
            return True, True
        return bool(file_value), False
    if type_slug is None:
        return True, True
    return not (pattern == "covers" or type_slug == "event"), True


def _needs_booking(key: str) -> bool:
    """Price, cancellation and pricing-season items are required only for a bookable listing."""
    return key in ("price_rule", "cancellation") or key.startswith("price")


def _no_price_rule(f: _Facts) -> tuple[bool, str]:
    return _check(not f.pricing(), "Remove the price: a listing that is not bookable cannot have one")


def score_listing(conn: sqlite3.Connection, listing_id: int) -> ListingScore:
    """Work out the score for one listing without saving it."""
    listing = conn.execute("SELECT * FROM listings WHERE id = ?", (listing_id,)).fetchone()
    if listing is None:
        raise ValueError(f"listing {listing_id} does not exist")
    facts = _facts(conn, listing)
    type_slug = listing["listing_type"]
    if listing["type_guessed"] or type_slug is None:
        kinds = {r["kind"] for r in facts.resources if r["kind"]}
        type_slug = guess_type(listing["category"], kinds)
        guessed = type_slug is not None
    else:
        guessed = bool(listing["type_guessed"])
    facts.listing["_type"] = type_slug
    pattern = pattern_of_type().get(type_slug or "")
    edited = conn.execute(
        "SELECT 1 FROM field_sources WHERE table_name = 'listings' AND row_id = ? AND field = 'is_bookable' "
        "AND (edited_by_hand = 1 OR approved_by_hand = 1)", (listing_id,)).fetchone() is not None
    bookable, bookable_guessed = _bookable(listing, type_slug, pattern, bool(facts.pricing()), edited)

    required = list(COMMON_REQUIRED) + PATTERN_REQUIRED.get(pattern or "", [])
    nice = list(NICE_TO_HAVE)
    if not bookable:
        required = [(key, check) for key, check in required if not _needs_booking(key)]
        required.append(("no_price_rule", _no_price_rule))
        nice = [(key, check) for key, check in nice if key != "seasons"]

    required_results = [(label, *check(facts)) for label, check in required]
    nice_results = [(label, *check(facts)) for label, check in nice]
    required_passed = sum(1 for _, ok, _ in required_results if ok)
    nice_passed = sum(1 for _, ok, _ in nice_results if ok)
    score = round(REQUIRED_WEIGHT * required_passed / len(required_results)
                  + NICE_WEIGHT * nice_passed / len(nice_results))
    missing = [text for _, ok, text in required_results if not ok]
    missing += [text for _, ok, text in nice_results if not ok]
    checks = _checks(required_results, nice_results)
    status = "ready" if required_passed == len(required_results) else ("in_progress" if score > 0 else "not_started")
    return ListingScore(
        listing_id=listing_id, listing_type=type_slug, type_guessed=guessed, pattern=pattern,
        score=int(score), status=status, missing=missing,
        required_total=len(required_results), required_passed=required_passed,
        bookable=bookable, bookable_guessed=bookable_guessed,
        required_missing=tuple(text for _, ok, text in required_results if not ok),
        checks=tuple(checks),
    )


def _item_name(key: str, text: str) -> str:
    """The plain name of an item: 'No photo' becomes 'Photo'. Used when the item passes."""
    if key == "price_rule":
        return "Price"
    if key == "no_price_rule":
        return "No price yet (correct: not bookable)"
    if text.startswith("No "):
        return text[3:4].upper() + text[4:]
    return key.replace("_", " ").capitalize()


def _checks(required_results: list, nice_results: list) -> list[dict[str, Any]]:
    """Every item on the score list, with what it is worth. The points of the items add up to the score."""
    out: list[dict[str, Any]] = []
    for group, results, weight, required in (
            ("required", required_results, REQUIRED_WEIGHT, True),
            ("nice", nice_results, NICE_WEIGHT, False)):
        each = weight / len(results)
        for key, ok, text in results:
            out.append({"key": key, "name": _item_name(key, text), "required": required,
                        "passed": bool(ok), "points": round(each, 1), "missing": text, "group": group})
    return out


def refresh_workspace(conn: sqlite3.Connection, workspace_id: int) -> dict[str, Any]:
    """Recalculate every listing in a workspace and save the results. Returns the workspace summary."""
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    ids = [r["id"] for r in conn.execute("SELECT id FROM listings WHERE workspace_id = ? ORDER BY id", (workspace_id,))]
    for listing_id in ids:
        result = score_listing(conn, listing_id)
        current = conn.execute("SELECT status FROM listings WHERE id = ?", (listing_id,)).fetchone()
        status = "exported" if current["status"] == "exported" else result.status  # exported is never changed here
        conn.execute(
            "UPDATE listings SET listing_type = ?, type_guessed = ?, is_bookable = ?, is_bookable_guessed = ?, "
            "score = ?, status = ?, missing_json = ?, scored_utc = ? WHERE id = ?",
            (result.listing_type, 1 if result.type_guessed else 0, int(result.bookable),
             1 if result.bookable_guessed else 0, result.score, status, json.dumps(result.missing), now, listing_id),
        )
    return workspace_summary(conn, workspace_id)


def workspace_summary(conn: sqlite3.Connection, workspace_id: int) -> dict[str, Any]:
    rows = conn.execute("SELECT status, score FROM listings WHERE workspace_id = ?", (workspace_id,)).fetchall()
    total = len(rows)
    ready = sum(1 for r in rows if r["status"] == "ready")
    average = round(sum(r["score"] or 0 for r in rows) / total) if total else 0
    return {"ready": ready, "total": total, "average": average}


def workspace_of(conn: sqlite3.Connection, table: str, row_id: int) -> int | None:
    if table == "workspaces":
        return row_id
    if table in ("listings", "resources", "rules", "files", "identities", "relationships"):
        row = conn.execute(f"SELECT workspace_id FROM {table} WHERE id = ?", (row_id,)).fetchone()
        return row["workspace_id"] if row else None
    if table == "amenities":
        row = conn.execute("SELECT resource_id, listing_id FROM amenities WHERE id = ?", (row_id,)).fetchone()
        if row is None:
            return None
        if row["resource_id"]:
            return workspace_of(conn, "resources", row["resource_id"])
        return workspace_of(conn, "listings", row["listing_id"])
    if table == "locations":
        row = conn.execute("SELECT owner_type, owner_id FROM locations WHERE id = ?", (row_id,)).fetchone()
        if row is None:
            return None
        owner_table = {"workspace": "workspaces", "listing": "listings", "resource": "resources", "rule": "rules"}
        return workspace_of(conn, owner_table[row["owner_type"]], row["owner_id"])
    return None
