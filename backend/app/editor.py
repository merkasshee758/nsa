"""Editing from the pages (SPEC section 10 and the editing screens).

Every change is saved through the shared save path (store.set_by_hand / store.insert / store.delete_row),
marked as edited by hand, and grouped into one history entry for its listing. Undo reverses the most
recent group, one step at a time. Each group writes one activity log line.
"""

from __future__ import annotations

import json
import re
import sqlite3
from datetime import date
import uuid
from decimal import Decimal, InvalidOperation
from typing import Any, Callable
from urllib.parse import unquote, urlsplit

from . import clock, contract, price_check, scoring, store

PRICE_FREQUENCIES = tuple(contract.load_accepted()["price_frequency"])
RULE_SUBTYPES_FOR_POLICY = ("cancellation", "damage", "house_rules", "access")
AMENITY_SPEC = {item["key"]: item for item in contract.load_accepted()["amenities"]}
AMENITY_KEYS = set(AMENITY_SPEC)
POLICY_KINDS = ("cancellation", "house_rules", "damage", "access")
POLICY_KIND_NAMES = {"cancellation": "Cancellation policy", "house_rules": "House rules",
                     "damage": "Damage policy", "access": "Visible to guests"}
SPACE_SUBKINDS = tuple(contract.load_accepted()["resource_kinds"]["space"])
# Screen types the importer does not know. Each is saved as a team subkind, and its screen type is kept
# in the space's attributes as "space_type" so the screen can show it.
SCREEN_SPACE_TYPES = {"living_room": "room", "dining_room": "room", "deck": "facility", "garden": "facility", "garage": "facility"}
SPACE_ATTRIBUTE_SPEC = contract.load_accepted().get("space_attributes", {})
LISTING_TEXT_FIELDS = ("name", "description")


class EditError(Exception):
    """A change that is not allowed. The message says why, in plain English."""


class NotFound(EditError):
    """The thing asked for does not exist."""


# ---------- reading ----------

def _money(cents: int | None) -> str | None:
    return None if cents is None else f"{Decimal(cents) / 100:.2f}"


DATE_TEXT = re.compile(r"^\d{4}-\d{2}-\d{2}$")
CLOCK_TEXT = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


def _date(value: Any, field: str) -> str | None:
    """A date typed as YYYY-MM-DD, or nothing (None). Anything else is refused in plain words."""
    text = "" if value is None else str(value).strip()
    if text == "":
        return None
    if not DATE_TEXT.match(text):
        raise EditError(f"{field} must be a date like 2026-12-20")
    try:
        date.fromisoformat(text)
    except ValueError as error:
        raise EditError(f"{field} is not a real date") from error
    return text


def _clock(value: Any, field: str) -> str | None:
    text = "" if value is None else str(value).strip()
    if text == "":
        return None
    if not CLOCK_TEXT.match(text):
        raise EditError(f"{field} must be a time like 15:00")
    return text


def _whole(value: Any, field: str, low: int, high: int) -> int | None:
    if value is None or str(value).strip() == "":
        return None
    try:
        number = int(str(value).strip())
    except ValueError as error:
        raise EditError(f"{field} must be a whole number") from error
    if not low <= number <= high:
        raise EditError(f"{field} must be between {low} and {high}")
    return number


def _check_range(start: str | None, end: str | None, what: str) -> None:
    if start and end and start > end:
        raise EditError(f"the last day of {what} is before the first day")


def _listing(conn: sqlite3.Connection, listing_id: int) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM listings WHERE id = ?", (listing_id,)).fetchone()
    if row is None:
        raise NotFound(f"there is no listing {listing_id}")
    return row


def _country(conn: sqlite3.Connection, workspace_id: int) -> str:
    row = conn.execute(
        "SELECT country_code, country_text FROM locations WHERE owner_type = 'workspace' AND owner_id = ? "
        "ORDER BY id LIMIT 1", (workspace_id,)).fetchone()
    if row is None:
        return ""
    return row["country_code"] or row["country_text"] or ""


def fits(goes_on: list[str], kind: str | None, subkind: str | None, top: bool) -> bool:
    """Whether an amenity belongs on a resource: its 'goes_on' list has the resource's kind or type.
    A building at the top level counts as 'property'."""
    tags = {t for t in (kind, subkind) if t}
    if top and kind == "building":
        tags.add("property")
    return bool(tags & set(goes_on))


def _fitting_catalog(kind: str | None, subkind: str | None, top: bool) -> list[dict[str, Any]]:
    return [{"key": a["key"], "name": a["name"], "counted": bool(a.get("counted")), "details": a.get("details") or {}}
            for a in sorted(AMENITY_SPEC.values(), key=lambda a: a["name"])
            if fits(a.get("goes_on") or [], kind, subkind, top)]


def _resource_tree(conn: sqlite3.Connection, workspace_id: int, roots: set[int] | None = None) -> list[dict[str, Any]]:
    """The resources as a tree. With `roots` (the ids a listing uses) only those resources and what is inside them."""
    rows = [dict(r) for r in conn.execute(
        "SELECT id, parent_id, name, kind, subkind, attributes_json, capacity FROM resources WHERE workspace_id = ? ORDER BY id",
        (workspace_id,))]
    amenities: dict[int, list[dict[str, Any]]] = {}
    for a in conn.execute(
            "SELECT a.id, a.resource_id, a.key, a.quantity, a.details_json FROM amenities a "
            "JOIN resources r ON r.id = a.resource_id WHERE r.workspace_id = ? ORDER BY a.id", (workspace_id,)):
        amenities.setdefault(a["resource_id"], []).append({
            "id": a["id"], "key": a["key"], "quantity": a["quantity"],
            "details": json.loads(a["details_json"]) if a["details_json"] else None})
    nodes: dict[int, dict[str, Any]] = {}
    children: dict[int | None, list[dict[str, Any]]] = {}
    for r in rows:
        node = {"id": r["id"], "name": r["name"], "kind": r["kind"], "subkind": r["subkind"],
                "parent_id": r["parent_id"], "amenities": amenities.get(r["id"], []), "rooms": [],
                "attributes": json.loads(r["attributes_json"]) if r["attributes_json"] else {},
                "capacity": r["capacity"],
                "screen_type": (json.loads(r["attributes_json"] or "{}").get("space_type") or r["subkind"]),
                "attribute_spec": SPACE_ATTRIBUTE_SPEC.get(r["subkind"] or "", {}) if r["kind"] == "space" else {},
                "catalog": _fitting_catalog(r["kind"], r["subkind"], r["parent_id"] is None)}
        nodes[r["id"]] = node
        children.setdefault(r["parent_id"], []).append(node)

    def build(parent_id: int | None) -> list[dict[str, Any]]:
        out = []
        for node in children.get(parent_id, []):
            node["rooms"] = build(node["id"])
            out.append(node)
        return out

    if roots is None:
        return build(None)
    top = [nodes[i] for i in sorted(roots) if i in nodes and nodes[i]["parent_id"] not in roots]
    for node in top:
        node["rooms"] = build(node["id"])
    return top


def _listing_resource_ids(conn: sqlite3.Connection, listing: sqlite3.Row) -> set[int]:
    """The resources this listing uses (its listing > resource links)."""
    return {r["id"] for r in conn.execute(
        "SELECT res.id FROM relationships r JOIN resources res "
        "ON res.workspace_id = r.workspace_id AND res.external_id = r.target_external_id "
        "WHERE r.workspace_id = ? AND r.source_type = 'listing' AND r.source_external_id = ? "
        "AND r.target_type = 'resource'", (listing["workspace_id"], listing["external_id"]))}


def _history(conn: sqlite3.Connection, listing_id: int) -> list[dict[str, Any]]:
    return [{"id": r["id"], "changed_utc": r["changed_utc"], "summary": r["note"],
             "undone": bool(json.loads(r["snapshot_json"]).get("undone"))}
            for r in conn.execute(
                "SELECT id, changed_utc, snapshot_json, note FROM history WHERE listing_id = ? "
                "ORDER BY id DESC LIMIT 50", (listing_id,))]


def import_workspaces(conn: sqlite3.Connection, import_id: int) -> list[dict[str, Any]]:
    """The workspaces one import created, each with its listings. Read only."""
    out = []
    for ws in conn.execute("SELECT id, name FROM workspaces WHERE import_id = ? ORDER BY id", (import_id,)):
        listings = [{"id": r["id"], "name": r["name"]} for r in conn.execute(
            "SELECT id, name FROM listings WHERE workspace_id = ? ORDER BY id", (ws["id"],))]
        out.append({"id": ws["id"], "name": ws["name"], "listings": listings})
    return out


def _kind_of_unmarked(rule: sqlite3.Row) -> str:
    """A price imported without a kind: a flat charge that is not a weekly rate is an extra fee."""
    if rule["type"] == "pricing" and rule["frequency"] == "flat" and not price_check.is_weekly(rule["name"]):
        return "fee"
    return "rate"


def listing_detail(conn: sqlite3.Connection, listing_id: int) -> dict[str, Any]:
    row = _listing(conn, listing_id)
    ws = row["workspace_id"]
    score = scoring.score_listing(conn, listing_id)
    workspace = conn.execute("SELECT name FROM workspaces WHERE id = ?", (ws,)).fetchone()
    owner = conn.execute("SELECT * FROM identities WHERE workspace_id = ? AND relation = 'owner' ORDER BY id LIMIT 1",
                         (ws,)).fetchone()
    linked = conn.execute(
        "SELECT r.id AS link_id, ru.* FROM relationships r JOIN rules ru "
        "ON ru.workspace_id = r.workspace_id AND ru.external_id = r.target_external_id "
        "WHERE r.workspace_id = ? AND r.source_type = 'listing' AND r.source_external_id = ? "
        "AND r.target_type = 'rule' ORDER BY ru.id", (ws, row["external_id"])).fetchall()
    linked_ids = {r["id"] for r in linked}
    links = _link_rows(conn, row)
    others = [dict(r) for r in conn.execute(
        "SELECT id, name, type, subtype FROM rules WHERE workspace_id = ? ORDER BY name, id", (ws,))]
    return {
        "id": row["id"],
        "workspace_id": ws,
        "workspace_name": workspace["name"] if workspace else "",
        "name": row["name"],
        "category": row["category"],
        "description": row["description"],
        "listing_type": row["listing_type"], "dwelling": row["dwelling"],
        "type_guessed": bool(row["type_guessed"]),
        "types": sorted(scoring.pattern_of_type()),
        "is_bookable": None if row["is_bookable"] is None else bool(row["is_bookable"]),
        "is_bookable_guessed": bool(row["is_bookable_guessed"]),
        "score": row["score"],
        "checks": [dict(c) for c in score.checks],
        "status": row["status"],
        "required_missing": list(score.required_missing),
        "missing": score.missing,
        "locations": _locations_view(conn, row),
        "owner": None if owner is None else {"id": owner["id"], "email": owner["email"], "phone": owner["phone"]},
        "rules": [{"id": r["id"], "link_id": r["link_id"], "name": r["name"], "type": r["type"],
                   "subtype": r["subtype"], "description": r["description"], "amount": _money(r["value_cents"]),
                   "value": r["value_text"] if r["type"] == "policy" else None,
                   "weekly": r["type"] == "pricing" and price_check.is_weekly(r["name"]) and r["frequency"] == "flat",
                   "frequency": r["frequency"], "currency": r["currency"],
                   "season": r["season"], "season_start": r["season_start"], "season_end": r["season_end"],
                   "min_days": r["min_days"], "max_days": r["max_days"],
                   "check_in_time": r["check_in_time"], "check_out_time": r["check_out_time"],
                   "blocked_start": r["blocked_start"], "blocked_end": r["blocked_end"],
                   "kind": r["price_kind"] or _kind_of_unmarked(r),
                   "shared_by": shared_count(conn, ws, r["external_id"])}
                  for r in linked],
        "other_rules": [r for r in others if r["id"] not in linked_ids],
        "frequencies": list(PRICE_FREQUENCIES),
        "resources": _resource_tree(conn, ws, _listing_resource_ids(conn, row)),
        "amenity_catalog": [{"key": a["key"], "name": a["name"], "counted": bool(a.get("counted")),
                             "details": a.get("details") or {}} for a in sorted(AMENITY_SPEC.values(), key=lambda a: a["name"])],
        "policy_kinds": list(POLICY_KINDS),
        "space_subkinds": list(SPACE_SUBKINDS),
        "photos": _photos(conn, row),
        "people": people(conn, ws),
        "people_history": people_history(conn, ws),
        "links": links,
        "fixes": _fixes(linked, score.checks) + [
            {"section": "links", "text": f"{link['name']}: {link['reason']}"} for link in links if link["broken"]
        ],
        "history": _history(conn, listing_id),
    }


