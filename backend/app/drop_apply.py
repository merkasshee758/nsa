"""Apply parsed drop findings to a listing.

Fills empty fields, updates scrape-sourced values when clearly better, and creates
choices when the user typed the value. Every applied drop is one undoable change group.
"""

from __future__ import annotations

import json
import re
import sqlite3
import uuid
from dataclasses import dataclass, asdict
from typing import Any

from . import editor, scoring, store
from .drop_place import Found, NotUnderstood, parse_text
from .drops import read_upload


@dataclass
class Choice:
    id: str
    field: str
    label: str
    mine: Any
    theirs: Any
    source_kind: str
    file_name: str
    line: str
    target: str
    meta: dict[str, Any]


def apply_drop(conn: sqlite3.Connection, listing_id: int, pieces: list[dict[str, Any]]) -> dict[str, Any]:
    """pieces: [{name, mime_type, data(bytes) or text(str), stored_path?}]"""
    listing = conn.execute("SELECT * FROM listings WHERE id = ?", (listing_id,)).fetchone()
    if listing is None:
        raise editor.NotFound(f"there is no listing {listing_id}")
    ws_id = listing["workspace_id"]

    now = store.utc_now()
    read = []
    for piece in pieces:
        try:
            if "data" in piece and piece["data"] is not None:
                rp = read_upload(piece["data"], piece["name"], piece.get("mime_type"))
            else:
                from .drops import read_pasted_text
                rp = read_pasted_text(str(piece.get("text", "")), piece.get("name", "pasted text"))
        except Exception as error:  # a broken or unsupported file: say so plainly and log it
            message = f"could not read '{piece.get('name', 'pasted text')}': {error}"
            store.insert(conn, "activity_log", {
                "created_local": store.local_now(), "created_utc": now, "action": "drop error",
                "workspace_id": ws_id, "listing_id": listing_id, "file_name": piece.get("name"), "message": message,
            })
            conn.commit()
            raise editor.EditError(message) from error
        rp.stored_path = piece.get("stored_path")
        read.append(rp)

    found: list[Found] = []
    unknown: list[NotUnderstood] = []
    for rp in read:
        f, u = parse_text(rp.text, source_kind=rp.kind, file_name=rp.name)
        found.extend(f)
        unknown.extend(u)

    summary = {"filled": [], "updated": [], "choices": [], "not_understood": [asdict(u) for u in unknown],
               "files": [], "photo_question": None}
    ops: list[dict[str, Any]] = []
    changes: list[str] = []

    with store._tx(conn):
        drop_source_id = store.insert(conn, "sources", {
            "kind": read[0].kind if read else "pasted_text",
            "label": f"drop on listing {listing_id}",
            "created_utc": now,
        })
        # keep originals as file/source records
        file_ids = []
        for rp in read:
            external = f"drop-{uuid.uuid4().hex[:12]}"
            file_id = store.insert(conn, "files", {
                "workspace_id": ws_id,
                "listing_id": listing_id,
                "external_id": external,
                "name": rp.name,
                "url": None,
                "stored_path": rp.stored_path,
                "extracted_text": rp.text,
                "mime_type": rp.mime_type,
                "size_bytes": rp.size_bytes,
                "drop_kind": rp.kind,
                "permission": None,
                "source_id": drop_source_id,
            }, source_kind=rp.kind, source_id=drop_source_id)
            file_ids.append(file_id)
            summary["files"].append({"id": file_id, "name": rp.name, "kind": rp.kind})
            ops.append({"op": "insert", "table": "files", "row_id": file_id})

        for item in found:
            _apply_found(conn, listing, item, drop_source_id, summary, ops, changes)

        # property photo question
        for rp, file_id in zip(read, file_ids):
            if rp.kind == "screenshot" and len(rp.text.strip()) < 40:
                summary["photo_question"] = {
                    "file_id": file_id,
                    "file_name": rp.name,
                    "message": f"'{rp.name}' looks like it might be a property photo. Add it to the listing's photos?",
                    "answered": None,
                }
                break

        drop_id = store.insert(conn, "drops", {
            "listing_id": listing_id,
            "created_utc": now,
            "source_id": drop_source_id,
            "summary_json": json.dumps(summary),
        })
        ops.append({"op": "insert", "table": "drops", "row_id": drop_id})
        note = _summary_note(summary)
        conn.execute(
            "INSERT INTO history (listing_id, changed_utc, snapshot_json, note) VALUES (?, ?, ?, ?)",
            (listing_id, now, json.dumps({"undone": False, "ops": ops, "drop_id": drop_id}), note),
        )
        store.insert(conn, "activity_log", {
            "created_local": store.local_now(), "created_utc": now, "action": "drop",
            "workspace_id": ws_id, "listing_id": listing_id, "message": note,
        })
        # record detailed log lines
        for c in summary["filled"]:
            store.insert(conn, "activity_log", {
                "created_local": store.local_now(), "created_utc": now, "action": "drop fill",
                "workspace_id": ws_id, "listing_id": listing_id, "field": c["field"],
                "new_value": str(c["value"]), "value_source": c["source_kind"], "file_name": c["file_name"],
                "message": f"filled {c['label']}",
            })
        for c in summary["updated"]:
            store.insert(conn, "activity_log", {
                "created_local": store.local_now(), "created_utc": now, "action": "drop update",
                "workspace_id": ws_id, "listing_id": listing_id, "field": c["field"],
                "old_value": str(c.get("old")), "new_value": str(c["value"]),
                "value_source": c["source_kind"], "file_name": c["file_name"],
                "message": f"updated {c['label']}",
            })
        for c in summary["choices"]:
            store.insert(conn, "activity_log", {
                "created_local": store.local_now(), "created_utc": now, "action": "drop choice",
                "workspace_id": ws_id, "listing_id": listing_id, "field": c["field"],
                "old_value": str(c.get("mine")), "new_value": str(c.get("theirs")),
                "value_source": c["source_kind"], "file_name": c["file_name"],
                "message": f"choice needed for {c['label']}",
            })
        scoring.refresh_workspace(conn, ws_id)

    conn.commit()
    detail = editor.listing_detail(conn, listing_id)
    detail["drop_summary"] = summary
    detail["drop_id"] = drop_id
    return detail


