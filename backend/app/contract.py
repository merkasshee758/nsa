"""Checks an export file against the importer's rules.

The rules come from reference/accepted-values.json and reference/seed-super.json.
Every problem has a label:

- "importer will refuse": the real importer rejects the file or the row.
- "our standard": a rule we added on top of the importer's rules.

The checker never changes the file and never changes the reference files.

Run from the project root with:
    make check FILE=path/to/file.json
"""

from __future__ import annotations

import json
import re
import sys
from dataclasses import dataclass
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterator
from urllib.parse import urlparse

PROJECT_ROOT = Path(__file__).resolve().parents[2]
ACCEPTED_VALUES_PATH = PROJECT_ROOT / "reference" / "accepted-values.json"
SEED_SUPER_PATH = PROJECT_ROOT / "reference" / "seed-super.json"

IMPORTER_REFUSES = "importer will refuse"
OUR_STANDARD = "our standard"

DAY_NAMES = {"monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"}
MAX_NESTING_DEPTH = 3
COUNTRY_CODE = re.compile(r"^[A-Z]{2}$")
CURRENCY_CODE = re.compile(r"^[A-Z]{3}$")
ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
CLOCK_TIME = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
WHOLE_NUMBER_TEXT = re.compile(r"^\d+$")

# Season fields the importer reads as text.
SEASON_TEXT_FIELDS = (
    "season", "season_start", "season_end", "applicable_week_days",
    "check_in_time", "check_out_time", "blocked_start", "blocked_end",
)
SEASON_DATE_FIELDS = ("season_start", "season_end", "blocked_start", "blocked_end")
SEASON_TIME_FIELDS = ("check_in_time", "check_out_time")
SEASON_COUNT_FIELDS = ("min_days", "max_days")


@dataclass(frozen=True)
class Problem:
    """One broken rule. `where` names the workspace (or "File"), `reason` says what is wrong."""

    where: str
    reason: str
    severity: str = IMPORTER_REFUSES

    def __str__(self) -> str:
        return f"[{self.severity}] {self.where}: {self.reason}"


def load_accepted(path: Path = ACCEPTED_VALUES_PATH) -> dict[str, Any]:
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)["accepted"]


def check_file(path: Path, accepted: dict[str, Any] | None = None) -> list[Problem]:
    with open(path, encoding="utf-8") as handle:
        data = json.load(handle)
    return check_export(data, accepted or load_accepted())


def check_export(data: Any, accepted: dict[str, Any]) -> list[Problem]:
    if not isinstance(data, dict):
        return [Problem("File", "the top level must be a JSON object")]

    problems: list[Problem] = []
    known = _known_field_names(accepted)
    for key in data:
        if key not in known:
            problems.append(_unknown_field("File", key, key))
    if data.get("schema_version") != accepted["schema_version"]:
        problems.append(Problem("File", f"schema_version must be \"{accepted['schema_version']}\""))
    workspaces = data.get("workspaces")
    if not isinstance(workspaces, list):
        return problems + [Problem("File", "'workspaces' must be a list")]

    for index, workspace in enumerate(workspaces):
        label = _workspace_label(workspace, index)
        problems.extend(_unknown_fields_below(workspace, f"workspaces[{index}]", label, known))
        problems.extend(_check_workspace(workspace, label, accepted))
    return problems


# ---------------------------------------------------------------- unknown fields

@lru_cache(maxsize=1)
def _seed_field_names() -> frozenset[str]:
    with open(SEED_SUPER_PATH, encoding="utf-8") as handle:
        return frozenset(_all_keys(json.load(handle)))


def _known_field_names(accepted: dict[str, Any]) -> frozenset[str]:
    """Every field name used in seed-super.json or listed in accepted-values.json."""
    return _seed_field_names() | frozenset(_all_keys(accepted))


def _all_keys(value: Any) -> Iterator[str]:
    if isinstance(value, dict):
        for key, child in value.items():
            yield key
            yield from _all_keys(child)
    elif isinstance(value, list):
        for child in value:
            yield from _all_keys(child)