def _link_rows(conn: sqlite3.Connection, listing: sqlite3.Row) -> list[dict[str, Any]]:
    """Every link from this listing: rates and policies, photos, spaces and resources.

    A link is broken when the record it points to is gone, or a photo has no address.
    Read only. Nothing is changed here; the Links section shows what is wrong.
    """
    ws, ext = listing["workspace_id"], listing["external_id"]
    out: list[dict[str, Any]] = []
    for r in conn.execute(
        "SELECT r.target_external_id AS ext, ru.name, ru.type FROM relationships r "
        "LEFT JOIN rules ru ON ru.workspace_id = r.workspace_id AND ru.external_id = r.target_external_id "
        "WHERE r.workspace_id = ? AND r.source_type = 'listing' AND r.source_external_id = ? "
        "AND r.target_type = 'rule' ORDER BY r.id", (ws, ext)).fetchall():
        if r["name"] is None:
            out.append({"kind": "Rate or policy", "name": r["ext"], "broken": True,
                        "reason": "the rate or policy it points to is missing"})
        else:
            kind = {"policy": "Policy", "pricing": "Rate"}.get(r["type"], "Other rule")
            out.append({"kind": kind, "name": r["name"], "broken": False, "reason": None})
    for r in conn.execute(
        "SELECT r.target_external_id AS ext, res.name, res.parent_id FROM relationships r "
        "LEFT JOIN resources res ON res.workspace_id = r.workspace_id AND res.external_id = r.target_external_id "
        "WHERE r.workspace_id = ? AND r.source_type = 'listing' AND r.source_external_id = ? "
        "AND r.target_type = 'resource' ORDER BY r.id", (ws, ext)).fetchall():
        if r["name"] is None:
            out.append({"kind": "Resource", "name": r["ext"], "broken": True,
                        "reason": "the resource or space it points to is missing"})
        else:
            out.append({"kind": "Space" if r["parent_id"] is not None else "Resource", "name": r["name"],
                        "broken": False, "reason": None})
    for r in conn.execute(
        "SELECT r.source_external_id AS ext, f.name, f.url FROM relationships r "
        "LEFT JOIN files f ON f.workspace_id = r.workspace_id AND f.external_id = r.source_external_id "
        "WHERE r.workspace_id = ? AND r.source_type = 'file' AND r.target_type = 'listing' "
        "AND r.target_external_id = ? ORDER BY r.id", (ws, ext)).fetchall():
        if r["url"] is None and r["name"] is None:
            out.append({"kind": "Photo", "name": r["ext"], "broken": True, "reason": "the photo file is missing"})
        elif not r["url"]:
            out.append({"kind": "Photo", "name": r["name"] or r["ext"], "broken": True, "reason": "the photo has no address"})
        else:
            out.append({"kind": "Photo", "name": r["name"] or r["url"], "broken": False, "reason": None})
    return out


def _fixes(linked: list[sqlite3.Row], checks: list[dict[str, Any]]) -> list[dict[str, str]]:
    """Things that are wrong rather than missing, by dashboard section. They make the section show 'fix'."""
    out: list[dict[str, str]] = []
    cancellations = [r for r in linked if r["type"] == "policy" and r["subtype"] == "cancellation"
                     and not is_dated_cancellation(r)]
    if len(cancellations) > 1:
        out.append({"section": "policies", "text": f"{len(cancellations)} cancellation policies: choose one"})
    for r in linked:
        for key in ("check_in_time", "check_out_time"):
            if r[key] and clock.to_24h(r[key])[1] == clock.UNREADABLE:
                out.append({"section": "policies", "text": f"{r['name']}: {key.replace('_', ' ')} '{r[key]}' "
                                                           f"cannot be read as a time"})
    for r in linked:
        if r["type"] == "pricing" and price_check.is_weekly(r["name"]) and r["frequency"] == "flat":
            out.append({"section": "pricing", "text": f"{r['name']}: weekly price stored as one charge"})
    return out


def workspaces(conn: sqlite3.Connection, search: str = "", not_ready: bool = False,
               offset: int = 0, limit: int = 50) -> dict[str, Any]:
    pattern = f"%{search.strip()}%"
    having = "HAVING ready < total" if not_ready else ""
    base = (
        "SELECT w.id, w.name, "
        "(SELECT COALESCE(country_code, country_text, '') FROM locations WHERE owner_type = 'workspace' "
        " AND owner_id = w.id ORDER BY id LIMIT 1) AS country, "
        "COALESCE(SUM(l.status = 'ready'), 0) AS ready, COUNT(l.id) AS total, "
        "COALESCE(ROUND(AVG(l.score)), 0) AS average "
        "FROM workspaces w LEFT JOIN listings l ON l.workspace_id = w.id "
        "WHERE w.name LIKE ? GROUP BY w.id " + having)
    total = len(conn.execute(base, (pattern,)).fetchall())
    rows = conn.execute(base + " ORDER BY w.name, w.id LIMIT ? OFFSET ?", (pattern, limit, offset)).fetchall()
    open_checks = price_check.by_workspace(price_check.find_flags(conn))
    items = [{**dict(r), "price_check": open_checks.get(r["id"], 0)} for r in rows]
    return {"total": total, "offset": offset, "limit": limit, "items": items,
            "totals": _workspace_totals(conn, open_checks)}


def _workspace_totals(conn: sqlite3.Connection, open_checks: dict[int, int]) -> dict[str, int]:
    """Counts across every business, not only the page or search shown. Read only."""
    row = conn.execute(
        "SELECT (SELECT COUNT(*) FROM workspaces) AS businesses, COUNT(l.id) AS listings, "
        "COALESCE(SUM(l.status = 'ready'), 0) AS ready FROM listings l").fetchone()
    return {"businesses": row["businesses"], "listings": row["listings"], "ready": row["ready"],
            "to_check": sum(open_checks.values())}


def price_check_page(conn: sqlite3.Connection, workspace_id: int | None = None) -> dict[str, Any]:
    """Open price flags, one section per workspace. Read only."""
    flags = price_check.find_flags(conn, workspace_id)
    sections: dict[int, dict[str, Any]] = {}
    for f in flags:
        sec = sections.setdefault(f["workspace_id"], {"id": f["workspace_id"], "name": f["workspace_name"], "items": []})
        sec["items"].append(f)
    return {"total": len(flags), "sections": list(sections.values()),
            "titles": price_check.FLAG_TITLES}


def workspace_detail(conn: sqlite3.Connection, workspace_id: int) -> dict[str, Any]:
    """The workspace header: counts, people and photo totals. The listings themselves come from workspace_listings."""
    ws = conn.execute("SELECT id, name FROM workspaces WHERE id = ?", (workspace_id,)).fetchone()
    if ws is None:
        raise NotFound(f"there is no workspace {workspace_id}")
    totals = conn.execute(
        "SELECT COUNT(*) AS total, COALESCE(SUM(status = 'ready'), 0) AS ready, "
        "COALESCE(ROUND(AVG(score)), 0) AS average FROM listings WHERE workspace_id = ?", (workspace_id,)).fetchone()
    return {"id": ws["id"], "name": ws["name"], "country": _country(conn, workspace_id),
            "ready": totals["ready"], "total": totals["total"], "average": totals["average"],
            "people": people(conn, workspace_id), "people_history": people_history(conn, workspace_id),
            "photos": _photo_counts(conn, workspace_id)}


LISTING_PAGE_SIZE = 24
STRIP_WINDOW = 3


def workspace_listings(conn: sqlite3.Connection, workspace_id: int, search: str = "", status: str = "all",
                       listing_type: str = "", offset: int = 0, limit: int = LISTING_PAGE_SIZE,
                       around: int | None = None, window: int = STRIP_WINDOW) -> dict[str, Any]:
    """One page of a workspace's listings, filtered on the server: by name, status and type.

    around=<listing id> returns the listings next to that one in name order (for the strip at the bottom of a
    listing), `window` on each side. Filters are not used with around.
    """
    if conn.execute("SELECT 1 FROM workspaces WHERE id = ?", (workspace_id,)).fetchone() is None:
        raise NotFound(f"there is no workspace {workspace_id}")
    types = [r["listing_type"] for r in conn.execute(
        "SELECT DISTINCT listing_type FROM listings WHERE workspace_id = ? AND listing_type IS NOT NULL "
        "ORDER BY listing_type", (workspace_id,))]
    where = ["workspace_id = ?"]
    args: list[Any] = [workspace_id]
    if around is not None:
        current = conn.execute("SELECT id, name FROM listings WHERE id = ? AND workspace_id = ?",
                               (around, workspace_id)).fetchone()
        if current is None:
            raise NotFound("that listing is not in this workspace")
        position = conn.execute(
            "SELECT COUNT(*) FROM listings WHERE workspace_id = ? AND (name < ? OR (name = ? AND id < ?))",
            (workspace_id, current["name"], current["name"], current["id"])).fetchone()[0]
        offset = max(0, position - window)
        limit = 2 * window + 1
    else:
        if search.strip():
            where.append("name LIKE ?")
            args.append(f"%{search.strip()}%")
        if status == "ready":
            where.append("status = 'ready'")
        elif status == "not_ready":
            where.append("status != 'ready'")
        if listing_type:
            where.append("listing_type = ?")
            args.append(listing_type)
    clause = " AND ".join(where)
    total = conn.execute(f"SELECT COUNT(*) FROM listings WHERE {clause}", args).fetchone()[0]
    rows = conn.execute(f"SELECT id, name, listing_type, category, dwelling, status, score, missing_json, external_id FROM listings "
                        f"WHERE {clause} ORDER BY name, id LIMIT ? OFFSET ?", [*args, limit, offset]).fetchall()
    items = []
    for row in rows:
        cover = conn.execute(
            "SELECT f.url FROM relationships r JOIN files f ON f.workspace_id = r.workspace_id "
            "AND f.external_id = r.source_external_id WHERE r.workspace_id = ? AND r.source_type = 'file' "
            "AND r.role = 'cover' AND r.target_type = 'listing' AND r.target_external_id = ? "
            "AND f.permission = 'allowed'", (workspace_id, row["external_id"])).fetchone()
        items.append({"id": row["id"], "name": row["name"], "listing_type": row["listing_type"],
                      "category": row["category"], "dwelling": row["dwelling"],
                      "status": row["status"], "score": row["score"],
                      "top_missing": json.loads(row["missing_json"] or "[]")[:3],
                      "cover_url": cover["url"] if cover else None})
    return {"total": total, "offset": offset, "limit": limit, "items": items, "types": types}