def _summary_note(summary: dict[str, Any]) -> str:
    return (f"Drop: filled {len(summary['filled'])}, updated {len(summary['updated'])}, "
            f"{len(summary['choices'])} need your choice, {len(summary['not_understood'])} lines not understood")


def _apply_found(conn, listing, item: Found, source_id: int, summary, ops, changes):
    if item.target == "listing" and item.field in {"name", "description"}:
        _apply_listing_field(conn, listing, item, source_id, summary, ops)
    elif item.target == "listing" and item.field in {"bedrooms", "beds", "bathrooms", "capacity"}:
        # capacity may map to resource/listing facts; store as choice/fill on listing attributes? keep simple: summary only for now unless field exists
        _apply_listing_stat(conn, listing, item, source_id, summary, ops)
    elif item.target == "rule":
        _apply_rule(conn, listing, item, source_id, summary, ops)
    elif item.target == "location" and item.field == "address":
        _apply_location(conn, listing, item, source_id, summary, ops)
    elif item.target == "amenity" and item.field == "amenity":
        _apply_amenity(conn, listing, item, source_id, summary, ops)
    elif item.target == "resource" and item.field == "space":
        _apply_space(conn, listing, item, source_id, summary, ops)
    elif item.target == "identity" and item.field == "host_name":
        _apply_identity(conn, listing, item, source_id, summary, ops)
    elif item.target == "amenity" and item.field == "amenity_unknown":
        summary["not_understood"].append({"line": item.line, "file_name": item.file_name, "source_kind": item.source_kind, "reason": f"amenity not recognised: {item.value}"})


def _field_state(conn, table, row_id, field):
    row = conn.execute(f"SELECT {field} FROM {table} WHERE id=?", (row_id,)).fetchone()
    current = row[0] if row else None
    src = store.field_source(conn, table, row_id, field)
    return current, src


