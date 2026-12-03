"""Export listings as a seed-super file (SPEC section 11).

Choose by mode:
  ready       every listing marked ready (listings already exported are not ready any more)
  listings    the listing ids given
  workspaces  whole workspaces, given by workspace id

The file is checked against the team's rules before saving. If the importer would refuse anything,
nothing is saved, the refusal is logged, and the problems are returned.
"""

from __future__ import annotations

import json
import os
import sqlite3
import sys
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from . import clock, contract, db, rebuild, store
from .db import PROJECT_ROOT

EXPORTS_DIR = Path(os.environ["NSA_EXPORTS_DIR"]) if os.environ.get("NSA_EXPORTS_DIR") else PROJECT_ROOT / "exports"  # gitignored
MODES = ("ready", "listings", "workspaces")

PHOTO_REASON = "not linked to an exported listing or room (the importer takes photos only on those)"
PHOTO_NOT_ALLOWED_REASON = "not marked allowed for launch (only allowed photos are exported)"
RULE_REASON = "not linked to any exported listing"
RESOURCE_REASON = "not linked to any exported listing"
NOT_CHOSEN_REASON = "not in the chosen set"
LINK_REASON = "one end of the link is not in this export"
COUNTRY_REASON = "the file takes a 2-letter country code only, and this location has no code"
UNSENT_DETAIL_REASON = "not on the team's list, so the importer would refuse it; the source sentence stays in the database"
DATED_CANCELLATION_REASON = ("kept in the tool and shown on the calendar; not sent until Tony confirms "
                             "the importer can carry cancellation policies for certain dates")
PHONE_REASON = "the team's file has no phone field, so phone numbers stay in the database and are not sent"
UNSENT_ATTRIBUTE_REASON = "not on the team's list, so the importer would refuse it; the source value stays in the database"
EXTRA_LOCATION_REASON = "the file takes one location per business, villa, car or boat; the others stay in the database"
AMENITY_REASON = "old-format amenity name with no key from the accepted list (SPEC section 15, question 7)"


class ExportRefused(Exception):
    """The importer would refuse the export. Nothing is saved; the problems are listed."""

    def __init__(self, problems: list[contract.Problem]) -> None:
        self.problems = problems
        super().__init__(f"the importer would refuse {len(problems)} thing(s) in this export")


@dataclass
class Selection:
    workspace_listings: dict[int, list[int]]  # workspace row id -> chosen listing row ids
    whole_workspaces: bool


def select(conn: sqlite3.Connection, mode: str, ids: list[int]) -> Selection:
    if mode not in MODES:
        raise ValueError(f"unknown mode '{mode}'. Use one of: {', '.join(MODES)}")
    if mode == "workspaces":
        if not ids:
            raise ValueError("choose at least one workspace")
        chosen: dict[int, list[int]] = {}
        for ws_id in sorted(set(ids)):
            if conn.execute("SELECT 1 FROM workspaces WHERE id = ?", (ws_id,)).fetchone() is None:
                raise ValueError(f"there is no workspace {ws_id}")
            chosen[ws_id] = [r["id"] for r in conn.execute(
                "SELECT id FROM listings WHERE workspace_id = ? ORDER BY id", (ws_id,))]
        return Selection(chosen, whole_workspaces=True)
    if mode == "ready":
        rows = conn.execute("SELECT id, workspace_id FROM listings WHERE status = 'ready' ORDER BY id").fetchall()
    else:
        if not ids:
            raise ValueError("choose at least one listing")
        unique = sorted(set(ids))
        rows = conn.execute(
            f"SELECT id, workspace_id FROM listings WHERE id IN ({','.join('?' * len(unique))}) ORDER BY id",
            unique).fetchall()
        if len(rows) != len(unique):
            raise ValueError("one or more of those listings does not exist")
    chosen = {}
    for row in rows:
        chosen.setdefault(row["workspace_id"], []).append(row["id"])
    return Selection(chosen, whole_workspaces=False)