def _photo_counts(conn: sqlite3.Connection, workspace_id: int) -> dict[str, int]:
    counts = {"not_set": 0, "allowed": 0, "not_allowed": 0}
    for row in conn.execute(
            "SELECT permission, COUNT(*) AS n FROM files WHERE workspace_id = ? AND drop_kind IS NULL GROUP BY permission",
            (workspace_id,)):
        counts[row["permission"] or "not_set"] = row["n"]
    return counts


# ---------- writing: the undo log ----------

class _Ops:
    """Records each change so it can be reversed. Every change goes through the shared save path."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn
        self.ops: list[dict[str, Any]] = []

    def set(self, table: str, row_id: int, values: dict[str, Any]) -> None:
        columns = store._columns(self.conn, table)
        old = {}
        for name in values:
            if name not in columns:
                raise EditError(f"'{name}' is not a field of {table}")
            old[name] = self.conn.execute(f"SELECT {name} FROM {table} WHERE id = ?", (row_id,)).fetchone()[0]
        if len(values) == 1:
            (name, value), = values.items()
            store.set_by_hand(self.conn, table, row_id, name, value)
        else:
            store.set_many_by_hand(self.conn, table, row_id, values)
        self.ops.append({"op": "set", "table": table, "row_id": row_id, "old": old, "new": values})

    def insert(self, table: str, values: dict[str, Any]) -> int:
        row_id = store.insert(self.conn, table, values, source_kind="me")
        self.ops.append({"op": "insert", "table": table, "row_id": row_id})
        return row_id

    def delete(self, table: str, row_id: int) -> None:
        row = dict(self.conn.execute(f"SELECT * FROM {table} WHERE id = ?", (row_id,)).fetchone())
        children = []
        if table == "resources":
            for a in self.conn.execute("SELECT * FROM amenities WHERE resource_id = ?", (row_id,)).fetchall():
                children.append({"table": "amenities", "values": {k: v for k, v in dict(a).items() if k != "id"}})
            kids = self.conn.execute("SELECT COUNT(*) FROM resources WHERE parent_id = ?", (row_id,)).fetchone()[0]
            if kids:
                raise EditError("this room has rooms inside it; remove those first")
        self.conn.execute(f"DELETE FROM {table} WHERE id = ?", (row_id,))
        # People keep their id, so later undo steps can still find them.
        keep_id = table == "identities"
        self.ops.append({"op": "delete", "table": table,
                         "values": {k: v for k, v in row.items() if k != "id" or keep_id}, "children": children})


def _record(conn: sqlite3.Connection, listing_id: int, summary: str, ops: list[dict[str, Any]]) -> None:
    conn.execute("INSERT INTO history (listing_id, changed_utc, snapshot_json, note) VALUES (?, ?, ?, ?)",
                 (listing_id, store.utc_now(), json.dumps({"undone": False, "ops": ops}), summary))
    store.insert(conn, "activity_log", {
        "created_local": store.local_now(), "created_utc": store.utc_now(), "action": "edit",
        "listing_id": listing_id, "message": summary})


def _change(conn: sqlite3.Connection, listing_id: int, summary: str,
            action: Callable[[_Ops], None]) -> dict[str, Any]:
    """Run one change as one group: all of it is saved, or none of it is."""
    row = _listing(conn, listing_id)
    ops = _Ops(conn)
    try:
        with store._tx(conn):
            action(ops)
            _record(conn, listing_id, summary, ops.ops)
            scoring.refresh_workspace(conn, row["workspace_id"])
    except sqlite3.IntegrityError as error:
        raise EditError(f"the database would not accept that: {_plain(error)}") from error
    except ValueError as error:
        raise EditError(str(error)) from error
    conn.commit()
    return listing_detail(conn, listing_id)


def _plain(error: Exception) -> str:
    text = str(error)
    if "CHECK constraint failed" in text and "latitude" in text:
        return "latitude and longitude must be filled in together"
    return text


def undo_last(conn: sqlite3.Connection, listing_id: int) -> dict[str, Any]:
    row = _listing(conn, listing_id)
    entries = conn.execute("SELECT id, snapshot_json, note FROM history WHERE listing_id = ? ORDER BY id DESC",
                           (listing_id,)).fetchall()
    target = next((e for e in entries if not json.loads(e["snapshot_json"]).get("undone")), None)
    if target is None:
        raise EditError("there is nothing to undo for this listing")
    snapshot = json.loads(target["snapshot_json"])
    with store._tx(conn):
        for op in reversed(snapshot["ops"]):
            _undo_op(conn, op)
        snapshot["undone"] = True
        conn.execute("UPDATE history SET snapshot_json = ? WHERE id = ?", (json.dumps(snapshot), target["id"]))
        store.insert(conn, "activity_log", {
            "created_local": store.local_now(), "created_utc": store.utc_now(), "action": "undo",
            "listing_id": listing_id, "message": f"undone: {target['note']}"})
        scoring.refresh_workspace(conn, row["workspace_id"])
    conn.commit()
    return listing_detail(conn, listing_id)


def _undo_op(conn: sqlite3.Connection, op: dict[str, Any]) -> None:
    if op["op"] == "set":
        table, row_id = op["table"], op["row_id"]
        if len(op["old"]) == 1:
            (name, value), = op["old"].items()
            store.set_by_hand(conn, table, row_id, name, value)
        else:
            store.set_many_by_hand(conn, table, row_id, op["old"])
    elif op["op"] == "insert":
        conn.execute(f"DELETE FROM {op['table']} WHERE id = ?", (op["row_id"],))
    elif op["op"] == "delete":
        new_id = store.insert(conn, op["table"], op["values"], source_kind="me")
        for child in op["children"]:
            values = dict(child["values"])
            if op["table"] == "resources":
                values["resource_id"] = new_id
            store.insert(conn, child["table"], values, source_kind="me")


# ---------- the edits ----------

def _text(value: Any, field: str, allow_empty: bool = False) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise EditError(f"{field} must be text")
    text = value.strip()
    if not text and not allow_empty:
        raise EditError(f"{field} cannot be empty")
    return text


def _money_cents(amount: Any) -> int:
    try:
        d = Decimal(str(amount).strip().replace(",", ""))
    except (InvalidOperation, ValueError):
        raise EditError("the price must be a number of dollars, for example 400 or 399.50")
    if d < 0:
        raise EditError("the price cannot be negative")
    if d.as_tuple().exponent < -2 and d != d.quantize(Decimal("0.01")):
        raise EditError("the price can have at most two decimal places (cents)")
    return int((d * 100).to_integral_value())


def set_listing_fields(conn: sqlite3.Connection, listing_id: int, values: dict[str, Any]) -> dict[str, Any]:
    row = _listing(conn, listing_id)
    clean: dict[str, Any] = {}
    for field, value in values.items():
        if field in LISTING_TEXT_FIELDS:
            clean[field] = _text(value, field.capitalize(), allow_empty=field == "description")
            if field == "name" and not clean[field]:
                raise EditError("the name cannot be empty")
        elif field == "listing_type":
            if value not in scoring.pattern_of_type():
                raise EditError(f"'{value}' is not one of the team's types")
            clean[field] = value
        elif field == "is_bookable":
            if not isinstance(value, bool):
                raise EditError("bookable must be yes or no")
            clean[field] = int(value)
        else:
            raise EditError(f"'{field}' cannot be changed here")
    if not clean:
        return listing_detail(conn, listing_id)
    summary = f"listing '{row['name']}': " + ", ".join(
        f"{k.replace('_', ' ')} set" for k in clean)
    return _change(conn, listing_id, summary, lambda ops: ops.set("listings", listing_id, clean))


POINT_ROLES = tuple(contract.load_accepted()["listing_location_role"])
POINT_ROLE_NAMES = {"meeting_point": "Meeting point", "pickup": "Pickup", "dropoff": "Dropoff"}


def _clean_place(values: dict[str, Any]) -> dict[str, Any]:
    """Checks an address and coordinates. Latitude and longitude come together or not at all."""
    lat, lon = values.get("latitude"), values.get("longitude")
    if (lat is None) != (lon is None):
        raise EditError("latitude and longitude must be filled in together, or both left empty")
    for name, value, limit in (("latitude", lat, 90), ("longitude", lon, 180)):
        if value is None:
            continue
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise EditError(f"{name} must be a number")
        if abs(value) > limit:
            raise EditError(f"{name} is outside the range of the world")
    return {"address": _text(values.get("address"), "Address", allow_empty=True), "latitude": lat, "longitude": lon}


def _place(row: sqlite3.Row) -> dict[str, Any]:
    return {"id": row["id"], "role": row["role"], "address": row["address"], "city": row["city"],
            "country_code": row["country_code"], "latitude": row["latitude"], "longitude": row["longitude"],
            "imported_latitude": row["imported_latitude"], "imported_longitude": row["imported_longitude"]}


def _linked_resources(conn: sqlite3.Connection, listing: sqlite3.Row) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT res.* FROM relationships r JOIN resources res ON res.workspace_id = r.workspace_id "
        "AND res.external_id = r.target_external_id WHERE r.workspace_id = ? AND r.source_type = 'listing' "
        "AND r.source_external_id = ? AND r.target_type = 'resource' ORDER BY res.id",
        (listing["workspace_id"], listing["external_id"])).fetchall()


def _place_of(conn: sqlite3.Connection, owner_type: str, owner_id: int) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM locations WHERE owner_type = ? AND owner_id = ? ORDER BY id LIMIT 1",
                        (owner_type, owner_id)).fetchone()


def _locations_view(conn: sqlite3.Connection, row: sqlite3.Row) -> dict[str, Any]:
    head = _place_of(conn, "workspace", row["workspace_id"])
    resources = []
    for res in _linked_resources(conn, row):
        loc = _place_of(conn, "resource", res["id"])
        resources.append({"id": res["id"], "name": res["name"], "kind": res["kind"], "subkind": res["subkind"],
                          "location": None if loc is None else _place(loc)})
    points = [_place(r) for r in conn.execute(
        "SELECT * FROM locations WHERE owner_type = 'listing' AND owner_id = ? ORDER BY id", (row["id"],))]
    return {"head_office": None if head is None else _place(head), "resources": resources,
            "points": points, "roles": [{"value": r, "name": POINT_ROLE_NAMES[r]} for r in POINT_ROLES]}


def _set_place(ops: _Ops, conn: sqlite3.Connection, owner_type: str, owner_id: int, clean: dict[str, Any]) -> None:
    loc = _place_of(conn, owner_type, owner_id)
    if loc is None:
        ops.insert("locations", {"owner_type": owner_type, "owner_id": owner_id, "role": None, **clean})
    else:
        ops.set("locations", loc["id"], clean)


def set_head_office(conn: sqlite3.Connection, listing_id: int, values: dict[str, Any]) -> dict[str, Any]:
    """The business's own location. It applies to every listing in the workspace. Undo is kept on this listing."""
    row = _listing(conn, listing_id)
    clean = _clean_place(values)
    summary = f"listing '{row['name']}': business head office location set (applies to every listing in this workspace)"
    return _change(conn, listing_id, summary,
                   lambda ops: _set_place(ops, conn, "workspace", row["workspace_id"], clean))


