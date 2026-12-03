"""Season dates read from rate names, as suggestions.

A rate name such as "Villa Kalorama – Low Season Rates: May 1 -Nov 18th $6,720/week" gives a start and an end.
Nothing is saved until a person accepts it. An accepted batch is one bulk action, so it can be undone in one step.
A date that is not in the name is never guessed: a name with no full range gives no suggestion.
"""

from __future__ import annotations

import json
import re
import sqlite3
from datetime import date
from typing import Any

from . import scoring, store

# The coming season runs from November 2026 to November 2027. A month from November to December falls in
# 2026; a month from January to October falls in 2027.
SEASON_START_YEAR = 2026
KIND = "season_dates"

MONTHS = {"jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6, "jul": 7, "aug": 8, "sep": 9,
          "oct": 10, "nov": 11, "dec": 12}
_MONTH = (r"(?:january|february|march|april|may|june|july|august|september|october|november|december"
          r"|jan|feb|mar|apr|jun|jul|aug|sept|sep|oct|nov|dec)")
# "May 1 - Nov 18th", "Nov. 27 To April 30th", "Nov. 19th to 26th" (the end month then is the start month).
RANGE = re.compile(
    rf"\b(?P<m1>{_MONTH})\.?\s*(?P<d1>\d{{1,2}})(?:st|nd|rd|th)?\b"
    rf"(?:\s*(?:-|–|—|\bto\b)\s*(?:(?P<m2>{_MONTH})\.?\s*)?(?P<d2>\d{{1,2}})(?:st|nd|rd|th)?\b)",
    re.IGNORECASE)


def parse(name: str | None) -> dict[str, str] | None:
    """The start and end the name gives, or None when the name has no full date range."""
    match = RANGE.search(name or "")
    if match is None:
        return None
    start_month = MONTHS[match.group("m1").lower()[:3]]
    end_month = MONTHS[match.group("m2").lower()[:3]] if match.group("m2") else start_month
    start_year = SEASON_START_YEAR if start_month >= 11 else SEASON_START_YEAR + 1
    end_year = start_year if end_month >= start_month else start_year + 1
    try:
        start = date(start_year, start_month, int(match.group("d1")))
        end = date(end_year, end_month, int(match.group("d2")))
    except ValueError:
        return None
    if end < start:
        return None
    return {"start": start.isoformat(), "end": end.isoformat()}


def suggestions(conn: sqlite3.Connection, workspace_id: int) -> list[dict[str, Any]]:
    """Undated pricing rules whose name gives a date range, with the first listing that uses each one."""
    rows = conn.execute(
        "SELECT ru.id AS rule_id, ru.name AS rule_name, ru.external_id, l.id AS listing_id, l.name AS listing_name "
        "FROM rules ru JOIN relationships r ON r.workspace_id = ru.workspace_id "
        "AND r.target_type = 'rule' AND r.target_external_id = ru.external_id "
        "AND r.source_type = 'listing' JOIN listings l ON l.workspace_id = r.workspace_id "
        "AND l.external_id = r.source_external_id "
        "WHERE ru.workspace_id = ? AND ru.type = 'pricing' AND ru.season_start IS NULL AND ru.season_end IS NULL "
        "ORDER BY l.id, ru.id", (workspace_id,)).fetchall()
    out: list[dict[str, Any]] = []
    seen: set[int] = set()
    for row in rows:
        if row["rule_id"] in seen:
            continue
        parsed = parse(row["rule_name"])
        if parsed is None:
            continue
        seen.add(row["rule_id"])
        out.append({"rule_id": row["rule_id"], "listing_id": row["listing_id"], "listing_name": row["listing_name"],
                    "rule_name": row["rule_name"], "start": parsed["start"], "end": parsed["end"]})
    return out


def accept(conn: sqlite3.Connection, workspace_id: int, rule_ids: list[int]) -> dict[str, Any]:
    """Save the dates from the names of the chosen rules. Only empty dates are filled; nothing else changes.

    The dates are read again from the name here, so what is saved is exactly what the name says.
    """
    wanted = {s["rule_id"]: s for s in suggestions(conn, workspace_id)}
    applied: list[dict[str, Any]] = []
    skipped: list[str] = []
    now = store.utc_now()
    for rule_id in dict.fromkeys(rule_ids):
        item = wanted.get(rule_id)
        if item is None:
            skipped.append(f"rule {rule_id}: no date range in its name, or it already has dates")
            continue
        applied.append(item)
    if not applied:
        return {"action_id": None, "rules": 0, "listings": 0, "skipped": skipped}
    listings = {item["listing_id"] for item in applied}
    with store._tx(conn):
        for item in applied:
            conn.execute(
                "UPDATE rules SET season_start = ?, season_end = ?, updated_utc = ? "
                "WHERE id = ? AND season_start IS NULL AND season_end IS NULL",
                (item["start"], item["end"], now, item["rule_id"]))
        action_id = store.insert(conn, "bulk_actions", {
            "kind": KIND, "import_id": None, "source_id": None, "created_utc": now,
            "listing_count": len(listings), "workspace_count": 1,
            "made_json": json.dumps({"workspace_id": workspace_id, "items": [
                {"rule_id": i["rule_id"], "start": i["start"], "end": i["end"]} for i in applied]})})
        store.insert(conn, "activity_log", {
            "created_local": store.local_now(), "created_utc": now, "action": "season dates accepted",
            "record": KIND,
            "message": f"bulk action {action_id}: season dates from rate names saved for {len(applied)} rates "
                       f"on {len(listings)} listings"})
    scoring.refresh_workspace(conn, workspace_id)
    return {"action_id": action_id, "rules": len(applied), "listings": len(listings), "skipped": skipped}


def undo(conn: sqlite3.Connection, action_id: int, made: dict[str, Any]) -> dict[str, int]:
    """Clear the dates this action filled, where they are still the dates it filled."""
    now = store.utc_now()
    with store._tx(conn):
        restored = 0
        for item in made["items"]:
            restored += conn.execute(
                "UPDATE rules SET season_start = NULL, season_end = NULL, updated_utc = ? "
                "WHERE id = ? AND season_start = ? AND season_end = ?",
                (now, item["rule_id"], item["start"], item["end"])).rowcount
        conn.execute("UPDATE bulk_actions SET undone_utc = ? WHERE id = ?", (now, action_id))
        store.insert(conn, "activity_log", {
            "created_local": store.local_now(), "created_utc": now, "action": "bulk action undone",
            "record": KIND,
            "message": f"bulk action {action_id} undone: season dates cleared on {restored} rates"})
    scoring.refresh_workspace(conn, made["workspace_id"])
    return {"dates_cleared": restored}