def build_export(conn: sqlite3.Connection, mode: str, ids: list[int]) -> tuple[dict[str, Any], dict[str, Any], list[int]]:
    """Build the file and the export report. Nothing is saved. Returns (file, report, exported listing ids)."""
    selection = select(conn, mode, ids)
    if not selection.workspace_listings:
        raise ValueError("nothing to export: no listing matches the choice")
    schema_versions = {r["schema_version"] for r in conn.execute(
        "SELECT DISTINCT i.schema_version FROM workspaces w JOIN imports i ON i.id = w.import_id "
        f"WHERE w.id IN ({','.join('?' * len(selection.workspace_listings))})",
        list(selection.workspace_listings))}
    if len(schema_versions) != 1:
        raise ValueError("the chosen workspaces come from imports with different schema versions")

    data: dict[str, Any] = {"schema_version": schema_versions.pop(), "workspaces": []}
    counts = {"workspaces": 0, "listings": 0, "resources": 0, "rules": 0, "photos": 0,
              "amenities": 0, "identities": 0, "relationships": 0}
    left_out: list[tuple[str, int, str]] = []
    adjusted: list[dict[str, str]] = []
    exported_listing_ids: list[int] = []
    drafts: list[str] = []
    for ws_id, chosen_ids in sorted(selection.workspace_listings.items()):
        out, leftovers, listing_ids, names, renamed = _export_workspace(conn, ws_id, chosen_ids, selection.whole_workspaces)
        for item in renamed:
            adjusted.append({"workspace": out["name"], **item})
        data["workspaces"].append(out)
        exported_listing_ids += listing_ids
        left_out += leftovers
        drafts += [f"{out['name']}: {name}" for name in names]
        counts["workspaces"] += 1
        counts["listings"] += len(out["listings"])
        counts["resources"] += _count_resources(out["resources"])
        counts["amenities"] += _count_amenities(out["resources"]) + sum(len(l.get("amenities", [])) for l in out["listings"])
        counts["rules"] += len(out["rules"])
        counts["photos"] += len(out["files"])
        counts["identities"] += len(out["identities"])
        counts["relationships"] += len(out["relationships"])
    totals: dict[tuple[str, str], int] = {}
    for what, count, reason in left_out:
        totals[(what, reason)] = totals.get((what, reason), 0) + count
    report = {"mode": mode, "counts": counts, "drafts": drafts, "adjusted": adjusted,
              "left_out": [{"what": what, "count": count, "reason": reason}
                           for (what, reason), count in totals.items() if count]}
    return data, report, exported_listing_ids