def _unknown_field(where: str, key: str, path: str) -> Problem:
    return Problem(
        where,
        f"unknown field '{key}' at {path}. The importer refuses any field it does not recognise",
    )


# The importer checks only that these are objects, not the names inside them. A name the team's list does
# not have is "our standard" (a note in the report), never a refusal.
FREE_KEYS = ("attributes", "details")


def _unknown_fields_below(value: Any, path: str, where: str, known: frozenset[str]) -> list[Problem]:
    """Walk every nested object and list. Report each field name the importer does not know, with its path.

    An unknown field is reported once and its contents are not walked again. Names inside 'attributes' and
    amenity 'details' are notes only, because the importer does not check them.
    """
    problems: list[Problem] = []
    if isinstance(value, dict):
        free = path.rsplit(".", 1)[-1].split("[")[0] in FREE_KEYS
        for key, child in value.items():
            child_path = f"{path}.{key}"
            if free:
                if key not in known:
                    problems.append(Problem(where, f"'{key}' at {child_path} is not on the team's list, so it is sent as our standard", OUR_STANDARD))
                continue
            if key not in known:
                problems.append(_unknown_field(where, key, child_path))
            else:
                problems.extend(_unknown_fields_below(child, child_path, where, known))
    elif isinstance(value, list):
        for index, child in enumerate(value):
            problems.extend(_unknown_fields_below(child, f"{path}[{index}]", where, known))
    return problems


# ---------------------------------------------------------------- workspace

def _workspace_label(ws: Any, index: int) -> str:
    name = ws.get("name") if isinstance(ws, dict) else None
    return f"Workspace '{name}'" if isinstance(name, str) and name else f"Workspace {index + 1}"


def _check_workspace(ws: Any, where: str, acc: dict[str, Any]) -> list[Problem]:
    if not isinstance(ws, dict):
        return [Problem(where, "must be an object")]
    problems: list[Problem] = []
    name = ws.get("name")
    if not isinstance(name, str) or not name.strip():
        problems.append(Problem(where, "name is missing"))
    problems += _check_location(ws.get("location"), where, "location")
    problems += _check_identities(ws.get("identities", []), where, acc)

    resources = _list(ws, "resources")
    rules = _list(ws, "rules")
    files = _list(ws, "files")
    listings = _list(ws, "listings")
    relationships = _list(ws, "relationships")

    ids_by_type, id_problems = _collect_ids(where, resources, rules, files, listings)
    problems += id_problems
    problems += _check_resources(resources, where, acc)
    problems += _check_rules(rules, where, acc)
    problems += _check_files(files, where)
    problems += _check_listings(listings, where, acc, ids_by_type)
    problems += _check_relationships(relationships, where, acc, ids_by_type)
    problems += _check_bookable_listings(listings, relationships, rules, where)
    problems += _check_duplicate_names(resources, rules, listings, where, acc)
    return problems


def _list(container: dict[str, Any], key: str) -> list[Any]:
    value = container.get(key, [])
    return value if isinstance(value, list) else []


def _iter_spaces(resources: list[Any]) -> Iterator[tuple[dict[str, Any], dict[str, Any]]]:
    for resource in resources:
        if isinstance(resource, dict):
            for space in _list(resource, "spaces"):
                if isinstance(space, dict):
                    yield resource, space


def _collect_ids(where, resources, rules, files, listings):
    """Every id must be unique inside its workspace. Returns the ids by type."""
    ids_by_type: dict[str, set[str]] = {"resource": set(), "rule": set(), "file": set(), "listing": set()}
    seen: dict[str, str] = {}
    problems: list[Problem] = []

    def add(kind: str, item: Any, label: str) -> None:
        if not isinstance(item, dict) or not isinstance(item.get("id"), str) or not item["id"]:
            problems.append(Problem(where, f"a {label} has no id"))
            return
        item_id = item["id"]
        if item_id in seen:
            problems.append(Problem(where, f"id '{item_id}' is used more than once ({seen[item_id]} and {label})"))
        seen[item_id] = label
        ids_by_type[kind].add(item_id)

    for resource in resources:
        add("resource", resource, "resource")
    for _, space in _iter_spaces(resources):
        add("resource", space, "space")
    for rule in rules:
        add("rule", rule, "rule")
    for item in files:
        add("file", item, "file")
    for listing in listings:
        add("listing", listing, "listing")
    return ids_by_type, problems