def _set_or_choice(conn, table, row_id, field, value, item: Found, summary, ops, label=None):
    label = label or item.label
    current, src = _field_state(conn, table, row_id, field)
    if src and (src["edited_by_hand"] or src["approved_by_hand"]):
        if str(current) != str(value):
            summary["choices"].append({
                "id": uuid.uuid4().hex, "field": field, "label": label, "mine": current, "theirs": value,
                "source_kind": item.source_kind, "file_name": item.file_name, "line": item.line,
                "target": table, "table": table, "row_id": row_id,
            })
        return
    if current is None or current == "" or (isinstance(current, str) and current.startswith("pending:")):
        if table == "listings":
            store.set_by_hand(conn, table, row_id, field, value)  # mark provenance via source below
            # overwrite source to actual drop source kind
            conn.execute("UPDATE field_sources SET source_kind=?, edited_by_hand=0, approved_by_hand=0 WHERE table_name=? AND row_id=? AND field=?",
                         (item.source_kind, table, row_id, field))
        else:
            conn.execute(f"UPDATE {table} SET {field}=? WHERE id=?", (value, row_id))
            store._record_source(conn, table, row_id, field, item.source_kind, None, store.utc_now(), by_hand=False)
        ops.append({"op": "set", "table": table, "row_id": row_id, "old": {field: current}, "new": {field: value}})
        summary["filled"].append({"field": field, "label": label, "value": value, "source_kind": item.source_kind, "file_name": item.file_name, "line": item.line})
        return
    # existing non-manual value: update only when clearly better? simple heuristic: longer text or different numeric.
    if str(current) != str(value):
        better = isinstance(value, str) and isinstance(current, str) and len(value) > len(current) + 20
        better = better or (isinstance(value, (int, float)) and isinstance(current, (int, float)) and value != current and not src)
        if better:
            conn.execute(f"UPDATE {table} SET {field}=? WHERE id=?", (value, row_id))
            store._record_source(conn, table, row_id, field, item.source_kind, None, store.utc_now(), by_hand=False)
            ops.append({"op": "set", "table": table, "row_id": row_id, "old": {field: current}, "new": {field: value}})
            summary["updated"].append({"field": field, "label": label, "old": current, "value": value, "source_kind": item.source_kind, "file_name": item.file_name, "line": item.line})
        else:
            summary["choices"].append({
                "id": uuid.uuid4().hex, "field": field, "label": label, "mine": current, "theirs": value,
                "source_kind": item.source_kind, "file_name": item.file_name, "line": item.line,
                "target": table, "table": table, "row_id": row_id,
            })


def _apply_listing_field(conn, listing, item: Found, source_id, summary, ops):
    _set_or_choice(conn, "listings", listing["id"], item.field, item.value, item, summary, ops)


def _apply_listing_stat(conn, listing, item: Found, source_id, summary, ops):
    # Guests go to the primary room's capacity. Other counts have no home in the team's list yet.
    res = conn.execute(
        "SELECT res.* FROM relationships r JOIN resources res ON res.workspace_id=r.workspace_id AND res.external_id=r.target_external_id "
        "WHERE r.workspace_id=? AND r.source_type='listing' AND r.source_external_id=? AND r.target_type='resource' ORDER BY res.id LIMIT 1",
        (listing["workspace_id"], listing["external_id"])).fetchone()
    if res is None:
        summary["not_understood"].append({"line": item.line, "file_name": item.file_name, "source_kind": item.source_kind, "reason": f"no place to save {item.label}"})
        return
    if item.field == "capacity":
        _set_or_choice(conn, "resources", res["id"], "capacity", int(item.value), item, summary, ops, label="Guests")
    else:
        # The team's list has no field for bedrooms, beds or bathrooms on a room yet. Do not invent one.
        # The line is kept in "not understood" with the reason, so nothing is dropped silently.
        summary["not_understood"].append({"line": item.line, "file_name": item.file_name, "source_kind": item.source_kind,
                                          "reason": f"the team's list has no place for {item.label.lower()} yet"})
        return


