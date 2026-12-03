"""Rebuild a seed-super file from the database.

This is the round trip: import a seed-super file, rebuild it, and the result must match
the original. The full export (with its checks and report) comes in a later step; this only
proves that nothing is lost on the way in and out.
"""

from __future__ import annotations

import json
import sqlite3
from typing import Any

from . import store


def rebuild_file(conn: sqlite3.Connection, import_id: int) -> dict[str, Any]:
    schema = conn.execute("SELECT schema_version FROM imports WHERE id = ?", (import_id,)).fetchone()
    if schema is None:
        raise ValueError(f"import {import_id} does not exist")
    workspace_ids = [row["id"] for row in conn.execute(
        "SELECT id FROM workspaces WHERE import_id = ? ORDER BY id", (import_id,))]
    return {
        "schema_version": schema["schema_version"],
        "workspaces": [_rebuild_workspace(conn, ws_id) for ws_id in workspace_ids],
    }


def _rebuild_workspace(conn: sqlite3.Connection, ws_id: int) -> dict[str, Any]:
    ws = store.get(conn, "workspaces", ws_id)
    out: dict[str, Any] = {"name": ws["name"]}
    location = _location(conn, "workspace", ws_id)
    if location is not None:
        out["location"] = location
    out["identities"] = [_identity(row) for row in _rows(conn, "identities", ws_id)]
    out["resources"] = _resources(conn, ws_id)
    out["rules"] = [_rule(conn, row) for row in _rows(conn, "rules", ws_id)]
    out["files"] = [_file(row) for row in _rows(conn, "files", ws_id)]
    out["listings"] = [_listing(conn, row) for row in _rows(conn, "listings", ws_id)]
    out["relationships"] = [_relationship(row) for row in _rows(conn, "relationships", ws_id)]
    return out


def _rows(conn: sqlite3.Connection, table: str, ws_id: int) -> list[dict[str, Any]]:
    extra = " AND drop_kind IS NULL" if table == "files" else ""
    return [dict(row) for row in conn.execute(
        f"SELECT * FROM {table} WHERE workspace_id = ?{extra} ORDER BY id", (ws_id,))]


def _without_empty(values: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in values.items() if value is not None}


def _location(conn: sqlite3.Connection, owner_type: str, owner_id: int, role_included: bool = False) -> dict[str, Any] | None:
    row = conn.execute(
        "SELECT * FROM locations WHERE owner_type = ? AND owner_id = ? ORDER BY id LIMIT 1",
        (owner_type, owner_id),
    ).fetchone()
    return _location_dict(row) if row else None


def _locations(conn: sqlite3.Connection, owner_type: str, owner_id: int) -> list[dict[str, Any]]:
    return [_location_dict(row) for row in conn.execute(
        "SELECT * FROM locations WHERE owner_type = ? AND owner_id = ? ORDER BY id", (owner_type, owner_id))]


def _location_dict(row: sqlite3.Row) -> dict[str, Any]:
    values = _without_empty({
        "address": row["address"],
        "city": row["city"],
        "country": row["country_text"],
        "country_code": row["country_code"],
        "latitude": row["latitude"],
        "longitude": row["longitude"],
        "role": row["role"],
    })
    return values


def _identity(row: dict[str, Any]) -> dict[str, Any]:
    grants = json.loads(row["grants_json"]) if row["grants_json"] is not None else [{"relation": row["relation"]}]
    # Phone numbers are not in the team's file shape, so they are not sent (the exporter lists them as left out).
    return _without_empty({
        "email": row["email"],
        "display_name": row["display_name"],
        "grants": grants,
    })


def with_relatives(rows: list[dict[str, Any]], keep: set[int]) -> list[dict[str, Any]]:
    """The rows in `keep`, plus everything inside them (rooms) and everything around them (a room's building)."""
    by_id = {row["id"]: row for row in rows}
    children: dict[int, list[int]] = {}
    for row in rows:
        if row["parent_id"] is not None:
            children.setdefault(row["parent_id"], []).append(row["id"])
    wanted: set[int] = set()
    for row_id in keep:
        current = row_id
        while current is not None and current in by_id and current not in wanted:
            wanted.add(current)
            current = by_id[current]["parent_id"]
    frontier = list(keep)
    while frontier:
        for child in children.get(frontier.pop(), []):
            if child not in wanted:
                wanted.add(child)
                frontier.append(child)
    return [row for row in rows if row["id"] in wanted]


