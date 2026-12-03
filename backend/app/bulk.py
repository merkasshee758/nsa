"""Bulk actions: one change to many listings, logged once and undoable as a whole.

The first bulk action adds Jouvae's standard public access policy to every listing in an import that
has no access policy, and links it. A listing that already has an access policy is never touched.
"""

from __future__ import annotations

import json
import sqlite3
import sys
from typing import Any

from . import season_dates, db, scoring, store

STANDARD_ACCESS_ID = "jvp_standard_public_access"
STANDARD_ACCESS_RULE = {
    "name": "Public listing",
    "type": "policy",
    "subtype": "access",
    "value_text": "public",
    "description": "Anyone can view and request to book",
}
STANDARD_ACCESS_SOURCE_LABEL = "standard access policy"
STANDARD_ACCESS_LABEL_TEXT = "standard access policy"
KIND = "standard_access_policy"
VILLA_KIND = "mark_villa"
VILLA_WORD = "villa"


class BulkError(Exception):
    """A bulk action cannot be done or undone. The message says why."""


def _listings_without_access(conn: sqlite3.Connection, import_id: int) -> list[sqlite3.Row]:
    return conn.execute(
        """
        SELECT l.id, l.external_id, l.workspace_id FROM listings l
        JOIN workspaces w ON w.id = l.workspace_id
        WHERE w.import_id = ?
          AND NOT EXISTS (
              SELECT 1 FROM relationships r
              JOIN rules ru ON ru.workspace_id = r.workspace_id AND ru.external_id = r.target_external_id
              WHERE r.workspace_id = l.workspace_id AND r.source_type = 'listing'
                AND r.source_external_id = l.external_id AND r.target_type = 'rule'
                AND (ru.subtype = 'access' OR (ru.type = 'policy' AND ru.name = 'Public listing'
                                               AND (ru.value_text IS NULL OR ru.value_text = 'public'))))
        ORDER BY l.workspace_id, l.id
        """,
        (import_id,),
    ).fetchall()


def apply_standard_access(conn: sqlite3.Connection, import_id: int) -> dict[str, Any]:
    """Add the standard access policy to every listing in the import that has none. One action, one log line."""
    if conn.execute("SELECT 1 FROM imports WHERE id = ?", (import_id,)).fetchone() is None:
        raise BulkError(f"there is no import {import_id}")
    listings = _listings_without_access(conn, import_id)
    if not listings:
        return {"action_id": None, "listings": 0, "workspaces": 0}

    by_workspace: dict[int, list[sqlite3.Row]] = {}
    for row in listings:
        by_workspace.setdefault(row["workspace_id"], []).append(row)
    now = store.utc_now()
    made: dict[str, list[int]] = {"rules": [], "relationships": []}
    with store._tx(conn):
        source_id = store.insert(conn, "sources", {
            "kind": "bulk", "label": STANDARD_ACCESS_SOURCE_LABEL, "created_utc": now,
        })
        with store.score_batch(conn):
            for workspace_id, rows in by_workspace.items():
                # A workspace that already has a "Public listing" policy gets links to it, never a second copy.
                existing = conn.execute(
                    "SELECT external_id FROM rules WHERE workspace_id = ? AND type = 'policy' "
                    "AND name = 'Public listing' AND (value_text IS NULL OR value_text = 'public') "
                    "ORDER BY id LIMIT 1",
                    (workspace_id,)).fetchone()
                if existing is None:
                    target = STANDARD_ACCESS_ID
                    made["rules"].append(store.insert(conn, "rules", {
                        "workspace_id": workspace_id, "external_id": STANDARD_ACCESS_ID,
                        "created_utc": now, "updated_utc": now, **STANDARD_ACCESS_RULE,
                    }, source_kind="bulk", source_id=source_id))
                else:
                    target = existing["external_id"]
                for row in rows:
                    made["relationships"].append(store.insert(conn, "relationships", {
                        "workspace_id": workspace_id, "source_type": "listing",
                        "source_external_id": row["external_id"], "target_type": "rule",
                        "target_external_id": target,
                    }, source_kind="bulk", source_id=source_id))
        action_id = store.insert(conn, "bulk_actions", {
            "kind": KIND, "import_id": import_id, "source_id": source_id, "created_utc": now,
            "listing_count": len(listings), "workspace_count": len(by_workspace),
            "made_json": json.dumps(made),
        })
        _log(conn, f"bulk action {action_id}: {STANDARD_ACCESS_LABEL_TEXT} added to "
                   f"{len(listings)} listings in {len(by_workspace)} workspaces")
    return {"action_id": action_id, "listings": len(listings), "workspaces": len(by_workspace)}