def _apply_location(conn, listing, item: Found, source_id, summary, ops):
    loc = conn.execute("SELECT * FROM locations WHERE owner_type='listing' AND owner_id=? ORDER BY id LIMIT 1", (listing["id"],)).fetchone()
    if loc is None:
        loc_id = store.insert(conn, "locations", {"owner_type": "listing", "owner_id": listing["id"], "role": "meeting_point",
                                                  "address": item.value}, source_kind=item.source_kind, source_id=source_id)
        ops.append({"op": "insert", "table": "locations", "row_id": loc_id})
        summary["filled"].append({"field": "address", "label": "Address", "value": item.value, "source_kind": item.source_kind, "file_name": item.file_name, "line": item.line})
    else:
        _set_or_choice(conn, "locations", loc["id"], "address", item.value, item, summary, ops, label="Address")


def _apply_rule(conn, listing, item: Found, source_id, summary, ops):
    # simple: create new rule if not obviously duplicate; for times/cancellation/house rules/pricing.
    if item.field == "check_in_time":
        _set_rule_time(conn, listing, "check_in_time", item, source_id, summary, ops)
        return
    if item.field == "check_out_time":
        _set_rule_time(conn, listing, "check_out_time", item, source_id, summary, ops)
        return
    if item.field == "min_days":
        _set_rule_field(conn, listing, "pricing", "min_days", item.value, item, source_id, summary, ops)
        return
    if item.field == "value_cents":
        # create pricing rule if none similar
        existing = conn.execute(
            "SELECT ru.* FROM relationships r JOIN rules ru ON ru.workspace_id=r.workspace_id AND ru.external_id=r.target_external_id "
            "WHERE r.workspace_id=? AND r.source_type='listing' AND r.source_external_id=? AND r.target_type='rule' AND ru.type='pricing'",
            (listing["workspace_id"], listing["external_id"])).fetchall()
        if any(r["value_cents"] == item.value for r in existing):
            return
        if existing and any(store.field_source(conn, "rules", r["id"], "value_cents") and (store.field_source(conn, "rules", r["id"], "value_cents")["edited_by_hand"] or store.field_source(conn, "rules", r["id"], "value_cents")["approved_by_hand"]) for r in existing):
            summary["choices"].append({"id": uuid.uuid4().hex, "field": "value_cents", "label": "Price", "mine": existing[0]["value_cents"], "theirs": item.value,
                                       "source_kind": item.source_kind, "file_name": item.file_name, "line": item.line,
                                       "target": "rules", "table": "rules", "row_id": existing[0]["id"]})
            return
        external = f"drop-{uuid.uuid4().hex[:10]}"
        rule_id = store.insert(conn, "rules", {
            "workspace_id": listing["workspace_id"], "external_id": external, "name": "Rate", "type": "pricing",
            "value_cents": int(item.value), "value_text": str(int(item.value)),
            "currency": item.meta.get("currency", "USD"), "frequency": item.meta.get("frequency", "per_night"),
            "created_utc": store.utc_now(), "updated_utc": store.utc_now(),
        }, source_kind=item.source_kind, source_id=source_id)
        rel_id = store.insert(conn, "relationships", {"workspace_id": listing["workspace_id"], "source_type": "listing", "source_external_id": listing["external_id"],
                                                      "target_type": "rule", "target_external_id": external}, source_kind=item.source_kind, source_id=source_id)
        ops.append({"op": "insert", "table": "rules", "row_id": rule_id})
        ops.append({"op": "insert", "table": "relationships", "row_id": rel_id})
        summary["filled"].append({"field": "value_cents", "label": "Price", "value": item.value, "source_kind": item.source_kind, "file_name": item.file_name, "line": item.line})
        return
    if item.meta.get("rule_type") == "policy":
        subtype = item.meta.get("subtype")
        existing = conn.execute(
            "SELECT ru.* FROM relationships r JOIN rules ru ON ru.workspace_id=r.workspace_id AND ru.external_id=r.target_external_id "
            "WHERE r.workspace_id=? AND r.source_type='listing' AND r.source_external_id=? AND r.target_type='rule' AND ru.type='policy' AND ru.subtype=?",
            (listing["workspace_id"], listing["external_id"], subtype)).fetchall()
        if not existing:
            external = f"drop-{uuid.uuid4().hex[:10]}"
            rule_id = store.insert(conn, "rules", {
                "workspace_id": listing["workspace_id"], "external_id": external,
                "name": item.label, "type": "policy", "subtype": subtype, "description": str(item.value),
                "created_utc": store.utc_now(), "updated_utc": store.utc_now(),
            }, source_kind=item.source_kind, source_id=source_id)
            rel_id = store.insert(conn, "relationships", {"workspace_id": listing["workspace_id"], "source_type": "listing", "source_external_id": listing["external_id"],
                                                          "target_type": "rule", "target_external_id": external}, source_kind=item.source_kind, source_id=source_id)
            ops.append({"op": "insert", "table": "rules", "row_id": rule_id})
            ops.append({"op": "insert", "table": "relationships", "row_id": rel_id})
            summary["filled"].append({"field": subtype or "policy", "label": item.label, "value": item.value, "source_kind": item.source_kind, "file_name": item.file_name, "line": item.line})
        else:
            _set_or_choice(conn, "rules", existing[0]["id"], "description", str(item.value), item, summary, ops, label=item.label)