def _export_workspace(conn: sqlite3.Connection, ws_id: int, chosen_ids: list[int], whole: bool):
    """Returns the workspace in file shape, what was left out, the exported listing row ids,
    the names of bookable listings sent as drafts, and the rules renamed to be unique."""
    ws = store.get(conn, "workspaces", ws_id)
    out: dict[str, Any] = {"name": ws["name"]}
    location = rebuild._location(conn, "workspace", ws_id)
    if location is not None:
        out["location"] = location
    identity_rows = rebuild._rows(conn, "identities", ws_id)
    out["identities"] = [rebuild._identity(row) for row in identity_rows]
    leftovers: list[tuple[str, int, str]] = []
    phones = sum(1 for row in identity_rows if row["phone"])
    if phones:
        leftovers.append(("phone numbers on people", phones, PHONE_REASON))

    all_listings = rebuild._rows(conn, "listings", ws_id)
    relationships = rebuild._rows(conn, "relationships", ws_id)
    all_rules = rebuild._rows(conn, "rules", ws_id)
    all_resources = rebuild._rows(conn, "resources", ws_id)
    all_files = rebuild._rows(conn, "files", ws_id)

    if whole:
        listing_rows = all_listings
        rule_rows = all_rules
        resource_rows = all_resources
    else:
        chosen = set(chosen_ids)
        listing_rows = [row for row in all_listings if row["id"] in chosen]
        leftovers.append(("listings not chosen", len(all_listings) - len(listing_rows), NOT_CHOSEN_REASON))
        listing_ext = {row["external_id"] for row in listing_rows}
        linked = [r for r in relationships if r["source_type"] == "listing" and r["source_external_id"] in listing_ext]
        rule_ext = {r["target_external_id"] for r in linked if r["target_type"] == "rule"}
        resource_ext = {r["target_external_id"] for r in linked if r["target_type"] == "resource"}
        rule_rows = [r for r in all_rules if r["external_id"] in rule_ext]
        direct = {r["id"] for r in all_resources if r["external_id"] in resource_ext}
        # A room comes with its building; the building comes with its rooms.
        resource_rows = rebuild.with_relatives(all_resources, direct) if direct else []
        leftovers.append(("rules not linked to the chosen listings", len(all_rules) - len(rule_rows), RULE_REASON))
        leftovers.append(("resources not linked to the chosen listings", len(all_resources) - len(resource_rows), RESOURCE_REASON))

    dated = [r for r in rule_rows if r["type"] == "policy" and r["subtype"] == "cancellation"
             and (r["season_start"] or r["season_end"])]
    if dated:
        rule_rows = [r for r in rule_rows if r not in dated]
        leftovers.append(("date-specific cancellation policies", len(dated), DATED_CANCELLATION_REASON))
    keys = ({("listing", r["external_id"]) for r in listing_rows}
            | {("rule", r["external_id"]) for r in rule_rows}
            | {("resource", r["external_id"]) for r in resource_rows})
    linked_files = {r["source_external_id"] for r in relationships
                    if r["source_type"] == "file" and (r["target_type"], r["target_external_id"]) in keys}
    allowed_files = {f["external_id"] for f in all_files if f["permission"] == "allowed"}
    linked_not_allowed = [f for f in all_files if f["external_id"] in linked_files
                          and f["external_id"] not in allowed_files]
    kept_files = [f for f in all_files if f["external_id"] in linked_files and f["external_id"] in allowed_files]
    # The cover of each exported listing goes first; the rest keep their order.
    covers = {r["source_external_id"] for r in relationships
              if r["source_type"] == "file" and r["role"] == "cover" and r["target_type"] == "listing"
              and r["target_external_id"] in {row["external_id"] for row in listing_rows}}
    kept_files.sort(key=lambda f: f["external_id"] not in covers)
    leftovers.append(("photos", len(all_files) - len(kept_files) - len(linked_not_allowed), PHOTO_REASON))
    leftovers.append(("photos not allowed for launch", len(linked_not_allowed), PHOTO_NOT_ALLOWED_REASON))
    keys |= {("file", f["external_id"]) for f in kept_files}
    kept_relationships = [r for r in relationships
                          if (r["source_type"], r["source_external_id"]) in keys
                          and (r["target_type"], r["target_external_id"]) in keys]
    leftovers.append(("links with one end left out", len(relationships) - len(kept_relationships), LINK_REASON))

    out["resources"] = rebuild._resources(conn, ws_id, None if whole else {r["id"] for r in resource_rows})
    out["rules"] = [rebuild._rule(conn, row) for row in rule_rows]
    out["files"] = [rebuild._file(row) for row in kept_files]
    out["listings"] = [rebuild._listing(conn, row) for row in listing_rows]
    # The cover is a local marker: the platform gets the photo first, not a role.
    out["relationships"] = [rebuild._relationship({**row, "role": None} if row["role"] == "cover" else row)
                            for row in kept_relationships]

    # The file takes one location for the business and one for each villa, car or boat. Any others stay in the database.
    extra = sum(max(0, _count_locations(conn, "resource", r["id"]) - 1) for r in resource_rows)
    extra += max(0, _count_locations(conn, "workspace", ws_id) - 1)
    leftovers.append(("extra locations on a business, villa, car or boat", extra, EXTRA_LOCATION_REASON))
    no_key = _amenities_without_key(conn, [r["id"] for r in resource_rows], [r["id"] for r in listing_rows])
    leftovers.append(("amenities with no key", no_key, AMENITY_REASON))
    country_names = _strip_country_names(out)
    leftovers.append(("locations with a country name but no 2-letter code", country_names, COUNTRY_REASON))
    details, attributes = _strip_unsent(out["resources"])
    leftovers.append(("amenity details named 'from_description'", details, UNSENT_DETAIL_REASON))
    leftovers.append(("attribute 'bedroom_records'", attributes, UNSENT_ATTRIBUTE_REASON))
    time_changes = _convert_times(out["rules"])
    renamed = _make_rule_names_unique(out["rules"])
    drafts = _mark_drafts(out)
    return out, leftovers, [row["id"] for row in listing_rows], drafts, renamed + time_changes