def _resources(conn: sqlite3.Connection, ws_id: int, keep: set[int] | None = None) -> list[dict[str, Any]]:
    """Nested resources for a workspace. keep limits them to chosen resources (with their rooms and building)."""
    all_rows = _rows(conn, "resources", ws_id)
    if keep is not None:
        all_rows = with_relatives(all_rows, keep)
    by_row_id = {row["id"]: row for row in all_rows}
    children: dict[int, list[dict[str, Any]]] = {}
    for row in all_rows:
        if row["parent_id"] is not None:
            children.setdefault(row["parent_id"], []).append(row)

    def descendants(row_id: int) -> list[dict[str, Any]]:
        found: list[dict[str, Any]] = []
        for child in children.get(row_id, []):
            found.append(child)
            found.extend(descendants(child["id"]))
        return sorted(found, key=lambda r: r["id"])

    def to_dict(row: dict[str, Any], is_space: bool) -> dict[str, Any]:
        out = _without_empty({
            "id": row["external_id"],
            "name": row["name"],
            "type": row["type"],
            "kind": row["kind"],
            "subkind": row["subkind"],
            "capacity": row["capacity"],
            "description": row["description"],
            "attributes": json.loads(row["attributes_json"]) if row["attributes_json"] is not None else None,
        })
        if is_space:
            out["parent_id"] = by_row_id[row["parent_id"]]["external_id"]
        location = _location(conn, "resource", row["id"])
        if location is not None:
            out["location"] = location
        amenities = _amenities(conn, "resource_id", row["id"])
        if amenities:
            out["amenities"] = amenities
        return out

    top_level = [row for row in all_rows if row["parent_id"] is None]
    result = []
    for row in top_level:
        out = to_dict(row, is_space=False)
        spaces = [to_dict(space, is_space=True) for space in descendants(row["id"])]
        if spaces:
            out["spaces"] = spaces
        result.append(out)
    return result


def _amenities(conn: sqlite3.Connection, column: str, owner_id: int) -> list[dict[str, Any]]:
    rows = conn.execute(f"SELECT * FROM amenities WHERE {column} = ? AND key IS NOT NULL ORDER BY id", (owner_id,))
    return [_without_empty({
        "key": row["key"],
        "quantity": row["quantity"],
        "details": json.loads(row["details_json"]) if row["details_json"] is not None else None,
    }) for row in rows]


def _rule(conn: sqlite3.Connection, row: dict[str, Any]) -> dict[str, Any]:
    out = _without_empty({
        "id": row["external_id"],
        "name": row["name"],
        "type": row["type"],
        "subtype": row["subtype"],
        "description": row["description"],
        "value": row["value_text"],
        "currency": row["currency"],
        "frequency": row["frequency"],
        "season": row["season"],
        "season_start": row["season_start"],
        "season_end": row["season_end"],
        "min_days": row["min_days"],
        "max_days": row["max_days"],
        "applicable_week_days": row["applicable_week_days"],
        "check_in_time": row["check_in_time"],
        "check_out_time": row["check_out_time"],
        "departure_times": json.loads(row["departure_times_json"]) if row["departure_times_json"] is not None else None,
        "blocked_start": row["blocked_start"],
        "blocked_end": row["blocked_end"],
    })
    locations = _locations(conn, "rule", row["id"])
    if locations:
        out["locations"] = locations
    return out


def _file(row: dict[str, Any]) -> dict[str, Any]:
    return _without_empty({"id": row["external_id"], "name": row["name"], "url": row["url"]})


def _listing(conn: sqlite3.Connection, row: dict[str, Any]) -> dict[str, Any]:
    out = _without_empty({
        "id": row["external_id"],
        "name": row["name"],
        "category": row["category"],
        "primary_category": row["primary_category"],
        "description": row["description"],
        "booking_mode": row["booking_mode"],
        "is_bookable": _exported_bookable(row),
        "lifecycle_state": row["lifecycle_state"],
        "composition": json.loads(row["composition_json"]) if row["composition_json"] is not None else None,
        "rule_ids": json.loads(row["rule_ids_json"]) if row["rule_ids_json"] is not None else None,
    })
    out["locations"] = _locations(conn, "listing", row["id"])
    return out


def _exported_bookable(row: dict[str, Any]) -> bool | None:
    """The file's own value where the bookable flag was guessed; otherwise the value in use."""
    if row.get("is_bookable_guessed") and row.get("file_is_bookable") is not None:
        return bool(row["file_is_bookable"])
    return bool(row["is_bookable"]) if row["is_bookable"] is not None else None


def _relationship(row: dict[str, Any]) -> dict[str, Any]:
    return _without_empty({
        "source_id": row["source_external_id"],
        "source_type": row["source_type"],
        "target_id": row["target_external_id"],
        "target_type": row["target_type"],
        "role": row["role"],
    })