def _set_rule_time(conn, listing, field, item, source_id, summary, ops):
    rule = conn.execute(
        "SELECT ru.* FROM relationships r JOIN rules ru ON ru.workspace_id=r.workspace_id AND ru.external_id=r.target_external_id "
        "WHERE r.workspace_id=? AND r.source_type='listing' AND r.source_external_id=? AND r.target_type='rule' AND ru.type='policy' ORDER BY ru.id LIMIT 1",
        (listing["workspace_id"], listing["external_id"])).fetchone()
    if rule is None:
        external = f"drop-{uuid.uuid4().hex[:10]}"
        rule_id = store.insert(conn, "rules", {
            "workspace_id": listing["workspace_id"], "external_id": external, "name": "House rules", "type": "policy", "subtype": "house_rules",
            field: str(item.value), "created_utc": store.utc_now(), "updated_utc": store.utc_now(),
        }, source_kind=item.source_kind, source_id=source_id)
        rel_id = store.insert(conn, "relationships", {"workspace_id": listing["workspace_id"], "source_type": "listing", "source_external_id": listing["external_id"],
                                                      "target_type": "rule", "target_external_id": external}, source_kind=item.source_kind, source_id=source_id)
        ops.append({"op": "insert", "table": "rules", "row_id": rule_id})
        ops.append({"op": "insert", "table": "relationships", "row_id": rel_id})
        summary["filled"].append({"field": field, "label": item.label, "value": item.value, "source_kind": item.source_kind, "file_name": item.file_name, "line": item.line})
    else:
        _set_or_choice(conn, "rules", rule["id"], field, str(item.value), item, summary, ops, label=item.label)


def _set_rule_field(conn, listing, rule_type, field, value, item, source_id, summary, ops):
    rule = conn.execute(
        "SELECT ru.* FROM relationships r JOIN rules ru ON ru.workspace_id=r.workspace_id AND ru.external_id=r.target_external_id "
        "WHERE r.workspace_id=? AND r.source_type='listing' AND r.source_external_id=? AND r.target_type='rule' AND ru.type=? ORDER BY ru.id LIMIT 1",
        (listing["workspace_id"], listing["external_id"], rule_type)).fetchone()
    if rule is None:
        external = f"drop-{uuid.uuid4().hex[:10]}"
        payload = {"workspace_id": listing["workspace_id"], "external_id": external, "name": "Rate", "type": rule_type,
                   field: value, "created_utc": store.utc_now(), "updated_utc": store.utc_now()}
        rule_id = store.insert(conn, "rules", payload, source_kind=item.source_kind, source_id=source_id)
        rel_id = store.insert(conn, "relationships", {"workspace_id": listing["workspace_id"], "source_type": "listing", "source_external_id": listing["external_id"],
                                                      "target_type": "rule", "target_external_id": external}, source_kind=item.source_kind, source_id=source_id)
        ops.append({"op": "insert", "table": "rules", "row_id": rule_id})
        ops.append({"op": "insert", "table": "relationships", "row_id": rel_id})
        summary["filled"].append({"field": field, "label": item.label, "value": value, "source_kind": item.source_kind, "file_name": item.file_name, "line": item.line})
    else:
        _set_or_choice(conn, "rules", rule["id"], field, value, item, summary, ops, label=item.label)