def undo_bulk(conn: sqlite3.Connection, action_id: int) -> dict[str, int]:
    """Remove everything one bulk action created. Refused if a person has edited any of it."""
    action = conn.execute("SELECT * FROM bulk_actions WHERE id = ?", (action_id,)).fetchone()
    if action is None:
        raise BulkError(f"there is no bulk action {action_id}")
    if action["undone_utc"]:
        raise BulkError(f"bulk action {action_id} was already undone")
    if action["kind"] == "photos_allowed":
        return _undo_photos(conn, action_id, json.loads(action["made_json"])["files"])
    if action["kind"] == VILLA_KIND:
        return _undo_villas(conn, action_id, json.loads(action["made_json"]))
    if action["kind"] == season_dates.KIND:
        return season_dates.undo(conn, action_id, json.loads(action["made_json"]))
    made = json.loads(action["made_json"])
    rule_ids, relationship_ids = made["rules"], made["relationships"]

    rule_marks = ",".join("?" * len(rule_ids)) or "NULL"
    rel_marks = ",".join("?" * len(relationship_ids)) or "NULL"
    edited = conn.execute(
        f"SELECT COUNT(*) FROM field_sources WHERE (edited_by_hand = 1 OR approved_by_hand = 1) AND ("
        f"(table_name = 'rules' AND row_id IN ({rule_marks})) OR "
        f"(table_name = 'relationships' AND row_id IN ({rel_marks})))",
        [*rule_ids, *relationship_ids],
    ).fetchone()[0]
    if edited:
        raise BulkError("someone has edited or approved part of this action by hand, so it cannot be undone as one step")

    workspace_ids = {r["workspace_id"] for r in conn.execute(
        f"SELECT DISTINCT workspace_id FROM rules WHERE id IN ({rule_marks})", rule_ids)}
    now = store.utc_now()
    with store._tx(conn):
        conn.execute(f"DELETE FROM field_sources WHERE table_name = 'relationships' AND row_id IN ({rel_marks})",
                     relationship_ids)
        conn.execute(f"DELETE FROM relationships WHERE id IN ({rel_marks})", relationship_ids)
        conn.execute(f"DELETE FROM field_sources WHERE table_name = 'rules' AND row_id IN ({rule_marks})", rule_ids)
        conn.execute(f"DELETE FROM rules WHERE id IN ({rule_marks})", rule_ids)
        conn.execute("UPDATE bulk_actions SET undone_utc = ? WHERE id = ?", (now, action_id))
        for workspace_id in workspace_ids:
            scoring.refresh_workspace(conn, workspace_id)
        _log(conn, f"bulk action {action_id} undone: {STANDARD_ACCESS_LABEL_TEXT} removed from "
                   f"{len(relationship_ids)} listings", action="bulk action undone")
    return {"links_removed": len(relationship_ids), "rules_removed": len(rule_ids)}


def _undo_photos(conn: sqlite3.Connection, action_id: int, files: list[list[Any]]) -> dict[str, int]:
    """Put back the permission each photo had before the bulk action. Refused if any of them changed since."""
    ids = [file_id for file_id, _ in files]
    marks = ",".join("?" * len(ids)) or "NULL"
    current = {r["id"]: r["permission"] for r in conn.execute(
        f"SELECT id, permission FROM files WHERE id IN ({marks})", ids)}
    if any(current.get(file_id) != "allowed" for file_id in ids):
        raise BulkError("some of these photos have changed since, so this cannot be undone as one step")
    with store._tx(conn), store.score_batch(conn):
        for file_id, before in files:
            store.set_by_hand(conn, "files", file_id, "permission", before)
        conn.execute("UPDATE bulk_actions SET undone_utc = ? WHERE id = ?", (store.utc_now(), action_id))
        _log(conn, f"bulk action {action_id} undone: {len(ids)} photos set back to not set",
             action="bulk action undone")
    return {"photos_restored": len(ids)}