def set_resource_location(conn: sqlite3.Connection, listing_id: int, resource_id: int,
                          values: dict[str, Any]) -> dict[str, Any]:
    row = _listing(conn, listing_id)
    res = next((r for r in _linked_resources(conn, row) if r["id"] == resource_id), None)
    if res is None:
        raise NotFound("that villa, car or boat is not used by this listing")
    clean = _clean_place(values)
    summary = f"listing '{row['name']}': location of '{res['name']}' set"
    return _change(conn, listing_id, summary, lambda ops: _set_place(ops, conn, "resource", res["id"], clean))


def _point(conn: sqlite3.Connection, listing_id: int, point_id: int) -> sqlite3.Row:
    point = conn.execute("SELECT * FROM locations WHERE id = ? AND owner_type = 'listing' AND owner_id = ?",
                         (point_id, listing_id)).fetchone()
    if point is None:
        raise NotFound("that guest point is not on this listing")
    return point


def _role(value: Any) -> str:
    if value not in POINT_ROLES:
        raise EditError("a guest point is a meeting point, a pickup or a dropoff")
    return value


def add_point(conn: sqlite3.Connection, listing_id: int, role: str, values: dict[str, Any]) -> dict[str, Any]:
    row = _listing(conn, listing_id)
    role = _role(role)
    clean = _clean_place(values)
    summary = f"listing '{row['name']}': guest point ({POINT_ROLE_NAMES[role].lower()}) added"
    return _change(conn, listing_id, summary, lambda ops: ops.insert(
        "locations", {"owner_type": "listing", "owner_id": listing_id, "role": role, **clean}))


def edit_point(conn: sqlite3.Connection, listing_id: int, point_id: int, values: dict[str, Any]) -> dict[str, Any]:
    row = _listing(conn, listing_id)
    point = _point(conn, listing_id, point_id)
    changes = _clean_place(values)
    if "role" in values:
        changes["role"] = _role(values["role"])
    changes = {k: v for k, v in changes.items() if point[k] != v}
    if not changes:
        return listing_detail(conn, listing_id)
    summary = f"listing '{row['name']}': guest point ({POINT_ROLE_NAMES[point['role']].lower()}) edited"
    return _change(conn, listing_id, summary, lambda ops: ops.set("locations", point_id, changes))


def remove_point(conn: sqlite3.Connection, listing_id: int, point_id: int) -> dict[str, Any]:
    row = _listing(conn, listing_id)
    point = _point(conn, listing_id, point_id)
    summary = f"listing '{row['name']}': guest point ({POINT_ROLE_NAMES[point['role']].lower()}) removed"
    return _change(conn, listing_id, summary, lambda ops: ops.delete("locations", point_id))


def copy_resource_as_meeting_point(conn: sqlite3.Connection, listing_id: int, resource_id: int) -> dict[str, Any]:
    """A new meeting point with the villa's or car's own location. Nothing is created unless this is asked for."""
    row = _listing(conn, listing_id)
    res = next((r for r in _linked_resources(conn, row) if r["id"] == resource_id), None)
    if res is None:
        raise NotFound("that villa, car or boat is not used by this listing")
    loc = _place_of(conn, "resource", res["id"])
    if loc is None or (loc['address'] is None and loc['latitude'] is None):
        raise EditError(f"'{res['name']}' has no location of its own yet. Fill in its 'Where it is' first")
    values = {"owner_type": "listing", "owner_id": listing_id, "role": "meeting_point", "address": loc["address"],
              "city": loc["city"], "country_code": loc["country_code"], "country_text": loc["country_text"],
              "latitude": loc["latitude"], "longitude": loc["longitude"]}
    summary = f"listing '{row['name']}': meeting point copied from the location of '{res['name']}'"
    return _change(conn, listing_id, summary, lambda ops: ops.insert("locations", values))


def set_owner(conn: sqlite3.Connection, listing_id: int, values: dict[str, Any]) -> dict[str, Any]:
    row = _listing(conn, listing_id)
    email = _text(values.get("email"), "Email", allow_empty=True) or None
    phone = _text(values.get("phone"), "Phone", allow_empty=True) or None
    if email and not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email):
        raise EditError("the email does not look like an email address")

    def action(ops: _Ops) -> None:
        owner = conn.execute("SELECT id FROM identities WHERE workspace_id = ? AND relation = 'owner' ORDER BY id "
                             "LIMIT 1", (row["workspace_id"],)).fetchone()
        if owner is None:
            owner_id = ops.insert("identities", {"workspace_id": row["workspace_id"], "relation": "owner",
                                                 "email": None, "phone": None, "display_name": None})
        else:
            owner_id = owner["id"]
        ops.set("identities", owner_id, {"email": email, "phone": phone})

    return _change(conn, listing_id, f"listing '{row['name']}': owner contact set", action)


def add_price_rule(conn: sqlite3.Connection, listing_id: int, amount: Any, frequency: str,
                   name: str = "Rate", season_start: Any = None, season_end: Any = None, min_days: Any = None,
                   kind: str = "rate", description: Any = None, scope: str | None = None,
                   week_days: str | None = None) -> dict[str, Any]:
    """A price for this listing: a rate for a season (with dates) or an extra fee (charged when `description` says)."""
    row = _listing(conn, listing_id)
    cents = _money_cents(amount)
    if frequency not in PRICE_FREQUENCIES:
        raise EditError(f"'{frequency}' is not a way to charge a price. Use one of: {', '.join(PRICE_FREQUENCIES)}")
    if kind not in ("rate", "fee"):
        raise EditError("a price is either a rate or a fee")
    if scope not in (None, "default", "weekend", "season", "dates"):
        raise EditError("a price is a default, a weekend price, a season or a price for certain dates")
    start, end = _date(season_start, "The first day of the season"), _date(season_end, "The last day of the season")
    _check_range(start, end, "the season")
    nights = _whole(min_days, "The minimum stay", 1, 365)
    external = f"me_{uuid.uuid4().hex[:10]}"
    label = (name or "Rate").strip() or "Rate"
    text = _text(description, "The charged-when line", allow_empty=True) or None

    def action(ops: _Ops) -> None:
        rule_id = ops.insert("rules", {
            "workspace_id": row["workspace_id"], "external_id": external, "name": label,
            "type": "pricing", "value_text": str(cents), "value_cents": cents, "currency": "USD",
            "frequency": frequency, "season_start": start, "season_end": end, "min_days": nights,
            "description": text, "price_kind": kind, "price_scope": scope, "applicable_week_days": week_days,
            "created_utc": store.utc_now(), "updated_utc": store.utc_now()})
        ops.insert("relationships", _link_values(row, external))
        return rule_id

    what = "fee" if kind == "fee" else "rate"
    return _change(conn, listing_id, f"{what} '{label}' added to '{row['name']}': {cents / 100:.2f} USD {frequency}", action)


def add_policy(conn: sqlite3.Connection, listing_id: int, kind: str, name: str, value: str,
               description: str) -> dict[str, Any]:
    """Add a policy of one kind and link it to the listing."""
    row = _listing(conn, listing_id)
    if kind not in POLICY_KINDS:
        raise EditError(f"'{kind}' is not a policy kind. Use one of: {', '.join(POLICY_KINDS)}")
    text_name = _text(name, "The policy name", allow_empty=True) or POLICY_KIND_NAMES[kind]
    text_value = _text(value, "The value", allow_empty=True) or None
    if kind == "cancellation" and text_value not in (None, "flexible", "moderate", "strict"):
        raise EditError("the cancellation policy must be Flexible, Moderate or Strict")
    if kind == "damage":
        try:
            amount = Decimal((text_value or "").replace(",", ""))
        except InvalidOperation as error:
            raise EditError("the deposit must be an amount in dollars, for example 500") from error
        if amount < 0:
            raise EditError("the deposit cannot be negative")
        text_value = f"{amount.quantize(Decimal('0.01'))}"
    text_description = _text(description, "The description", allow_empty=True) or None
    external = f"me_{uuid.uuid4().hex[:10]}"

    def action(ops: _Ops) -> None:
        ops.insert("rules", {
            "workspace_id": row["workspace_id"], "external_id": external, "name": text_name,
            "type": "policy", "subtype": kind, "value_text": text_value, "description": text_description,
            "created_utc": store.utc_now(), "updated_utc": store.utc_now()})
        ops.insert("relationships", _link_values(row, external))

    return _change(conn, listing_id, f"listing '{row['name']}': {POLICY_KIND_NAMES[kind].lower()} added",
                   action)


def add_cancellation_policy(conn: sqlite3.Connection, listing_id: int, description: str) -> dict[str, Any]:
    row = _listing(conn, listing_id)
    text = _text(description, "The cancellation policy") or ""
    external = f"me_{uuid.uuid4().hex[:10]}"

    def action(ops: _Ops) -> None:
        ops.insert("rules", {
            "workspace_id": row["workspace_id"], "external_id": external, "name": "Cancellation policy",
            "type": "policy", "subtype": "cancellation", "description": text,
            "created_utc": store.utc_now(), "updated_utc": store.utc_now()})
        ops.insert("relationships", _link_values(row, external))

    return _change(conn, listing_id, f"listing '{row['name']}': cancellation policy added", action)


def _link_values(listing: sqlite3.Row, rule_external_id: str) -> dict[str, Any]:
    return {"workspace_id": listing["workspace_id"], "source_type": "listing",
            "source_external_id": listing["external_id"], "target_type": "rule",
            "target_external_id": rule_external_id}


def link_rule(conn: sqlite3.Connection, listing_id: int, rule_id: int) -> dict[str, Any]:
    row = _listing(conn, listing_id)
    rule = conn.execute("SELECT * FROM rules WHERE id = ? AND workspace_id = ?", (rule_id, row["workspace_id"])).fetchone()
    if rule is None:
        raise NotFound("that rule is not in this workspace")
    if conn.execute("SELECT 1 FROM relationships WHERE workspace_id = ? AND source_type = 'listing' "
                    "AND source_external_id = ? AND target_type = 'rule' AND target_external_id = ?",
                    (row["workspace_id"], row["external_id"], rule["external_id"])).fetchone():
        raise EditError("that price or policy is already on this listing")
    return _change(conn, listing_id, f"listing '{row['name']}': rule '{rule['name']}' linked",
                   lambda ops: ops.insert("relationships", _link_values(row, rule["external_id"])))