def _check_location(loc: Any, where: str, label: str) -> list[Problem]:
    if loc is None:
        return []
    if not isinstance(loc, dict):
        return [Problem(where, f"{label} must be an object")]
    problems: list[Problem] = []
    code = loc.get("country_code")
    if code is not None and (not isinstance(code, str) or not COUNTRY_CODE.match(code)):
        problems.append(Problem(where, f"{label} country code '{code}' must be 2 capital letters"))
    lat, lon = loc.get("latitude"), loc.get("longitude")
    if (lat is None) != (lon is None):
        problems.append(Problem(where, f"{label} has a latitude or longitude but not both. They must come together or not at all"))
    for coord, low, high, text in ((lat, -90, 90, "latitude"), (lon, -180, 180, "longitude")):
        if coord is not None and (not _is_number(coord) or not low <= coord <= high):
            problems.append(Problem(where, f"{label} {text} '{coord}' is not a valid coordinate"))
    return problems


def _check_identities(identities: Any, where: str, acc: dict[str, Any]) -> list[Problem]:
    if not isinstance(identities, list):
        return [Problem(where, "identities must be a list")]
    problems: list[Problem] = []
    for identity in identities:
        for grant in (identity.get("grants", []) if isinstance(identity, dict) else []):
            relation = grant.get("relation") if isinstance(grant, dict) else None
            if relation not in acc["identity_relation"]:
                problems.append(Problem(where, f"identity relation '{relation}' is not allowed. Use one of: {', '.join(acc['identity_relation'])}"))
    return problems


# ---------------------------------------------------------------- resources and spaces

def _check_resources(resources, where, acc) -> list[Problem]:
    problems: list[Problem] = []
    kinds: dict[str, list[str]] = acc["resource_kinds"]
    for resource in resources:
        if not isinstance(resource, dict):
            problems.append(Problem(where, "a resource must be an object"))
            continue
        label = f"Resource '{resource.get('name', resource.get('id'))}'"
        problems += _check_kind(resource, where, label, kinds)
        problems += _check_amenities(resource.get("amenities", []), where, label, acc)
        problems += _check_location(resource.get("location"), where, f"{label} location")
        for space in _list(resource, "spaces"):
            if not isinstance(space, dict):
                problems.append(Problem(where, f"a space inside {label} must be an object"))
                continue
            space_label = f"Space '{space.get('name', space.get('id'))}' in {label}"
            if "spaces" in space:
                problems.append(Problem(where, f"{space_label} has its own 'spaces' list. Put every space in the building's list instead"))
            problems += _check_kind(space, where, space_label, kinds)
            problems += _check_amenities(space.get("amenities", []), where, space_label, acc)
    problems += _check_nesting(resources, where)
    return problems


def _check_nesting(resources: list[Any], where: str) -> list[Problem]:
    """Parent links and nesting depth. House > bedroom > en-suite is three levels."""
    problems: list[Problem] = []
    parent_of: dict[str, str | None] = {}
    for resource in resources:
        if isinstance(resource, dict) and isinstance(resource.get("id"), str):
            parent_of[resource["id"]] = resource.get("parent_id")
    for _, space in _iter_spaces(resources):
        if isinstance(space.get("id"), str):
            parent_of[space["id"]] = space.get("parent_id")
    for item_id, parent in parent_of.items():
        if parent is None:
            continue
        if parent not in parent_of:
            problems.append(Problem(where, f"'{item_id}' sits inside '{parent}', which does not exist in this workspace"))
            continue
        depth, cursor, seen = 1, item_id, {item_id}
        while parent_of.get(cursor) is not None:
            cursor = parent_of[cursor]
            if cursor in seen or cursor not in parent_of:
                break
            seen.add(cursor)
            depth += 1
        if depth > MAX_NESTING_DEPTH:
            problems.append(Problem(where, f"'{item_id}' is nested {depth} levels deep. The limit is {MAX_NESTING_DEPTH} (house, bedroom, en-suite)"))
    return problems