def _apply_amenity(conn, listing, item: Found, source_id, summary, ops):
    key = item.value
    # attach to primary resource
    res = conn.execute(
        "SELECT res.* FROM relationships r JOIN resources res ON res.workspace_id=r.workspace_id AND res.external_id=r.target_external_id "
        "WHERE r.workspace_id=? AND r.source_type='listing' AND r.source_external_id=? AND r.target_type='resource' ORDER BY res.id LIMIT 1",
        (listing["workspace_id"], listing["external_id"])).fetchone()
    if res is None:
        summary["not_understood"].append({"line": item.line, "file_name": item.file_name, "source_kind": item.source_kind, "reason": "no place to save amenity"})
        return
    exists = conn.execute("SELECT id FROM amenities WHERE resource_id=? AND key=?", (res["id"], key)).fetchone()
    if exists:
        return
    amenity_id = store.insert(conn, "amenities", {"resource_id": res["id"], "key": key, "confidence": "claimed"}, source_kind=item.source_kind, source_id=source_id)
    ops.append({"op": "insert", "table": "amenities", "row_id": amenity_id})
    summary["filled"].append({"field": "amenity", "label": item.label, "value": key, "source_kind": item.source_kind, "file_name": item.file_name, "line": item.line})


def _apply_space(conn, listing, item: Found, source_id, summary, ops):
    res = conn.execute(
        "SELECT res.* FROM relationships r JOIN resources res ON res.workspace_id=r.workspace_id AND res.external_id=r.target_external_id "
        "WHERE r.workspace_id=? AND r.source_type='listing' AND r.source_external_id=? AND r.target_type='resource' ORDER BY res.id LIMIT 1",
        (listing["workspace_id"], listing["external_id"])).fetchone()
    if res is None:
        summary["not_understood"].append({"line": item.line, "file_name": item.file_name, "source_kind": item.source_kind, "reason": "no place to save space"})
        return
    existing = conn.execute("SELECT id FROM resources WHERE parent_id=? AND lower(name)=lower(?)", (res["id"], item.value)).fetchone()
    if existing:
        return
    ext = f"drop-space-{uuid.uuid4().hex[:8]}"
    space_id = store.insert(conn, "resources", {
        "workspace_id": listing["workspace_id"], "external_id": ext, "parent_id": res["id"], "name": item.value,
        "type": "space", "kind": "space", "subkind": "bedroom" if "bedroom" in item.value.lower() else "room",
        "attributes_json": json.dumps({k: v for k, v in item.meta.items() if v is not None}),
        "created_utc": store.utc_now(), "updated_utc": store.utc_now(),
    }, source_kind=item.source_kind, source_id=source_id)
    ops.append({"op": "insert", "table": "resources", "row_id": space_id})
    summary["filled"].append({"field": "space", "label": item.label, "value": item.value, "source_kind": item.source_kind, "file_name": item.file_name, "line": item.line})


def _apply_identity(conn, listing, item: Found, source_id, summary, ops):
    owner = conn.execute("SELECT * FROM identities WHERE workspace_id=? AND relation='owner' ORDER BY id LIMIT 1", (listing["workspace_id"],)).fetchone()
    if owner is None:
        ident_id = store.insert(conn, "identities", {"workspace_id": listing["workspace_id"], "display_name": item.value, "relation": "owner"},
                                source_kind=item.source_kind, source_id=source_id)
        ops.append({"op": "insert", "table": "identities", "row_id": ident_id})
        summary["filled"].append({"field": "host_name", "label": item.label, "value": item.value, "source_kind": item.source_kind, "file_name": item.file_name, "line": item.line})
    else:
        _set_or_choice(conn, "identities", owner["id"], "display_name", item.value, item, summary, ops, label="Host or manager")