def _open_flag(conn: sqlite3.Connection, listing_id: int, rule_id: int | None, link_id: int | None,
               flag: str) -> dict[str, Any]:
    """The open flag this action is about. Refused if the price is not flagged (any more)."""
    row = _listing(conn, listing_id)
    if flag not in price_check.FLAGS:
        raise EditError(f"'{flag}' is not a price check flag")
    for item in price_check.find_flags(conn, row["workspace_id"]):
        if item["listing_id"] == listing_id and item["flag"] == flag and (
                (rule_id is not None and item["rule_id"] == rule_id) or (link_id is not None and item["link_id"] == link_id)):
            return item
    raise EditError("this price is not flagged any more, so there is nothing to check")


def keep_price_flag(conn: sqlite3.Connection, listing_id: int, rule_id: int, flag: str) -> dict[str, Any]:
    """Mark a flagged price as checked. It is never flagged again for this listing. Undoable."""
    item = _open_flag(conn, listing_id, rule_id, None, flag)
    now = store.utc_now()
    return _change(conn, listing_id,
                   f"price check: kept '{item['rule_name']}' ({price_check.FLAG_TITLES[flag].lower()})",
                   lambda ops: ops.insert("price_checks", {
                       "listing_id": listing_id, "rule_id": rule_id, "flag": flag, "checked_utc": now}))


def merge_duplicate(conn: sqlite3.Connection, listing_id: int, link_id: int) -> dict[str, Any]:
    """Remove a possible duplicate rate from this listing. The rule named after the listing stays. Undoable."""
    item = _open_flag(conn, listing_id, None, link_id, "possible_duplicate")
    summary = (f"price check: duplicate '{item['rule_name']}' merged away from this listing; "
               f"'{item['keeper_name']}' kept")
    return _change(conn, listing_id, summary, lambda ops: ops.delete("relationships", link_id))


def unlink_rule(conn: sqlite3.Connection, listing_id: int, link_id: int) -> dict[str, Any]:
    row = _listing(conn, listing_id)
    link = conn.execute("SELECT * FROM relationships WHERE id = ? AND workspace_id = ? AND source_type = 'listing' "
                        "AND source_external_id = ?", (link_id, row["workspace_id"], row["external_id"])).fetchone()
    if link is None:
        raise NotFound("that rule is not linked to this listing")
    return _change(conn, listing_id, f"listing '{row['name']}': a rule unlinked",
                   lambda ops: ops.delete("relationships", link["id"]))


# ---------- photos ----------

PHOTO_PERMISSIONS = ("allowed", "not_allowed")
PERMISSION_TEXT = {"allowed": "allowed for launch", "not_allowed": "not allowed"}
# Links from Airbnb (and its image host) are never allowed for launch (SPEC 7.5).
AIRBNB_HOSTS = ("airbnb", "muscache.com")


def _photos(conn: sqlite3.Connection, listing: sqlite3.Row) -> list[dict[str, Any]]:
    """The photos linked to this listing: the cover first, then the rest in the order they were added."""
    rows = conn.execute(
        "SELECT f.id AS file_id, f.name, f.url, f.permission, r.id AS link_id, r.role "
        "FROM relationships r JOIN files f ON f.workspace_id = r.workspace_id AND f.external_id = r.source_external_id "
        "WHERE r.workspace_id = ? AND r.source_type = 'file' AND r.target_type = 'listing' "
        "AND r.target_external_id = ? ORDER BY (r.role = 'cover') DESC, f.id",
        (listing["workspace_id"], listing["external_id"])).fetchall()
    return [{"id": r["file_id"], "link_id": r["link_id"], "name": r["name"], "url": r["url"],
             "permission": r["permission"], "cover": r["role"] == "cover"} for r in rows]


def _photo_link(conn: sqlite3.Connection, listing: sqlite3.Row, file_id: int) -> sqlite3.Row:
    link = conn.execute(
        "SELECT r.id AS link_id, f.id AS file_id, f.external_id, f.name, f.permission, r.role "
        "FROM relationships r JOIN files f ON f.workspace_id = r.workspace_id AND f.external_id = r.source_external_id "
        "WHERE r.workspace_id = ? AND r.source_type = 'file' AND r.target_type = 'listing' "
        "AND r.target_external_id = ? AND f.id = ?",
        (listing["workspace_id"], listing["external_id"], file_id)).fetchone()
    if link is None:
        raise NotFound("that photo is not linked to this listing")
    return link


def _photo_name(url: str) -> str:
    last = unquote(urlsplit(url).path.rsplit("/", 1)[-1]).strip()
    return (last or urlsplit(url).hostname or "photo")[:120]


def photo_permission_for(conn: sqlite3.Connection, url: str) -> str | None:
    """The default for a photo link: Airbnb is never allowed; a link from an approved source is allowed;
    anything else is left Not set (None) until someone decides."""
    host = (urlsplit(url).hostname or "").lower()
    if any(name in host for name in AIRBNB_HOSTS):
        return "not_allowed"
    for (domain,) in conn.execute("SELECT domain FROM approved_photo_sources"):
        if host == domain or host.endswith("." + domain):
            return "allowed"
    return None


# ---------- settings and people ----------

DOMAIN_TEXT = re.compile(r"^[a-z0-9-]+(\.[a-z0-9-]+)+$")
ROLES = tuple(contract.load_accepted()["identity_relation"])
ROLE_NAMES = {"owner": "Owner", "administrator": "Administrator", "manager": "Manager",
              "member": "Member", "viewer": "Viewer"}


def _activity(conn: sqlite3.Connection, action: str, message: str, workspace_id: int | None = None) -> None:
    store.insert(conn, "activity_log", {
        "created_local": store.local_now(), "created_utc": store.utc_now(), "action": action,
        "workspace_id": workspace_id, "message": message, "is_error": 0})


def approved_sources(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    return [{"id": r["id"], "domain": r["domain"]} for r in
            conn.execute("SELECT id, domain FROM approved_photo_sources ORDER BY domain")]


def _domain(value: str) -> str:
    text = value.strip().lower()
    text = re.sub(r"^https?://", "", text).split("/")[0].split("?")[0].split("#")[0].split(":")[0]
    if text.startswith("www."):
        text = text[4:]
    if not DOMAIN_TEXT.match(text):
        raise EditError("a website domain looks like example.com (no https:// and no path)")
    return text


def add_approved_source(conn: sqlite3.Connection, value: str) -> list[dict[str, Any]]:
    domain = _domain(value)
    if conn.execute("SELECT 1 FROM approved_photo_sources WHERE domain = ?", (domain,)).fetchone():
        raise EditError(f"{domain} is already on the list")
    with store._tx(conn):
        store.insert(conn, "approved_photo_sources", {"domain": domain, "created_utc": store.utc_now()})
        _activity(conn, "settings", f"approved photo source added: {domain}")
    conn.commit()
    return approved_sources(conn)


def remove_approved_source(conn: sqlite3.Connection, source_id: int) -> list[dict[str, Any]]:
    row = conn.execute("SELECT domain FROM approved_photo_sources WHERE id = ?", (source_id,)).fetchone()
    if row is None:
        raise NotFound("that source is not on the list")
    with store._tx(conn):
        conn.execute("DELETE FROM approved_photo_sources WHERE id = ?", (source_id,))
        _activity(conn, "settings", f"approved photo source removed: {row['domain']}")
    conn.commit()
    return approved_sources(conn)


def allow_all_photos(conn: sqlite3.Connection, workspace_id: int) -> dict[str, Any]:
    """Mark every photo in the workspace that is Not set as allowed. One bulk action: logged, undoable.
    Photos already allowed or not allowed are left as they are."""
    ws = conn.execute("SELECT id, name FROM workspaces WHERE id = ?", (workspace_id,)).fetchone()
    if ws is None:
        raise NotFound(f"there is no workspace {workspace_id}")
    ids = [r["id"] for r in conn.execute(
        "SELECT id FROM files WHERE workspace_id = ? AND permission IS NULL ORDER BY id", (workspace_id,))]
    if not ids:
        return {"action_id": None, "photos": 0, "listings": 0}
    marks = ",".join("?" * len(ids))
    listings = conn.execute(
        f"SELECT COUNT(DISTINCT r.target_external_id) FROM relationships r JOIN files f "
        f"ON f.workspace_id = r.workspace_id AND f.external_id = r.source_external_id "
        f"WHERE r.source_type = 'file' AND r.target_type = 'listing' AND f.id IN ({marks})", ids).fetchone()[0]
    with store._tx(conn), store.score_batch(conn):
        for file_id in ids:
            store.set_by_hand(conn, "files", file_id, "permission", "allowed")
        action_id = store.insert(conn, "bulk_actions", {
            "kind": "photos_allowed", "import_id": None, "source_id": None, "created_utc": store.utc_now(),
            "listing_count": listings, "workspace_count": 1,
            "made_json": json.dumps({"files": [[file_id, None] for file_id in ids]})})
        _activity(conn, "bulk action", f"bulk action {action_id}: {len(ids)} photos in '{ws['name']}' "
                                       f"marked allowed for launch", workspace_id)
    conn.commit()
    return {"action_id": action_id, "photos": len(ids), "listings": listings}


def people(conn: sqlite3.Connection, workspace_id: int) -> list[dict[str, Any]]:
    return [{"id": r["id"], "name": r["display_name"] or "", "email": r["email"] or "", "phone": r["phone"] or "",
             "role": r["relation"], "role_name": ROLE_NAMES.get(r["relation"] or "", "")}
            for r in conn.execute("SELECT * FROM identities WHERE workspace_id = ? ORDER BY id", (workspace_id,))]


def _person_changes(values: dict[str, Any], require_all: bool) -> dict[str, Any]:
    changes: dict[str, Any] = {}
    if require_all or "name" in values:
        name = _text(values.get("name"), "Name", allow_empty=True) or ""
        if not name.strip():
            raise EditError("a person needs a name")
        changes["display_name"] = name.strip()
    if require_all or "email" in values:
        email = _text(values.get("email"), "Email", allow_empty=True) or None
        if email and not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email):
            raise EditError("the email does not look like an email address")
        changes["email"] = email
    if require_all or "phone" in values:
        changes["phone"] = _text(values.get("phone"), "Phone", allow_empty=True) or None
    if require_all or "role" in values:
        role = values.get("role")
        if role not in ROLES:
            raise EditError("a person's role is one of: " + ", ".join(ROLE_NAMES[r] for r in ROLES))
        changes["relation"] = role
        changes["grants_json"] = json.dumps([{"relation": role}])
    return changes