def _check_kind(item: dict[str, Any], where: str, label: str, kinds: dict[str, list[str]]) -> list[Problem]:
    kind, subkind = item.get("kind"), item.get("subkind")
    if kind == "seat" or subkind == "seat":
        return [Problem(where, f"{label} is a seat. Seats are not resources. List them in the vessel's attributes as seat_map")]
    if kind not in kinds:
        return [Problem(where, f"{label} has kind '{kind}', which is not allowed. Use one of: {', '.join(kinds)}")]
    if subkind not in kinds[kind]:
        return [Problem(where, f"{label} has subkind '{subkind}', which is not allowed for kind '{kind}'. Use one of: {', '.join(kinds[kind])}")]
    return []


def _check_amenities(amenities: Any, where: str, label: str, acc: dict[str, Any]) -> list[Problem]:
    if not isinstance(amenities, list):
        return [Problem(where, f"{label} amenities must be a list")]
    catalogue = {a["key"]: a for a in acc["amenities"]}
    problems: list[Problem] = []
    for amenity in amenities:
        if not isinstance(amenity, dict) or not isinstance(amenity.get("key"), str):
            problems.append(Problem(where, f"{label} has an amenity with no key. Write it as {{key, quantity, details}}"))
            continue
        key = amenity["key"]
        entry = catalogue.get(key)
        if entry is None:
            problems.append(Problem(where, f"{label} has amenity '{key}', which is not in the accepted amenity list", OUR_STANDARD))
            continue
        if "quantity" in amenity:
            quantity = amenity["quantity"]
            if not entry["counted"]:
                problems.append(Problem(where, f"{label} gives amenity '{key}' a quantity, but it is not a counted amenity", OUR_STANDARD))
            elif not (isinstance(quantity, int) and not isinstance(quantity, bool) and quantity >= 1):
                problems.append(Problem(where, f"{label} amenity '{key}' quantity '{quantity}' must be a whole number of 1 or more"))
        details = amenity.get("details")
        if details is None:
            continue
        if not isinstance(details, dict):
            problems.append(Problem(where, f"{label} amenity '{key}' details must be an object"))
            continue
        allowed = entry.get("details", {})
        for detail_name, value in details.items():
            if detail_name not in allowed:
                problems.append(Problem(where, f"{label} amenity '{key}' has detail '{detail_name}', which is not allowed", OUR_STANDARD))
                continue
            problem = _detail_problem(allowed[detail_name], value)
            if problem:
                problems.append(Problem(where, f"{label} amenity '{key}' detail '{detail_name}': {problem}", OUR_STANDARD))
    return problems


def _detail_problem(rule: Any, value: Any) -> str | None:
    if rule == "number":
        return None if _is_number(value) else f"'{value}' must be a number"
    if rule == "yes/no":
        return None if isinstance(value, bool) else f"'{value}' must be true or false"
    if rule == "list":
        return None if isinstance(value, list) else f"'{value}' must be a list"
    if isinstance(rule, list):
        values = value if isinstance(value, list) else [value]
        bad = [v for v in values if v not in rule]
        return None if not bad else f"'{bad[0]}' is not allowed. Use one of: {', '.join(map(str, rule))}"
    return None


# ---------------------------------------------------------------- rules

def _check_rules(rules, where, acc) -> list[Problem]:
    problems: list[Problem] = []
    for rule in rules:
        if not isinstance(rule, dict):
            problems.append(Problem(where, "a rule must be an object"))
            continue
        label = f"Rule '{rule.get('name', rule.get('id'))}'"
        rule_type = rule.get("type")
        if rule_type not in acc["rule_type"]:
            problems.append(Problem(where, f"{label} has type '{rule_type}', which is not allowed. Use one of: {', '.join(acc['rule_type'])}"))
        subtype = rule.get("subtype")
        if subtype is not None and subtype not in acc["rule_subtype"]:
            problems.append(Problem(where, f"{label} has subtype '{subtype}', which is not on the team's known list ({', '.join(acc['rule_subtype'])}). The importer accepts it", OUR_STANDARD))
        if rule_type == "pricing":
            problems += _check_price(rule, where, label, acc)
        problems += _check_season_fields(rule, where, label)
        problems += _check_locations(rule.get("locations", []), where, label, acc, "rule_location_role")
    return problems