def resolve_choice(conn: sqlite3.Connection, listing_id: int, choice: dict[str, Any], use_theirs: bool) -> dict[str, Any]:
    listing = conn.execute("SELECT * FROM listings WHERE id=?", (listing_id,)).fetchone()
    if listing is None:
        raise editor.NotFound(f"there is no listing {listing_id}")
    table = choice["table"]
    row_id = int(choice["row_id"])
    field = choice["field"]
    value = choice["theirs"] if use_theirs else choice["mine"]
    label = choice.get("label", field)
    source_kind = choice.get("source_kind", "pasted_text")

    is_attribute = bool(choice.get("meta", {}).get("attribute"))
    # The table and field come from the browser, so they must be checked before any SQL is built.
    try:
        store._check_tracked(table)
        if not is_attribute:
            store._check_field(conn, table, field)
        elif table != "resources":
            raise ValueError("attribute choices only apply to resources")
    except ValueError as error:
        raise editor.EditError(str(error)) from error

    ops = []
    with store._tx(conn):
        if is_attribute:
            attr_row = conn.execute("SELECT attributes_json FROM resources WHERE id=?", (row_id,)).fetchone()
            old = json.loads(attr_row["attributes_json"] or "{}").get(field) if attr_row else None
        else:
            old_row = conn.execute(f"SELECT {field} FROM {table} WHERE id=?", (row_id,)).fetchone()
            old = old_row[0] if old_row else None
        if use_theirs:
            if is_attribute:
                row = conn.execute("SELECT attributes_json FROM resources WHERE id=?", (row_id,)).fetchone()
                attrs = json.loads(row["attributes_json"] or "{}")
                attrs[field] = value
                conn.execute("UPDATE resources SET attributes_json=? WHERE id=?", (json.dumps(attrs), row_id))
                store._record_source(conn, "resources", row_id, "attributes_json", source_kind, None, store.utc_now(), by_hand=False)
                ops.append({"op": "set", "table": "resources", "row_id": row_id, "old": {"attributes_json": row["attributes_json"]}, "new": {"attributes_json": json.dumps(attrs)}})
            else:
                conn.execute(f"UPDATE {table} SET {field}=? WHERE id=?", (value, row_id))
                store._record_source(conn, table, row_id, field, source_kind, None, store.utc_now(), by_hand=False)
                ops.append({"op": "set", "table": table, "row_id": row_id, "old": {field: old}, "new": {field: value}})
            msg = f"Drop choice: used dropped value for {label}"
        else:
            store._record_source(conn, table, row_id, field if not choice.get("meta", {}).get("attribute") else "attributes_json", "me", None, store.utc_now(), by_hand=True)
            msg = f"Drop choice: kept my value for {label}"
        conn.execute("INSERT INTO history (listing_id, changed_utc, snapshot_json, note) VALUES (?, ?, ?, ?)",
                     (listing_id, store.utc_now(), json.dumps({"undone": False, "ops": ops}), msg))
        store.insert(conn, "activity_log", {
            "created_local": store.local_now(), "created_utc": store.utc_now(), "action": "drop choice resolved",
            "workspace_id": listing["workspace_id"], "listing_id": listing_id, "field": field,
            "old_value": str(old), "new_value": str(value), "message": msg,
        })
        scoring.refresh_workspace(conn, listing["workspace_id"])
    conn.commit()
    return editor.listing_detail(conn, listing_id)