def people_history(conn: sqlite3.Connection, workspace_id: int) -> list[dict[str, Any]]:
    return [{"id": r["id"], "changed_utc": r["changed_utc"], "summary": r["note"],
             "undone": bool(json.loads(r["snapshot_json"]).get("undone"))}
            for r in conn.execute(
                "SELECT id, changed_utc, snapshot_json, note FROM workspace_history WHERE workspace_id = ? "
                "ORDER BY id DESC LIMIT 50", (workspace_id,))]


def _people_change(conn: sqlite3.Connection, workspace_id: int, summary: str,
                   action: Callable[[_Ops], None]) -> list[dict[str, Any]]:
    """One change to the people of a workspace. It goes into the workspace history, so it can be undone."""
    ops = _Ops(conn)
    try:
        with store._tx(conn):
            action(ops)
            conn.execute("INSERT INTO workspace_history (workspace_id, changed_utc, snapshot_json, note) "
                         "VALUES (?, ?, ?, ?)",
                         (workspace_id, store.utc_now(), json.dumps({"undone": False, "ops": ops.ops}), summary))
            store.insert(conn, "activity_log", {
                "created_local": store.local_now(), "created_utc": store.utc_now(), "action": "people",
                "workspace_id": workspace_id, "message": summary, "is_error": 0})
            scoring.refresh_workspace(conn, workspace_id)
    except sqlite3.IntegrityError as error:
        raise EditError(f"the database would not accept that: {_plain(error)}") from error
    except ValueError as error:
        raise EditError(str(error)) from error
    conn.commit()
    return people(conn, workspace_id)


def undo_people(conn: sqlite3.Connection, workspace_id: int) -> list[dict[str, Any]]:
    """Reverse the newest people change in this workspace that has not been undone."""
    entries = conn.execute("SELECT id, snapshot_json, note FROM workspace_history WHERE workspace_id = ? "
                           "ORDER BY id DESC", (workspace_id,)).fetchall()
    target = next((e for e in entries if not json.loads(e["snapshot_json"]).get("undone")), None)
    if target is None:
        raise EditError("there is no change to people in this workspace to undo")
    snapshot = json.loads(target["snapshot_json"])
    with store._tx(conn):
        for op in reversed(snapshot["ops"]):
            _undo_op(conn, op)
        snapshot["undone"] = True
        conn.execute("UPDATE workspace_history SET snapshot_json = ? WHERE id = ?", (json.dumps(snapshot), target["id"]))
        store.insert(conn, "activity_log", {
            "created_local": store.local_now(), "created_utc": store.utc_now(), "action": "undo",
            "workspace_id": workspace_id, "message": f"undone: {target['note']}"})
        scoring.refresh_workspace(conn, workspace_id)
    conn.commit()
    return people(conn, workspace_id)


def add_person(conn: sqlite3.Connection, workspace_id: int, values: dict[str, Any]) -> list[dict[str, Any]]:
    ws = conn.execute("SELECT name FROM workspaces WHERE id = ?", (workspace_id,)).fetchone()
    if ws is None:
        raise NotFound(f"there is no workspace {workspace_id}")
    changes = _person_changes(values, require_all=True)
    return _people_change(conn, workspace_id,
                          f"person added to '{ws['name']}': {changes['display_name']} ({ROLE_NAMES[changes['relation']]})",
                          lambda ops: ops.insert("identities", {"workspace_id": workspace_id, **changes}))


def edit_person(conn: sqlite3.Connection, workspace_id: int, person_id: int,
                values: dict[str, Any]) -> list[dict[str, Any]]:
    row = conn.execute("SELECT * FROM identities WHERE id = ? AND workspace_id = ?", (person_id, workspace_id)).fetchone()
    if row is None:
        raise NotFound("that person is not in this workspace")
    changes = {k: v for k, v in _person_changes(values, require_all=False).items()
               if (row["display_name"] if k == "display_name" else row[k]) != v}
    if not changes:
        return people(conn, workspace_id)
    message = f"person edited: {changes.get('display_name', row['display_name'])}"
    if "relation" in changes:
        message += f" (role {ROLE_NAMES.get(row['relation'], '–')} → {ROLE_NAMES[changes['relation']]})"
    return _people_change(conn, workspace_id, message, lambda ops: ops.set("identities", person_id, changes))


def remove_person(conn: sqlite3.Connection, workspace_id: int, person_id: int) -> list[dict[str, Any]]:
    row = conn.execute("SELECT * FROM identities WHERE id = ? AND workspace_id = ?", (person_id, workspace_id)).fetchone()
    if row is None:
        raise NotFound("that person is not in this workspace")

    def remove(ops: _Ops) -> None:
        conn.execute("DELETE FROM field_sources WHERE table_name = 'identities' AND row_id = ?", (person_id,))
        ops.delete("identities", person_id)

    return _people_change(conn, workspace_id, f"person removed: {row['display_name'] or 'unnamed'}", remove)
def _photo_url(value: str) -> str:
    url = value.strip()
    parts = urlsplit(url)
    if parts.scheme.lower() != "https" or not parts.hostname or " " in url:
        raise EditError(f"only https links can be added as photos: {value.strip() or '(empty line)'}")
    return url


def add_photos(conn: sqlite3.Connection, listing_id: int, urls: list[str]) -> dict[str, Any]:
    """Link one or more photo links to this listing. Each becomes a file in the workspace's photo library."""
    row = _listing(conn, listing_id)
    clean: list[str] = []
    for value in urls:
        if not value.strip():
            continue
        url = _photo_url(value)
        if url not in clean:
            clean.append(url)
    if not clean:
        raise EditError("paste at least one photo link (https only)")
    existing = {p["url"] for p in _photos(conn, row)}
    already = [u for u in clean if u in existing]
    if already:
        raise EditError(f"already on this listing: {already[0]}")

    def action(ops: _Ops) -> None:
        for url in clean:
            external = f"photo-{uuid.uuid4().hex[:12]}"
            ops.insert("files", {"workspace_id": row["workspace_id"], "external_id": external,
                                 "name": _photo_name(url), "url": url,
                                 "permission": photo_permission_for(conn, url)})
            ops.insert("relationships", {"workspace_id": row["workspace_id"], "source_type": "file",
                                         "source_external_id": external, "target_type": "listing",
                                         "target_external_id": row["external_id"], "role": None})

    summary = f"listing '{row['name']}': {len(clean)} photo link(s) added"
    return _change(conn, listing_id, summary, action)


def set_photo_permission(conn: sqlite3.Connection, listing_id: int, file_id: int, permission: str) -> dict[str, Any]:
    row = _listing(conn, listing_id)
    if permission not in PHOTO_PERMISSIONS:
        raise EditError("a photo is either allowed for launch or not allowed")
    link = _photo_link(conn, row, file_id)
    if link["permission"] == permission:
        return listing_detail(conn, listing_id)
    summary = f"photo '{link['name']}': {PERMISSION_TEXT[permission]}"
    return _change(conn, listing_id, summary, lambda ops: ops.set("files", file_id, {"permission": permission}))


def set_cover(conn: sqlite3.Connection, listing_id: int, file_id: int) -> dict[str, Any]:
    """Make this photo the listing's cover. A listing has one cover, so the previous cover stops being it."""
    row = _listing(conn, listing_id)
    link = _photo_link(conn, row, file_id)
    if link["role"] == "cover":
        return listing_detail(conn, listing_id)
    others = conn.execute(
        "SELECT id FROM relationships WHERE workspace_id = ? AND source_type = 'file' AND target_type = 'listing' "
        "AND target_external_id = ? AND role = 'cover'", (row["workspace_id"], row["external_id"])).fetchall()

    def action(ops: _Ops) -> None:
        for other in others:
            ops.set("relationships", other["id"], {"role": None})
        ops.set("relationships", link["link_id"], {"role": "cover"})

    return _change(conn, listing_id, f"photo '{link['name']}': set as the cover of '{row['name']}'", action)


def remove_photo(conn: sqlite3.Connection, listing_id: int, file_id: int) -> dict[str, Any]:
    """Unlink a photo from this listing. The photo is also removed from the library when nothing else uses it."""
    row = _listing(conn, listing_id)
    link = _photo_link(conn, row, file_id)
    others = conn.execute(
        "SELECT COUNT(*) FROM relationships WHERE workspace_id = ? AND source_type = 'file' "
        "AND source_external_id = ? AND id != ?", (row["workspace_id"], link["external_id"], link["link_id"])).fetchone()[0]

    def action(ops: _Ops) -> None:
        ops.delete("relationships", link["link_id"])
        if others == 0:
            ops.delete("files", file_id)

    return _change(conn, listing_id, f"photo '{link['name']}': removed from '{row['name']}'", action)


def edit_rule(conn: sqlite3.Connection, listing_id: int, rule_id: int, values: dict[str, Any]) -> dict[str, Any]:
    _listing(conn, listing_id)  # the listing must exist; the rule must belong to its workspace below
    rule = conn.execute("SELECT * FROM rules WHERE id = ? AND workspace_id = ?",
                        (rule_id, _listing(conn, listing_id)["workspace_id"])).fetchone()
    if rule is None:
        raise NotFound(f"there is no rule {rule_id} in this workspace")
    clean: dict[str, Any] = {}
    for field, value in values.items():
        if field == "name":
            clean["name"] = _text(value, "Name")
        elif field == "description":
            clean["description"] = _text(value, "Description", allow_empty=True)
        elif field == "value":
            clean["value_text"] = _text(value, "Value", allow_empty=True) or None
        elif field == "amount":
            cents = _money_cents(value)
            clean["value_cents"] = cents
            clean["value_text"] = str(cents)
        elif field == "frequency":
            if value not in PRICE_FREQUENCIES:
                raise EditError(f"'{value}' is not a way to charge a price")
            clean["frequency"] = value
        elif field in ("season_start", "season_end", "blocked_start", "blocked_end"):
            clean[field] = _date(value, RULE_DATE_LABELS[field])
        elif field in ("min_days", "max_days"):
            clean[field] = _whole(value, "The minimum stay" if field == "min_days" else "The maximum stay", 1, 365)
        elif field in ("check_in_time", "check_out_time"):
            clean[field] = _clock(value, "Check-in time" if field == "check_in_time" else "Check-out time")
        elif field == "season":
            clean["season"] = _text(value, "The season name", allow_empty=True) or None
        elif field == "applicable_week_days":
            clean["applicable_week_days"] = week_days_text(value)
        elif field == "kind":
            if value not in ("fee", "rate"):
                raise EditError("a charge is either a fee or a stay price")
            clean["price_kind"] = value
        else:
            raise EditError(f"'{field}' cannot be changed here")
    if "season_start" in clean or "season_end" in clean:
        merged_start = clean.get("season_start", rule["season_start"])
        merged_end = clean.get("season_end", rule["season_end"])
        _check_range(merged_start, merged_end, "the season")
    if "blocked_start" in clean or "blocked_end" in clean:
        _check_range(clean.get("blocked_start", rule["blocked_start"]), clean.get("blocked_end", rule["blocked_end"]),
                     "the blocked dates")
    if not clean:
        return listing_detail(conn, listing_id)
    return _change(conn, listing_id, f"'{rule['name']}' changed",
                   lambda ops: ops.set("rules", rule_id, clean))