def _check_price(rule, where, label, acc) -> list[Problem]:
    problems: list[Problem] = []
    value = rule.get("value")
    if value is None or value == "":
        problems.append(Problem(where, f"{label} is a price rule with no price"))
    elif not isinstance(value, str):
        problems.append(Problem(where, f"{label} price must be text such as \"40000\", not a number. The importer refuses number prices"))
    elif not WHOLE_NUMBER_TEXT.match(value):
        problems.append(Problem(where, f"{label} price '{value}' is not a whole number of cents. Write $400.00 as \"40000\""))
    currency = rule.get("currency")
    if not isinstance(currency, str) or not CURRENCY_CODE.match(currency):
        problems.append(Problem(where, f"{label} needs a 3-letter currency code such as USD"))
    frequency = rule.get("frequency")
    if frequency not in acc["price_frequency"]:
        problems.append(Problem(where, f"{label} frequency '{frequency}' is not allowed. Use one of: {', '.join(acc['price_frequency'])}"))
    return problems


def _check_season_fields(rule, where, label) -> list[Problem]:
    """Type checks are importer rules. Date, time, order and day-name checks are our standard."""
    problems: list[Problem] = []
    for field in SEASON_TEXT_FIELDS:
        if field in rule and not isinstance(rule[field], str):
            problems.append(Problem(where, f"{label} {field} must be text"))
    for field in SEASON_COUNT_FIELDS:
        if field in rule and not _is_whole(rule[field]):
            problems.append(Problem(where, f"{label} {field} '{rule[field]}' must be a whole number"))
    if "departure_times" in rule:
        times = rule["departure_times"]
        if not isinstance(times, list) or not all(isinstance(t, str) for t in times):
            problems.append(Problem(where, f"{label} departure_times must be a list of text"))

    # Format, order and name checks run only on values of the right type.
    for field in SEASON_DATE_FIELDS:
        if isinstance(rule.get(field), str) and not _is_iso_date(rule[field]):
            problems.append(Problem(where, f"{label} {field} '{rule[field]}' must be a real date as YYYY-MM-DD", OUR_STANDARD))
    if _is_iso_date(rule.get("season_start")) and _is_iso_date(rule.get("season_end")):
        if rule["season_start"] > rule["season_end"]:
            problems.append(Problem(where, f"{label} season ends before it starts", OUR_STANDARD))
    if _is_iso_date(rule.get("blocked_start")) and _is_iso_date(rule.get("blocked_end")):
        if rule["blocked_start"] > rule["blocked_end"]:
            problems.append(Problem(where, f"{label} blocked dates end before they start", OUR_STANDARD))
    for field in SEASON_TIME_FIELDS:
        if isinstance(rule.get(field), str) and not _is_clock_time(rule[field]):
            problems.append(Problem(where, f"{label} {field} '{rule[field]}' must be a time as HH:MM", OUR_STANDARD))
    times = rule.get("departure_times")
    for time_value in times if isinstance(times, list) else []:
        if isinstance(time_value, str) and not _is_clock_time(time_value):
            problems.append(Problem(where, f"{label} departure time '{time_value}' must be a time as HH:MM", OUR_STANDARD))
    days = rule.get("applicable_week_days")
    if isinstance(days, str):
        names = [d.strip() for d in days.split(",")]
        if any(d not in DAY_NAMES for d in names):
            problems.append(Problem(where, f"{label} days '{days}' must be comma-separated day names such as friday,saturday", OUR_STANDARD))
    return problems


def _check_locations(locations, where, label, acc, role_key) -> list[Problem]:
    if not isinstance(locations, list):
        return [Problem(where, f"{label} locations must be a list")]
    problems: list[Problem] = []
    for loc in locations:
        if not isinstance(loc, dict):
            problems.append(Problem(where, f"{label} has a location that is not an object"))
            continue
        if loc.get("role") not in acc[role_key]:
            problems.append(Problem(where, f"{label} location role '{loc.get('role')}' is not allowed. Use one of: {', '.join(acc[role_key])}"))
        problems += _check_location(loc, where, f"{label} location")
    return problems