def _mark_drafts(out: dict[str, Any]) -> list[str]:
    """A bookable listing with no cancellation policy is sent as a draft. Its policy is never invented."""
    names = []
    for listing in out["listings"]:
        if listing.get("is_bookable") is True and contract.lacks_cancellation(
                listing, out["relationships"], out["rules"]):
            listing["lifecycle_state"] = "draft"
            names.append(listing.get("name"))
    return names


def _count_locations(conn: sqlite3.Connection, owner_type: str, owner_id: int) -> int:
    return conn.execute("SELECT COUNT(*) FROM locations WHERE owner_type = ? AND owner_id = ?",
                        (owner_type, owner_id)).fetchone()[0]


def _convert_times(rules: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Check-in and check-out times in 24-hour form. Times that cannot be read are left as they are."""
    changes = []
    for rule in rules:
        for key in ("check_in_time", "check_out_time"):
            original = rule.get(key)
            value, status = clock.to_24h(original)
            if status == clock.CONVERTED:
                rule[key] = value
                changes.append({"kind": "time", "was": f"{rule['name']}: {key.replace('_', ' ')} {original}",
                                "now": f"{rule['name']}: {key.replace('_', ' ')} {value}"})
    return changes


def _cancellation_refusals(conn: sqlite3.Connection, listing_row_ids: list[int]) -> list[contract.Problem]:
    """A listing must have exactly one cancellation policy. More than one is refused, never numbered."""
    if not listing_row_ids:
        return []
    marks = ",".join("?" * len(listing_row_ids))
    rows = conn.execute(
        f"SELECT l.name, l.workspace_id, COUNT(DISTINCT ru.id) AS n FROM relationships r "
        f"JOIN listings l ON l.workspace_id = r.workspace_id AND l.external_id = r.source_external_id "
        f"JOIN rules ru ON ru.workspace_id = r.workspace_id AND ru.external_id = r.target_external_id "
        f"WHERE r.source_type = 'listing' AND r.target_type = 'rule' AND ru.subtype = 'cancellation' "
        f"AND ru.season_start IS NULL AND ru.season_end IS NULL AND l.id IN ({marks}) GROUP BY l.id HAVING n > 1 ORDER BY l.name",
        listing_row_ids).fetchall()
    return [contract.Problem(
        where=f"Listing '{row['name']}'",
        reason=f"{row['n']} cancellation policies: choose one. Unlink the ones that do not apply, then export again")
        for row in rows]


def _make_rule_names_unique(rules: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The importer refuses two rules with the same name in one workspace (capitals and spaces ignored).
    Rules with the same name but different terms get a number in the export only; the database name stays.
    Returns one entry per rule renamed."""
    taken = {" ".join(str(r.get("name", "")).lower().split()) for r in rules}
    seen: set[str] = set()
    renamed: list[dict[str, Any]] = []
    for rule in rules:
        if rule.get("subtype") == "cancellation":
            continue  # never numbered: a listing with two cancellation policies is refused instead
        key = " ".join(str(rule.get("name", "")).lower().split())
        if key not in seen:
            seen.add(key)
            continue
        number = 2
        while " ".join(f"{rule['name']} ({number})".lower().split()) in taken:
            number += 1
        new_name = f"{rule['name']} ({number})"
        taken.add(" ".join(new_name.lower().split()))
        renamed.append({"kind": "name", "was": rule["name"], "now": new_name})
        rule["name"] = new_name
    return renamed


def _strip_unsent(resources: list[dict[str, Any]]) -> tuple[int, int]:
    """Remove the fields the importer would refuse (the source copy stays in the database).
    Names inside 'attributes' and amenity 'details' are kept: the importer does not check them.
    Returns how many amenity details and bedroom_records attributes were removed."""
    details = attributes = 0
    for resource in resources:
        attrs = resource.get("attributes")
        if isinstance(attrs, dict) and "bedroom_records" in attrs:
            del attrs["bedroom_records"]
            attributes += 1
        if isinstance(attrs, dict) and not attrs:
            del resource["attributes"]
        for amenity in resource.get("amenities", []):
            det = amenity.get("details")
            if isinstance(det, dict) and "from_description" in det:
                del det["from_description"]
                details += 1
                if not det:
                    del amenity["details"]
        sub_details, sub_attributes = _strip_unsent(resource.get("spaces", []))
        details += sub_details
        attributes += sub_attributes
    return details, attributes


def _amenities_without_key(conn: sqlite3.Connection, resource_ids: list[int], listing_ids: list[int]) -> int:
    total = 0
    for column, ids in (("resource_id", resource_ids), ("listing_id", listing_ids)):
        if ids:
            total += conn.execute(
                f"SELECT COUNT(*) FROM amenities WHERE key IS NULL AND {column} IN ({','.join('?' * len(ids))})",
                ids).fetchone()[0]
    return total


def _strip_country_names(node: Any) -> int:
    """The file has country_code only. Drop country names; count those that had no code to fall back on."""
    count = 0
    if isinstance(node, dict):
        if "country" in node:
            node.pop("country")
            if "country_code" not in node:
                count += 1
        for value in node.values():
            count += _strip_country_names(value)
    elif isinstance(node, list):
        for value in node:
            count += _strip_country_names(value)
    return count


def _count_resources(resources: list[dict[str, Any]]) -> int:
    return sum(1 + _count_resources(r.get("spaces", [])) for r in resources)


def _count_amenities(resources: list[dict[str, Any]]) -> int:
    return sum(len(r.get("amenities", [])) + _count_amenities(r.get("spaces", [])) for r in resources)


def check(data: dict[str, Any]) -> list[contract.Problem]:
    return contract.check_export(data, contract.load_accepted())


def save_export(conn: sqlite3.Connection, mode: str, ids: list[int], directory: Path | None = None) -> dict[str, Any]:
    """Build, check, save the file and its report, mark the listings exported, and log one line."""
    data, report, listing_row_ids = build_export(conn, mode, ids)
    problems = check(data)
    refused = [p for p in problems if p.severity == contract.IMPORTER_REFUSES]
    refused += _cancellation_refusals(conn, listing_row_ids)
    time_changes = [item for item in report.get("adjusted", []) if item.get("kind") == "time"]
    if time_changes:
        _log(conn, f"export: {len(time_changes)} check-in or check-out time(s) changed to 24-hour", is_error=False)
    unreadable = sum(1 for w in data["workspaces"] for r in w["rules"] for k in ("check_in_time", "check_out_time")
                     if r.get(k) is not None and clock.to_24h(r.get(k))[1] == clock.UNREADABLE)
    if unreadable:
        _log(conn, f"export: {unreadable} check-in or check-out time(s) cannot be read; left as they are", is_error=True)
    if refused:
        _log(conn, f"export refused: the importer would refuse {len(refused)} thing(s); nothing saved",
             is_error=True)
        raise ExportRefused(refused)

    folder = directory or EXPORTS_DIR
    folder.mkdir(parents=True, exist_ok=True)
    name = "export-" + datetime.now().strftime("%Y-%m-%d-%H%M%S")
    number = 2
    base = name
    while (folder / f"{name}.json").exists():
        name = f"{base}-{number}"
        number += 1
    file_path = folder / f"{name}.json"
    report_path = folder / f"{name}-report.txt"
    file_path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    report_text = format_report(report, problems, file_path.name)
    report_path.write_text(report_text + "\n", encoding="utf-8")

    with store._tx(conn):
        conn.executemany("UPDATE listings SET status = 'exported' WHERE id = ?", [(i,) for i in listing_row_ids])
        store.insert(conn, "activity_log", {
            "created_local": store.local_now(), "created_utc": store.utc_now(), "action": "export",
            "file_name": file_path.name,
            "message": f"exported {len(listing_row_ids)} listings in {report['counts']['workspaces']} workspaces "
                       f"to {file_path.name}; {len(problems)} checker note(s)",
        })
    return {"file": str(file_path), "report_file": str(report_path), "listings_marked": len(listing_row_ids),
            "counts": report["counts"], "drafts": report["drafts"], "left_out": report["left_out"],
            "adjusted": report["adjusted"], "notes": [str(p) for p in problems], "report": report_text}


def _log(conn: sqlite3.Connection, message: str, is_error: bool) -> None:
    store.insert(conn, "activity_log", {
        "created_local": store.local_now(), "created_utc": store.utc_now(), "action": "export",
        "message": message, "is_error": 1 if is_error else 0,
    })
    conn.commit()


def format_report(report: dict[str, Any], problems: list[contract.Problem], file_name: str) -> str:
    counts = report["counts"]
    lines = [f"Export report for {file_name}", "",
             f"Workspaces: {counts['workspaces']}",
             f"Listings: {counts['listings']}",
             f"Resources (rooms and spaces included): {counts['resources']}",
             f"Rules: {counts['rules']}",
             f"Photos: {counts['photos']}",
             f"Amenities: {counts['amenities']}",
             f"Identities: {counts['identities']}",
             f"Links (relationship rows): {counts['relationships']}", "",
             "Left out, and why:"]
    left = [item for item in report["left_out"]]
    lines += [f"  {item['count']} {item['what']}: {item['reason']}" for item in left] or ["  nothing"]
    lines += ["", "Changed so the importer accepts it (the database keeps the original):"]
    lines += [f"  {item['workspace']}: '{item['was']}' is sent as '{item['now']}'" for item in report.get("adjusted", [])] or ["  nothing"]
    notes = [p for p in problems if p.severity != contract.IMPORTER_REFUSES]
    lines += ["", f"Exported as draft until a cancellation policy is added ({len(report.get('drafts', []))}):"]
    lines += [f"  {name}" for name in report.get("drafts", [])] or ["  none"]
    lines += ["", "Checker notes (our standard, not refusals):"]
    lines += [f"  {p.where}: {p.reason}" for p in notes] or ["  none"]
    return "\n".join(lines)


def main(argv: list[str]) -> int:
    """python -m app.exporter MODE [ids...]   (make export MODE=ready | MODE=listings IDS=1,2)"""
    if len(argv) < 2 or argv[1] not in MODES:
        print(f"usage: app.exporter {'|'.join(MODES)} [ids]", file=sys.stderr)
        return 2
    ids = [int(x) for x in argv[2:] if x.isdigit()]
    conn = db.connect()
    try:
        result = save_export(conn, argv[1], ids)
    except ExportRefused as error:
        print("NOT SAVED: the importer would refuse this export:")
        for problem in error.problems:
            print(f"  {problem}")
        return 1
    except ValueError as error:
        print(f"NOT SAVED: {error}", file=sys.stderr)
        return 2
    finally:
        conn.close()
    print(result["report"])
    print(f"\nSaved: {result['file']}\nReport: {result['report_file']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