def undo_drop(conn: sqlite3.Connection, listing_id: int, drop_id: int) -> dict[str, Any]:
    row = conn.execute("SELECT id, snapshot_json, note FROM history WHERE listing_id=? ORDER BY id DESC", (listing_id,)).fetchall()
    target = None
    for entry in row:
        snap = json.loads(entry["snapshot_json"])
        if snap.get("drop_id") == drop_id and not snap.get("undone"):
            target = entry
            snapshot = snap
            break
    if target is None:
        raise editor.EditError("that drop cannot be undone")
    listing = conn.execute("SELECT * FROM listings WHERE id=?", (listing_id,)).fetchone()
    with store._tx(conn):
        for op in reversed(snapshot["ops"]):
            editor._undo_op(conn, op)
        snapshot["undone"] = True
        conn.execute("UPDATE history SET snapshot_json=? WHERE id=?", (json.dumps(snapshot), target["id"]))
        conn.execute("UPDATE drops SET undone_utc=? WHERE id=?", (store.utc_now(), drop_id))
        store.insert(conn, "activity_log", {
            "created_local": store.local_now(), "created_utc": store.utc_now(), "action": "drop undo",
            "workspace_id": listing["workspace_id"], "listing_id": listing_id,
            "message": f"undone: {target['note']}",
        })
        scoring.refresh_workspace(conn, listing["workspace_id"])
    conn.commit()
    return editor.listing_detail(conn, listing_id)


def answer_photo_question(conn: sqlite3.Connection, listing_id: int, drop_id: int, add_as_photo: bool) -> dict[str, Any]:
    """The one-click answer to "add this picture to the photos?". Nothing is added unless add_as_photo is True.

    The photo link is written into the drop's own history entry, so "Undo this drop" removes it too.
    A local picture has no web address yet, so it stays out of the export until it gets one.
    """
    listing = conn.execute("SELECT * FROM listings WHERE id=?", (listing_id,)).fetchone()
    if listing is None:
        raise editor.NotFound(f"there is no listing {listing_id}")
    drop = conn.execute("SELECT * FROM drops WHERE id=? AND listing_id=?", (drop_id, listing_id)).fetchone()
    if drop is None:
        raise editor.NotFound(f"there is no drop {drop_id} on this listing")
    if drop["undone_utc"]:
        raise editor.EditError("that drop has been undone")
    summary = json.loads(drop["summary_json"])
    question = summary.get("photo_question")
    if not question or question.get("answered"):
        raise editor.EditError("there is no photo question waiting for an answer")
    file_row = conn.execute("SELECT * FROM files WHERE id=? AND listing_id=?", (question["file_id"], listing_id)).fetchone()
    if file_row is None:
        raise editor.NotFound("the picture for this question is gone")

    ops: list[dict[str, Any]] = []
    now = store.utc_now()
    with store._tx(conn):
        if add_as_photo:
            rel_id = store.insert(conn, "relationships", {
                "workspace_id": listing["workspace_id"], "source_type": "file",
                "source_external_id": file_row["external_id"], "target_type": "listing",
                "target_external_id": listing["external_id"], "role": None,
            }, source_kind=file_row["drop_kind"], source_id=file_row["source_id"])
            ops.append({"op": "insert", "table": "relationships", "row_id": rel_id})
        question["answered"] = "photo" if add_as_photo else "not_a_photo"
        summary["photo_question"] = question
        conn.execute("UPDATE drops SET summary_json=? WHERE id=?", (json.dumps(summary), drop_id))
        # Put the answer into the drop's own history entry so undoing the drop reverses it as well.
        for entry in conn.execute("SELECT id, snapshot_json FROM history WHERE listing_id=? ORDER BY id DESC", (listing_id,)).fetchall():
            snap = json.loads(entry["snapshot_json"])
            if snap.get("drop_id") == drop_id and not snap.get("undone"):
                snap["ops"].extend(ops)
                conn.execute("UPDATE history SET snapshot_json=? WHERE id=?", (json.dumps(snap), entry["id"]))
                break
        message = (f"Drop photo: added '{file_row['name']}' to the photos" if add_as_photo
                   else f"Drop photo: '{file_row['name']}' is not a photo")
        store.insert(conn, "activity_log", {
            "created_local": store.local_now(), "created_utc": now, "action": "drop photo",
            "workspace_id": listing["workspace_id"], "listing_id": listing_id, "file_name": file_row["name"],
            "message": message,
        })
        scoring.refresh_workspace(conn, listing["workspace_id"])
    conn.commit()
    detail = editor.listing_detail(conn, listing_id)
    detail["drop_summary"] = summary
    detail["drop_id"] = drop_id
    return detail