# ---------------------------------------------------------------- files, listings, relationships

def _check_files(files, where) -> list[Problem]:
    problems: list[Problem] = []
    for item in files:
        if not isinstance(item, dict):
            problems.append(Problem(where, "a file must be an object"))
            continue
        label = f"Photo '{item.get('name', item.get('id'))}'"
        url = item.get("url")
        if not isinstance(url, str) or urlparse(url).scheme != "https" or not urlparse(url).netloc:
            problems.append(Problem(where, f"{label} link must be an https address"))
    return problems


def _check_listings(listings, where, acc, ids_by_type) -> list[Problem]:
    problems: list[Problem] = []
    for listing in listings:
        if not isinstance(listing, dict):
            problems.append(Problem(where, "a listing must be an object"))
            continue
        label = f"Listing '{listing.get('name', listing.get('id'))}'"
        if listing.get("category") not in acc["listing_category"]:
            problems.append(Problem(where, f"{label} category '{listing.get('category')}' is not allowed"))
        if listing.get("primary_category") not in acc["listing_primary_category"]:
            problems.append(Problem(where, f"{label} primary category '{listing.get('primary_category')}' is not allowed"))
        if listing.get("lifecycle_state") not in acc["listing_lifecycle_state"]:
            problems.append(Problem(where, f"{label} lifecycle state '{listing.get('lifecycle_state')}' is not allowed"))
        if not isinstance(listing.get("is_bookable"), bool):
            problems.append(Problem(where, f"{label} is_bookable must be true or false"))
        problems += _check_locations(listing.get("locations", []), where, label, acc, "listing_location_role")
        for rule_id in _list(listing, "rule_ids"):
            if rule_id not in ids_by_type["rule"]:
                problems.append(Problem(where, f"{label} lists rule '{rule_id}', which does not exist"))
        for slot in _list(listing, "composition"):
            for resource_id in (slot.get("resource_ids", []) if isinstance(slot, dict) else []):
                if resource_id not in ids_by_type["resource"]:
                    problems.append(Problem(where, f"{label} uses resource '{resource_id}', which does not exist"))
    return problems


_RELATIONSHIP_TARGET_KEYS = {"listing": "listing", "rule": "rule", "resource": "resource", "file": "file"}


def _check_relationships(relationships, where, acc, ids_by_type) -> list[Problem]:
    problems: list[Problem] = []
    allowed_pairs = set(acc["relationship_pairs"])
    for rel in relationships:
        if not isinstance(rel, dict):
            problems.append(Problem(where, "a relationship must be an object"))
            continue
        source_type, target_type = rel.get("source_type"), rel.get("target_type")
        pair = f"{source_type}>{target_type}"
        if pair not in allowed_pairs:
            problems.append(Problem(where, f"relationship {pair} is not an allowed pair. Allowed: {', '.join(sorted(allowed_pairs))}"))
            continue
        for side, rel_type, rel_id in (("source", source_type, rel.get("source_id")), ("target", target_type, rel.get("target_id"))):
            if rel_type == "amenity":
                continue  # amenities have no ids of their own in this file
            key = _RELATIONSHIP_TARGET_KEYS.get(rel_type)
            if key is None or rel_id not in ids_by_type[key]:
                problems.append(Problem(where, f"relationship {pair} points at {side} '{rel_id}', which does not exist in this workspace"))
    return problems


def linked_rules(listing: dict, relationships, rules) -> list[dict]:
    rules_by_id = {r.get("id"): r for r in rules if isinstance(r, dict)}
    return [
        rules_by_id[rel["target_id"]]
        for rel in relationships
        if isinstance(rel, dict) and rel.get("source_type") == "listing" and rel.get("target_type") == "rule"
        and rel.get("source_id") == listing.get("id") and rel.get("target_id") in rules_by_id
    ]