RULE_DATE_LABELS = {"season_start": "The first day of the season", "season_end": "The last day of the season",
                    "blocked_start": "The first blocked day", "blocked_end": "The last blocked day"}


def set_listing_times(conn: sqlite3.Connection, listing_id: int, check_in: Any, check_out: Any) -> dict[str, Any]:
    """Check-in and check-out times for this listing, kept on one availability rule linked to it."""
    row = _listing(conn, listing_id)
    times = {"check_in_time": _clock(check_in, "Check-in time"), "check_out_time": _clock(check_out, "Check-out time")}
    found = conn.execute(
        "SELECT ru.id, ru.external_id FROM relationships r JOIN rules ru "
        "ON ru.workspace_id = r.workspace_id AND ru.external_id = r.target_external_id "
        "WHERE r.workspace_id = ? AND r.source_type = 'listing' AND r.source_external_id = ? "
        "AND r.target_type = 'rule' AND ru.type = 'availability' AND ru.name = 'Check-in and check-out' "
        "ORDER BY ru.id LIMIT 1", (row["workspace_id"], row["external_id"])).fetchone()

    def action(ops: _Ops) -> None:
        if found is None:
            external = f"me_{uuid.uuid4().hex[:10]}"
            ops.insert("rules", {"workspace_id": row["workspace_id"], "external_id": external,
                                 "name": "Check-in and check-out", "type": "availability",
                                 "created_utc": store.utc_now(), "updated_utc": store.utc_now(), **times})
            ops.insert("relationships", _link_values(row, external))
        else:
            ops.set("rules", found["id"], times)

    return _change(conn, listing_id, f"check-in and check-out times set for '{row['name']}'", action)


def add_blocked_dates(conn: sqlite3.Connection, listing_id: int, start: Any, end: Any) -> dict[str, Any]:
    """Block days so guests cannot book them. Kept as an availability rule linked to this listing."""
    row = _listing(conn, listing_id)
    first, last = _date(start, "The first blocked day"), _date(end, "The last blocked day")
    if first is None or last is None:
        raise EditError("choose the first and the last blocked day")
    _check_range(first, last, "the blocked dates")
    external = f"me_{uuid.uuid4().hex[:10]}"

    def action(ops: _Ops) -> None:
        ops.insert("rules", {"workspace_id": row["workspace_id"], "external_id": external,
                             "name": "Blocked dates", "type": "availability", "blocked_start": first,
                             "blocked_end": last, "created_utc": store.utc_now(), "updated_utc": store.utc_now()})
        ops.insert("relationships", _link_values(row, external))

    return _change(conn, listing_id, f"days blocked from {first} to {last} for '{row['name']}'", action)


def set_capacity(conn: sqlite3.Connection, listing_id: int, resource_id: int, guests: Any) -> dict[str, Any]:
    """How many guests a building holds. Only a building this listing uses."""
    row = _listing(conn, listing_id)
    resource = _resource(conn, row["workspace_id"], resource_id)
    if resource_id not in _listing_scope(conn, row):
        raise EditError(f"'{resource['name']}' is not used by this listing")
    number = _whole(guests, "Guests", 1, 999)
    if number is None:
        raise EditError("enter how many guests the place holds")
    return _change(conn, listing_id, f"'{resource['name']}' holds {number} guests",
                   lambda ops: ops.set("resources", resource_id, {"capacity": number}))


def add_room(conn: sqlite3.Connection, listing_id: int, building_id: int, name: str, subkind: str) -> dict[str, Any]:
    row = _listing(conn, listing_id)
    text = _text(name, "The room name")
    if subkind not in SPACE_SUBKINDS and subkind not in SCREEN_SPACE_TYPES:
        raise EditError(f"'{subkind}' is not a space type. Use one of: {', '.join(SPACE_SUBKINDS + tuple(SCREEN_SPACE_TYPES))}")
    building = conn.execute("SELECT * FROM resources WHERE id = ? AND workspace_id = ?",
                            (building_id, row["workspace_id"])).fetchone()
    if building is None:
        raise NotFound("that building is not in this workspace")
    if building_id not in _listing_scope(conn, row):
        raise EditError(f"'{building['name']}' is not used by this listing")
    external = f"me_{uuid.uuid4().hex[:10]}"
    exported_as = SCREEN_SPACE_TYPES.get(subkind, subkind)
    attributes = json.dumps({"space_type": subkind}) if subkind in SCREEN_SPACE_TYPES else None
    return _change(conn, listing_id, f"space '{text}' added inside '{building['name']}'",
                   lambda ops: ops.insert("resources", {
                       "workspace_id": row["workspace_id"], "external_id": external, "parent_id": building_id,
                       "name": text, "kind": "space", "subkind": exported_as, "attributes_json": attributes,
                       "created_utc": store.utc_now(), "updated_utc": store.utc_now()}))


ROOM_COUNT = re.compile(r"(\d+)\s*(bedrooms?|beds?|bathrooms?|baths?)\b", re.IGNORECASE)
ROOM_WORDS = {"bedroom": "bedroom", "bedrooms": "bedroom", "bed": "bedroom", "beds": "bedroom",
              "bathroom": "bathroom", "bathrooms": "bathroom", "bath": "bathroom", "baths": "bathroom"}
ROOM_LABELS = {"bedroom": "Bedroom", "bathroom": "Bathroom"}
MAX_ROOMS_FROM_TEXT = 50


def room_counts(text: str | None) -> dict[str, int]:
    """Reads counts such as '4 bedrooms, 7 bathrooms' into {'bedroom': 4, 'bathroom': 7}."""
    counts: dict[str, int] = {}
    for number, word in ROOM_COUNT.findall(text or ""):
        kind = ROOM_WORDS[word.lower()]
        counts[kind] = counts.get(kind, 0) + int(number)
    return counts


def rooms_plan(conn: sqlite3.Connection, listing_id: int, building_id: int, text: str | None) -> dict[str, Any]:
    """What creating rooms from the description would make. Nothing is saved."""
    row = _listing(conn, listing_id)
    building = _resource(conn, row["workspace_id"], building_id)
    if building_id not in _listing_resource_ids(conn, row):
        raise EditError(f"'{building['name']}' is not used by this listing")
    if conn.execute("SELECT 1 FROM resources WHERE parent_id = ?", (building_id,)).fetchone():
        raise EditError(f"'{building['name']}' already has rooms, so nothing is created from the description")
    counts = room_counts(text)
    if not counts:
        raise EditError("no bedroom or bathroom counts were found, for example '4 bedrooms, 7 bathrooms'")
    if any(n > MAX_ROOMS_FROM_TEXT for n in counts.values()):
        raise EditError(f"a count above {MAX_ROOMS_FROM_TEXT} is probably a typing mistake; check the description")
    names = [f"{ROOM_LABELS[kind]} {i}" for kind in ("bedroom", "bathroom") for i in range(1, counts.get(kind, 0) + 1)]
    return {"building": building["name"], "counts": counts, "names": names}


def create_rooms(conn: sqlite3.Connection, listing_id: int, building_id: int, text: str | None) -> dict[str, Any]:
    """Create the rooms the description names, as spaces inside the building, in one undoable change."""
    plan = rooms_plan(conn, listing_id, building_id, text)
    row = _listing(conn, listing_id)
    now = store.utc_now()
    subkinds = {f"{ROOM_LABELS[kind]} {i}": kind for kind in ("bedroom", "bathroom")
                for i in range(1, plan["counts"].get(kind, 0) + 1)}

    def make(ops: _Ops) -> None:
        for name in plan["names"]:
            ops.insert("resources", {
                "workspace_id": row["workspace_id"], "external_id": f"me_{uuid.uuid4().hex[:10]}",
                "parent_id": building_id, "name": name, "kind": "space", "subkind": subkinds[name],
                "created_utc": now, "updated_utc": now})

    summary = ", ".join(f"{n} {'bedroom' if k == 'bedroom' else 'bathroom'}{'s' if n != 1 else ''}"
                        for k, n in plan["counts"].items())
    return _change(conn, listing_id, f"rooms created in '{plan['building']}' from the description ({summary})", make)


def set_space_attributes(conn: sqlite3.Connection, listing_id: int, resource_id: int,
                         values: dict[str, Any]) -> dict[str, Any]:
    """Edit a space's attributes (for example a pool's length). Known attributes are checked against the team's list;
    other names are kept and labelled 'not on the list'. An empty value removes the attribute."""
    row = _listing(conn, listing_id)
    resource = _resource(conn, row["workspace_id"], resource_id)
    if resource_id not in _listing_scope(conn, row):
        raise EditError(f"'{resource['name']}' is not used by this listing")
    if resource["kind"] != "space":
        raise EditError(f"'{resource['name']}' is not a space, so it has no details of its own")
    known = SPACE_ATTRIBUTE_SPEC.get(resource["subkind"] or "", {})
    current = json.loads(resource["attributes_json"]) if resource["attributes_json"] else {}
    clean = dict(current)
    for name, value in values.items():
        name = str(name).strip()
        if not name:
            raise EditError("an attribute needs a name")
        if value in (None, ""):
            clean.pop(name, None)
            continue
        rule = known.get(name)
        if rule == "number":
            if isinstance(value, bool) or not isinstance(value, (int, float, str)):
                raise EditError(f"{name} must be a number")
            try:
                clean[name] = float(value) if isinstance(value, str) else value
            except ValueError as error:
                raise EditError(f"{name} must be a number") from error
        elif rule == "yes/no":
            if isinstance(value, str):
                value = {"yes": True, "no": False}.get(value.lower(), value)
            if not isinstance(value, bool):
                raise EditError(f"{name} must be yes or no")
            clean[name] = value
        else:
            clean[name] = value if isinstance(value, (int, float, bool)) else str(value).strip()
    if clean == current:
        return listing_detail(conn, listing_id)
    return _change(conn, listing_id, f"attributes of '{resource['name']}' changed",
                   lambda ops: ops.set("resources", resource_id, {"attributes_json": json.dumps(clean) if clean else None}))


WEEKDAY_NAMES = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")


def week_days_text(value: Any) -> str | None:
    """Days of the week as the team writes them, for example friday,saturday. Blank clears them."""
    if value is None or str(value).strip() == "":
        return None
    days = [d.strip().lower() for d in str(value).split(",") if d.strip()]
    bad = [d for d in days if d not in WEEKDAY_NAMES]
    if bad:
        raise EditError(f"'{bad[0]}' is not a day of the week")
    ordered = [d for d in WEEKDAY_NAMES if d in days]
    return ",".join(ordered) or None


def is_dated_cancellation(rule: Any) -> bool:
    """A cancellation policy for certain dates. Kept in the tool; left out of the export until the importer can carry it."""
    return rule["type"] == "policy" and rule["subtype"] == "cancellation" and bool(rule["season_start"] or rule["season_end"])


def shared_count(conn: sqlite3.Connection, workspace_id: int, rule_external_id: str) -> int:
    """How many listings in the workspace use this rule."""
    return conn.execute(
        "SELECT COUNT(DISTINCT source_external_id) FROM relationships WHERE workspace_id = ? "
        "AND source_type = 'listing' AND target_type = 'rule' AND target_external_id = ?",
        (workspace_id, rule_external_id)).fetchone()[0]