def villa_candidates(conn: sqlite3.Connection, workspace_id: int) -> list[sqlite3.Row]:
    """Stay listings whose name says Villa and that are not marked as a villa yet."""
    return conn.execute(
        "SELECT id, name FROM listings WHERE workspace_id = ? AND category = 'stay' AND dwelling IS NULL "
        "AND lower(name) LIKE '%villa%' ORDER BY id", (workspace_id,)).fetchall()


def mark_villas(conn: sqlite3.Connection, workspace_id: int, confirmed: bool,
                listing_ids: list[int] | None = None) -> dict[str, Any]:
    """Mark the candidates as villas. Only after the user confirms. One action, one log line, undoable.

    With listing_ids, only those candidates are marked (review one by one). Without it, all candidates are.
    """
    if not confirmed:
        raise BulkError("confirm before marking listings as villas")
    rows = villa_candidates(conn, workspace_id)
    if listing_ids is not None:
        wanted = set(listing_ids)
        rows = [r for r in rows if r["id"] in wanted]
    if not rows:
        return {"action_id": None, "listings": 0}
    now = store.utc_now()
    with store._tx(conn):
        for row in rows:
            conn.execute("UPDATE listings SET dwelling = ?, updated_utc = ? WHERE id = ?", (VILLA_WORD, now, row["id"]))
        action_id = store.insert(conn, "bulk_actions", {
            "kind": VILLA_KIND, "import_id": None, "source_id": None, "created_utc": now,
            "listing_count": len(rows), "workspace_count": 1,
            "made_json": json.dumps({"workspace_id": workspace_id, "listings": [r["id"] for r in rows]})})
        store.insert(conn, "activity_log", {
            "created_local": store.local_now(), "created_utc": now, "action": "bulk action",
            "record": VILLA_KIND,
            "message": f"bulk action {action_id}: {len(rows)} listings marked as villas"})
    scoring.refresh_workspace(conn, workspace_id)
    return {"action_id": action_id, "listings": len(rows)}


def _undo_villas(conn: sqlite3.Connection, action_id: int, made: dict[str, Any]) -> dict[str, int]:
    """Set back to not a villa the listings this action marked, if they are still marked."""
    ids = made["listings"]
    now = store.utc_now()
    with store._tx(conn):
        restored = 0
        for listing_id in ids:
            restored += conn.execute(
                "UPDATE listings SET dwelling = NULL, updated_utc = ? WHERE id = ? AND dwelling = ?",
                (now, listing_id, VILLA_WORD)).rowcount
        conn.execute("UPDATE bulk_actions SET undone_utc = ? WHERE id = ?", (now, action_id))
        store.insert(conn, "activity_log", {
            "created_local": store.local_now(), "created_utc": now, "action": "bulk action undone",
            "record": VILLA_KIND,
            "message": f"bulk action {action_id} undone: {restored} listings no longer marked as villas"})
    scoring.refresh_workspace(conn, made["workspace_id"])
    return {"listings_restored": restored}


def _log(conn: sqlite3.Connection, message: str, action: str = "bulk action") -> None:
    store.insert(conn, "activity_log", {
        "created_local": store.local_now(), "created_utc": store.utc_now(),
        "action": action, "record": KIND, "message": message,
    })


def main(argv: list[str]) -> int:
    """make standard-access IMPORT=n   and   make undo-bulk ACTION=n"""
    if len(argv) != 3 or argv[1] not in ("apply", "undo") or not argv[2].isdigit():
        print("usage: app.bulk apply <import id> | app.bulk undo <bulk action id>", file=sys.stderr)
        return 2
    conn = db.connect()
    try:
        if argv[1] == "apply":
            result = apply_standard_access(conn, int(argv[2]))
            print(f"standard access policy: {result['listings']} listings in {result['workspaces']} workspaces "
                  f"(bulk action {result['action_id']})" if result["action_id"]
                  else "standard access policy: every listing already has an access policy; nothing done")
        else:
            result = undo_bulk(conn, int(argv[2]))
            print(f"undone: {result['links_removed']} links and {result['rules_removed']} rules removed")
    except BulkError as error:
        print(f"refused: {error}", file=sys.stderr)
        return 1
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