def lacks_cancellation(listing: dict, relationships, rules) -> bool:
    """True when no cancellation policy is linked to the listing."""
    return not any(r.get("type") == "policy" and r.get("subtype") == "cancellation"
                   for r in linked_rules(listing, relationships, rules))


def _check_bookable_listings(listings, relationships, rules, where) -> list[Problem]:
    problems: list[Problem] = []
    for listing in listings:
        if not isinstance(listing, dict) or listing.get("is_bookable") is not True:
            continue
        linked = linked_rules(listing, relationships, rules)
        label = f"Listing '{listing.get('name', listing.get('id'))}'"
        if not any(r.get("type") == "pricing" for r in linked):
            problems.append(Problem(where, f"{label} is bookable but has no price rule linked to it"))
        if lacks_cancellation(listing, relationships, rules):
            if listing.get("lifecycle_state") == "draft":
                problems.append(Problem(where, f"{label} is bookable and a draft with no cancellation policy yet. "
                                               "The importer accepts drafts without one: draft until a cancellation policy is added", OUR_STANDARD))
            else:
                problems.append(Problem(where, f"{label} is bookable but has no cancellation policy. The importer refuses a bookable listing without one"))
        if not any(r.get("type") == "policy" and r.get("subtype") == "access" for r in linked):
            problems.append(Problem(where, f"{label} is bookable but has no visible-to-guests policy linked to it", OUR_STANDARD))
    return problems


# ---------------------------------------------------------------- duplicate names

def _norm(name: str) -> str:
    return " ".join(name.split()).casefold()


def _duplicate_names(where: str, kind: str, names: list[Any]) -> list[Problem]:
    problems: list[Problem] = []
    first_seen: dict[str, str] = {}
    for name in names:
        if not isinstance(name, str) or not name.strip():
            continue
        key = _norm(name)
        if key in first_seen:
            problems.append(Problem(where, f"two {kind}s have the same name: '{first_seen[key]}' and '{name}'. Names are compared ignoring capitals and extra spaces"))
        else:
            first_seen[key] = name
    return problems


def _check_duplicate_names(resources, rules, listings, where, acc) -> list[Problem]:
    catalogue = {a["key"]: a for a in acc["amenities"]}
    owners = [r for r in resources if isinstance(r, dict)] + [space for _, space in _iter_spaces(resources)]
    problems = _duplicate_names(where, "resource", [o.get("name") for o in owners])
    problems += _duplicate_names(where, "rule", [r.get("name") for r in rules if isinstance(r, dict)])
    problems += _duplicate_names(where, "listing", [l.get("name") for l in listings if isinstance(l, dict)])
    for owner in owners:
        amenity_names = [catalogue[a["key"]]["name"] for a in owner.get("amenities", [])
                         if isinstance(a, dict) and a.get("key") in catalogue]
        seen: set[str] = set()
        for amenity_name in amenity_names:
            if _norm(amenity_name) in seen:
                problems.append(Problem(where, f"amenity '{amenity_name}' is listed more than once on '{owner.get('name')}'"))
            seen.add(_norm(amenity_name))
    return problems


# ---------------------------------------------------------------- helpers

def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _is_whole(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def _is_iso_date(value: Any) -> bool:
    if not isinstance(value, str) or not ISO_DATE.match(value):
        return False
    try:
        date.fromisoformat(value)
    except ValueError:
        return False
    return True


def _is_clock_time(value: Any) -> bool:
    return isinstance(value, str) and bool(CLOCK_TIME.match(value))


# ---------------------------------------------------------------- command line

def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("Usage: make check FILE=path/to/file.json")
        return 2
    problems = check_file(Path(argv[1]))
    refusals = [p for p in problems if p.severity == IMPORTER_REFUSES]
    standards = [p for p in problems if p.severity == OUR_STANDARD]
    if refusals:
        print(f"FAIL: the importer will refuse {len(refusals)} problem(s). {len(standards)} 'our standard' note(s):")
    elif standards:
        print(f"PASS: the importer will accept this file. {len(standards)} 'our standard' note(s):")
    else:
        print("PASS: the file meets every check.")
    for problem in refusals + standards:
        print(f"  - {problem}")
    return 1 if refusals else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