def _listing_scope(conn: sqlite3.Connection, row: sqlite3.Row) -> set[int]:
    """Every resource this listing shows: the ones it uses and everything inside them."""
    scope: set[int] = set()
    for root_id in _listing_resource_ids(conn, row):
        root = conn.execute("SELECT * FROM resources WHERE id = ?", (root_id,)).fetchone()
        if root is not None:
            scope.update(member["id"] for member in _subtree(conn, root))
    return scope


def rename_room(conn: sqlite3.Connection, listing_id: int, resource_id: int, name: str) -> dict[str, Any]:
    row = _listing(conn, listing_id)
    text = _text(name, "The room name")
    resource = _resource(conn, row["workspace_id"], resource_id)
    return _change(conn, listing_id, f"room '{resource['name']}' renamed to '{text}'",
                   lambda ops: ops.set("resources", resource_id, {"name": text}))


def _subtree(conn: sqlite3.Connection, resource: sqlite3.Row) -> list[sqlite3.Row]:
    out = [resource]
    for child in conn.execute("SELECT * FROM resources WHERE parent_id = ? ORDER BY id", (resource["id"],)).fetchall():
        out.extend(_subtree(conn, child))
    return out


def _used_by_other_listings(conn: sqlite3.Connection, listing: sqlite3.Row, resource: sqlite3.Row) -> list[str]:
    """Names of other listings that use this resource or anything inside it."""
    names: set[str] = set()
    for item in _subtree(conn, resource):
        for (name,) in conn.execute(
                "SELECT l.name FROM relationships r JOIN listings l "
                "ON l.workspace_id = r.workspace_id AND l.external_id = r.source_external_id "
                "WHERE r.workspace_id = ? AND r.source_type = 'listing' AND r.target_type = 'resource' "
                "AND r.target_external_id = ? AND r.source_external_id != ?",
                (listing["workspace_id"], item["external_id"], listing["external_id"])):
            names.add(name)
    return sorted(names)


def remove_room(conn: sqlite3.Connection, listing_id: int, resource_id: int) -> dict[str, Any]:
    """Remove a resource from this listing. Refused if another listing uses it: it would disappear from them too."""
    row = _listing(conn, listing_id)
    resource = _resource(conn, row["workspace_id"], resource_id)
    if resource_id not in _listing_scope(conn, row):
        raise EditError(f"'{resource['name']}' is not used by this listing")
    others = _used_by_other_listings(conn, row, resource)
    if others:
        raise EditError(f"'{resource['name']}' is also used by {', '.join(others)}, so it cannot be removed here. "
                        "Remove it from those listings first.")
    members = _subtree(conn, resource)
    links = conn.execute(
        "SELECT id FROM relationships WHERE workspace_id = ? AND source_type = 'listing' AND source_external_id = ? "
        "AND target_type = 'resource' AND target_external_id IN (%s)" % ",".join("?" * len(members)),
        [row["workspace_id"], row["external_id"], *[m["external_id"] for m in members]]).fetchall()

    def remove(ops: _Ops) -> None:
        for link in links:
            ops.delete("relationships", link["id"])
        ops.delete("resources", resource_id)

    return _change(conn, listing_id, f"room '{resource['name']}' removed", remove)


def _resource(conn: sqlite3.Connection, workspace_id: int, resource_id: int) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM resources WHERE id = ? AND workspace_id = ?", (resource_id, workspace_id)).fetchone()
    if row is None:
        raise NotFound("that room is not in this workspace")
    return row


def add_amenity(conn: sqlite3.Connection, listing_id: int, resource_id: int, key: str,
                quantity: Any, details: Any) -> dict[str, Any]:
    row = _listing(conn, listing_id)
    resource = _resource(conn, row["workspace_id"], resource_id)
    if key not in AMENITY_KEYS:
        raise EditError(f"'{key}' is not in the team's amenity list")
    _check_fits(conn, row, resource, key)
    qty = _quantity(quantity, AMENITY_SPEC[key]["counted"])
    det = _details(key, details)
    return _change(conn, listing_id, f"amenity '{AMENITY_SPEC[key]['name']}' added to '{resource['name']}'",
                   lambda ops: ops.insert("amenities", {
                       "resource_id": resource_id, "key": key, "quantity": qty,
                       "details_json": json.dumps(det) if det else None}))


def _check_fits(conn: sqlite3.Connection, listing: sqlite3.Row, resource: sqlite3.Row, key: str) -> None:
    parent_is_none = resource["parent_id"] is None
    if not fits(AMENITY_SPEC[key].get("goes_on") or [], resource["kind"], resource["subkind"], parent_is_none):
        where = resource["subkind"] or resource["kind"] or "this"
        raise EditError(f"{AMENITY_SPEC[key]['name']} cannot be added to a {where} ('{resource['name']}')")


def edit_amenity(conn: sqlite3.Connection, listing_id: int, amenity_id: int, values: dict[str, Any]) -> dict[str, Any]:
    row = _listing(conn, listing_id)
    amenity = conn.execute("SELECT a.* FROM amenities a JOIN resources r ON r.id = a.resource_id "
                           "WHERE a.id = ? AND r.workspace_id = ?", (amenity_id, row["workspace_id"])).fetchone()
    if amenity is None:
        raise NotFound("that amenity is not in this workspace")
    clean: dict[str, Any] = {}
    if "quantity" in values:
        clean["quantity"] = _quantity(values["quantity"], bool(AMENITY_SPEC[amenity["key"]].get("counted")))
    if "details" in values:
        det = _details(amenity["key"], values["details"])
        clean["details_json"] = json.dumps(det) if det else None
    if not clean:
        return listing_detail(conn, listing_id)
    return _change(conn, listing_id, f"amenity '{amenity['key']}' edited",
                   lambda ops: ops.set("amenities", amenity_id, clean))


def remove_amenity(conn: sqlite3.Connection, listing_id: int, amenity_id: int) -> dict[str, Any]:
    row = _listing(conn, listing_id)
    amenity = conn.execute("SELECT a.* FROM amenities a JOIN resources r ON r.id = a.resource_id "
                           "WHERE a.id = ? AND r.workspace_id = ?", (amenity_id, row["workspace_id"])).fetchone()
    if amenity is None:
        raise NotFound("that amenity is not in this workspace")
    return _change(conn, listing_id, f"amenity '{amenity['key']}' removed",
                   lambda ops: ops.delete("amenities", amenity_id))


def _quantity(value: Any, counted: bool) -> int | None:
    if value in (None, ""):
        return None
    if not counted:
        raise EditError("quantity is only for counted amenities; this one is not counted")
    if isinstance(value, bool) or not isinstance(value, int) and not (isinstance(value, str) and value.isdigit()):
        raise EditError("quantity must be a whole number")
    number = int(value)
    if number < 0:
        raise EditError("quantity cannot be negative")
    return number


CUSTOM_KEY = "not_on_the_list"


def _custom_details(value: Any) -> list[dict[str, str]]:
    """Details that are not on the team's list. Kept with the amenity, labelled 'not on the list'."""
    if not isinstance(value, list):
        raise EditError("the other features must be a list of feature and description")
    out = []
    for item in value:
        if not isinstance(item, dict):
            raise EditError("each feature needs a name and a description")
        name = str(item.get("name") or "").strip()
        text = str(item.get("value") or "").strip()
        if not name and not text:
            continue
        if not name:
            raise EditError("every feature needs a name")
        out.append({"name": name, "value": text})
    return out


def _details(key: str, value: Any) -> dict[str, Any] | None:
    """Check the details against the team's list for this amenity: names, types and allowed choices."""
    if value in (None, "", {}):
        return None
    if not isinstance(value, dict):
        raise EditError("the details must be choices or numbers")
    spec = AMENITY_SPEC[key].get("details") or {}
    clean: dict[str, Any] = {}
    for name, item in value.items():
        if name == CUSTOM_KEY:
            custom = _custom_details(item)
            if custom:
                clean[CUSTOM_KEY] = custom
            continue
        if name not in spec:
            raise EditError(f"'{name}' is not a detail of {AMENITY_SPEC[key]['name']}")
        if item in (None, ""):
            continue
        rule = spec[name]
        if rule == "text":
            if not isinstance(item, str):
                raise EditError(f"{name} must be words")
            clean[name] = item.strip()
        elif rule == "number":
            if isinstance(item, bool) or not isinstance(item, (int, float)):
                raise EditError(f"{name} must be a number")
            clean[name] = item
        elif rule == "yes/no":
            if not isinstance(item, bool):
                raise EditError(f"{name} must be yes or no")
            clean[name] = item
        elif rule == "list":
            items = [s.strip() for s in item.split(",") if s.strip()] if isinstance(item, str) else item
            if not isinstance(items, list) or not all(isinstance(s, str) for s in items):
                raise EditError(f"{name} must be a list of words, separated by commas")
            clean[name] = items
        elif isinstance(rule, list):
            if item not in rule:
                raise EditError(f"{name} must be one of: {', '.join(rule)}")
            clean[name] = item
        else:
            clean[name] = item
    return clean or None


def _int(value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise EditError("that pin is not recognised")
    return value


SAVE_LIMIT = 100


def save_locations(conn: sqlite3.Connection, listing_id: int, changes: Any) -> dict[str, Any]:
    """Saves every location change on this listing together: one entry in the log, one undo step.

    Each change is one of: remove_point (a guest point), point (a guest point, new or changed),
    head_office (the business's own location), resource (the location of a villa, car or boat used by the listing).
    """
    row = _listing(conn, listing_id)
    if not isinstance(changes, list) or not changes:
        raise EditError("there is nothing to save")
    if len(changes) > SAVE_LIMIT:
        raise EditError(f"save at most {SAVE_LIMIT} location changes at a time")
    linked = _linked_resources(conn, row)
    summary = f"listing '{row['name']}': locations saved ({len(changes)} change{'s' if len(changes) != 1 else ''})"

    def action(ops: _Ops) -> None:
        for change in changes:
            if not isinstance(change, dict):
                raise EditError("a location change is not understood")
            kind = change.get("op")
            if kind == "remove_point":
                ops.delete("locations", _point(conn, listing_id, _int(change.get("id")))["id"])
            elif kind == "point":
                role = _role(change.get("role"))
                clean = _clean_place(change)
                if change.get("id") is None:
                    ops.insert("locations", {"owner_type": "listing", "owner_id": listing_id, "role": role, **clean})
                else:
                    point = _point(conn, listing_id, _int(change["id"]))
                    ops.set("locations", point["id"], {"role": role, **clean})
            elif kind == "head_office":
                _set_place(ops, conn, "workspace", row["workspace_id"], _clean_place(change))
            elif kind == "resource":
                res = next((r for r in linked if r["id"] == _int(change.get("resource_id"))), None)
                if res is None:
                    raise NotFound("that villa, car or boat is not used by this listing")
                _set_place(ops, conn, "resource", res["id"], _clean_place(change))
            else:
                raise EditError("that location change is not known")

    return _change(conn, listing_id, summary, action)
