"""Import a scrape file into the database.

Reads both file shapes:
- the seed-super shape (kind, subkind, spaces, amenity objects, rule_ids, composition)
- the older shape (country name, amenities as separate records linked by relationships,
  rooms as resources with type "room" linked to their building by a relationship)

Rules that the import follows:
- Every value goes through store.fill_from_import, so it is saved with its source and
  never overwrites a value that was typed or approved by hand.
- Every record is saved in its own savepoint. A record that cannot be read is logged with
  the reason and skipped. It never stops the whole import.
- Every value written, every skipped value, every note and every error goes to the activity log.
"""

from __future__ import annotations

import json
import shutil
import sqlite3
import threading
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any, Callable

from . import clock, db, editor, store
from .countries import country_code_for
from .db import PROJECT_ROOT

IMPORTS_DIR = PROJECT_ROOT / "imports"  # gitignored; a dated copy of each uploaded file

BATCH_WORKSPACES = 100
RESOURCE_KEYS = {"id", "name", "type", "kind", "subkind", "capacity", "description", "attributes",
                 "location", "amenities", "spaces", "parent_id"}
PUBLIC_LISTING_NAME = "Public listing"
PUBLIC_LISTING_VALUE = "public"
# The USVI file's "Public listing" policy has no value at all, only that name and description, so an
# empty value counts too. See SPEC section 15.
RULE_KEYS = {"id", "name", "type", "subtype", "description", "value", "currency", "frequency", "season",
             "season_start", "season_end", "min_days", "max_days", "applicable_week_days", "check_in_time",
             "check_out_time", "departure_times", "blocked_start", "blocked_end", "locations"}
LISTING_KEYS = {"id", "name", "category", "primary_category", "description", "booking_mode", "is_bookable",
                "lifecycle_state", "locations", "composition", "rule_ids"}
FILE_KEYS = {"id", "name", "url"}
IDENTITY_KEYS = {"email", "phone", "display_name", "grants"}
LOCATION_KEYS = {"address", "city", "country_code", "country", "latitude", "longitude", "role"}
AMENITY_KEYS = {"key", "quantity", "details"}
AMENITY_OLD_KEYS = {"id", "name", "category", "description"}
RELATIONSHIP_KEYS = {"source_id", "source_type", "target_id", "target_type", "role"}
WORKSPACE_KEYS = {"name", "location", "identities", "resources", "rules", "files", "listings",
                  "relationships", "amenities"}
COUNTED_TABLES = {
    "workspaces": "workspaces",
    "identities": "identities",
    "resources": "resources",
    "amenities": "amenities",
    "rules": "rules",
    "files": "files",
    "listings": "listings",
    "relationships": "relationships",
}


class RecordError(Exception):
    """A record that cannot be read. Only that record is skipped."""


@dataclass
class ImportJob:
    import_id: int
    file_name: str
    state: str = "queued"  # queued, running, done, failed
    total: int = 0
    processed: int = 0
    errors: int = 0
    counts: dict[str, int] = field(default_factory=dict)
    message: str = ""


JOBS: dict[int, ImportJob] = {}
_JOBS_LOCK = threading.Lock()


@dataclass
class _Context:
    conn: sqlite3.Connection
    import_id: int
    source_id: int
    file_name: str
    job: ImportJob
    logs: list[dict[str, Any]] = field(default_factory=list)      # dropped if their record is rolled back
    error_logs: list[dict[str, Any]] = field(default_factory=list)  # always kept
    resource_ids: dict[str, int] = field(default_factory=dict)
    listing_ids: dict[str, int] = field(default_factory=dict)
    rule_ids: set[str] = field(default_factory=set)
    parent_links: list[tuple[str, str, str]] = field(default_factory=list)  # (child id, parent id, label)
    workspace_id: int = 0


# ---------------------------------------------------------------- public entry points

def create_import(conn: sqlite3.Connection, path: Path, file_name: str | None = None) -> int:
    """Record that an import has started. Returns the import id."""
    name = file_name or path.name
    source_id = store.insert(conn, "sources", {
        "kind": "scrape", "label": name, "created_utc": store.utc_now(),
    })
    return store.insert(conn, "imports", {
        "file_name": name, "imported_utc": store.utc_now(), "source_id": source_id, "status": "running",
    })


def import_file(conn: sqlite3.Connection, path: Path) -> ImportJob:
    """Import a file now, in this thread."""
    import_id = create_import(conn, path)
    job = ImportJob(import_id=import_id, file_name=path.name)
    with _JOBS_LOCK:
        JOBS[import_id] = job
    run_import(conn, path, import_id, job)
    return job


def start_import(path: Path, file_name: str | None = None, keep_copy: bool = False) -> ImportJob:
    """Start an import in the background. Watch job.processed and job.state for progress.

    file_name is the name shown in the log (for uploads, the name the user chose).
    keep_copy copies the file into imports/ as import-<id>-<date>.json and removes the temporary file.
    """
    conn = db.connect()
    try:
        import_id = create_import(conn, path, file_name)
    finally:
        conn.close()
    name = file_name or path.name
    if keep_copy:
        IMPORTS_DIR.mkdir(exist_ok=True)
        kept = IMPORTS_DIR / f"import-{import_id}-{date.today().isoformat()}.json"
        shutil.copyfile(path, kept)
        path.unlink(missing_ok=True)
        path = kept
    job = ImportJob(import_id=import_id, file_name=name, state="queued")
    with _JOBS_LOCK:
        JOBS[import_id] = job
    threading.Thread(target=_background, args=(path, import_id, job), daemon=True).start()
    return job


def _background(path: Path, import_id: int, job: ImportJob) -> None:
    conn = db.connect()
    try:
        run_import(conn, path, import_id, job)
    except Exception as error:  # last resort: the job must never stay "running" forever
        job.state = "failed"
        job.message = f"the import stopped unexpectedly: {error}"
        conn.execute("UPDATE imports SET status = 'failed', message = ? WHERE id = ?", (job.message, import_id))
        conn.commit()
    finally:
        conn.close()


def run_import(conn: sqlite3.Connection, path: Path, import_id: int, job: ImportJob) -> None:
    job.state = "running"
    row = conn.execute("SELECT source_id, file_name FROM imports WHERE id = ?", (import_id,)).fetchone()
    ctx = _Context(conn=conn, import_id=import_id, source_id=int(row["source_id"]),
                   file_name=row["file_name"], job=job)

    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        _finish(ctx, "failed", message=f"the file could not be read: {error}")
        return
    if not isinstance(data, dict) or not isinstance(data.get("workspaces"), list):
        _finish(ctx, "failed", message="the file has no list of workspaces")
        return

    conn.execute("UPDATE imports SET schema_version = ? WHERE id = ?", (str(data.get("schema_version")), import_id))
    conn.commit()
    _note_unknown_top_level(ctx, data)
    _flush_logs(ctx)
    workspaces = data["workspaces"]
    job.total = len(workspaces)

    conn.execute("BEGIN")
    with store.score_batch(conn):  # scores are recalculated once per batch, not once per save
        for index, workspace in enumerate(workspaces):
            _import_workspace(ctx, index, workspace)
            job.processed = index + 1
            if (index + 1) % BATCH_WORKSPACES == 0 or index + 1 == len(workspaces):
                store.flush_scores(conn)
                _flush_logs(ctx)  # log lines for the whole batch go in the same transaction
                conn.execute("COMMIT")
                conn.execute("BEGIN")
    conn.execute("COMMIT")

    _finish(ctx, "done")


# ---------------------------------------------------------------- workspace

def _import_workspace(ctx: _Context, index: int, workspace: Any) -> None:
    def work() -> None:
        if not isinstance(workspace, dict):
            raise RecordError("it is not an object")
        name = workspace.get("name")
        if not isinstance(name, str) or not name.strip():
            raise RecordError("it has no name")
        ctx.resource_ids = {}
        ctx.listing_ids = {}
        ctx.rule_ids = set()
        ctx.parent_links = []
        ctx.workspace_id = store.new_row(ctx.conn, "workspaces", {
            "import_id": ctx.import_id, "source_id": ctx.source_id,
            "created_utc": store.utc_now(), "updated_utc": store.utc_now(),
        }, pending=("name",))
        _fill(ctx, "workspaces", ctx.workspace_id, {"name": name})
        _check_complete(ctx, "workspaces", ctx.workspace_id, "name")
        _created(ctx, "workspace", name)
        _note_unknown_keys(ctx, workspace, WORKSPACE_KEYS, f"workspace '{name}'")
        if workspace.get("location") is not None:
            _import_location(ctx, "workspace", ctx.workspace_id, workspace["location"], f"workspace '{name}'")
        for identity in _list(workspace, "identities"):
            _import_identity(ctx, identity, f"workspace '{name}'")
        for resource in _list(workspace, "resources"):
            _import_resource(ctx, resource, parent_external_id=None)
        for rule in _list(workspace, "rules"):
            _import_rule(ctx, rule)
        for file_item in _list(workspace, "files"):
            _import_file(ctx, file_item)
        for listing in _list(workspace, "listings"):
            _import_listing(ctx, listing)
        relationships = _list(workspace, "relationships")
        for relationship in relationships:
            _import_relationship(ctx, relationship)
        _import_old_amenities(ctx, workspace, relationships)
        _derive_listing_links(ctx, workspace)
        _link_rooms_to_buildings(ctx, relationships)
        _note_rooms_without_buildings(ctx)


    _attempt(ctx, f"workspace #{index + 1}", work)


# ---------------------------------------------------------------- records

def _import_location(ctx: _Context, owner_type: str, owner_id: int, location: Any, where: str) -> None:
    def work() -> None:
        if not isinstance(location, dict):
            raise RecordError("it is not an object")
        values: dict[str, Any] = {
            "address": location.get("address"),
            "city": location.get("city"),
            "country_code": location.get("country_code"),
            "latitude": location.get("latitude"),
            "longitude": location.get("longitude"),
            "role": location.get("role"),
            "country_text": location.get("country"),
        }
        if (values["latitude"] is None) != (values["longitude"] is None):
            raise RecordError("it has a latitude or a longitude but not both")
        for name in ("latitude", "longitude"):
            if values[name] is not None and not isinstance(values[name], (int, float)):
                raise RecordError(f"{name} '{values[name]}' is not a number")
        if values["country_code"] is None and values["country_text"]:
            code = country_code_for(str(values["country_text"]))
            if code:
                values["country_code"] = code
            else:
                _queue(ctx, "import problem", workspace_id=ctx.workspace_id,
                       message=f"{where}: country '{values['country_text']}' is not on the code list; left without a code")
        _note_unknown_keys(ctx, location, LOCATION_KEYS, f"{where} location")
        location_row = store.new_row(ctx.conn, "locations", {"owner_type": owner_type, "owner_id": owner_id})
        _fill(ctx, "locations", location_row, values)
        ctx.conn.execute("UPDATE locations SET imported_latitude = ?, imported_longitude = ? WHERE id = ?",
                         (values["latitude"], values["longitude"], location_row))
        _created(ctx, "location", where)

    _attempt(ctx, f"{where} location", work)


def _import_identity(ctx: _Context, identity: Any, where: str) -> None:
    def work() -> None:
        if not isinstance(identity, dict):
            raise RecordError("it is not an object")
        grants = identity.get("grants", [])
        if not isinstance(grants, list):
            raise RecordError("its grants are not a list")
        relation = grants[0].get("relation") if grants and isinstance(grants[0], dict) else None
        _note_unknown_keys(ctx, identity, IDENTITY_KEYS, f"{where} identity")
        identity_row = store.new_row(ctx.conn, "identities", {"workspace_id": ctx.workspace_id})
        _fill(ctx, "identities", identity_row, {
            "email": identity.get("email"),
            "phone": identity.get("phone"),
            "display_name": identity.get("display_name"),
            "relation": relation,
            "grants_json": json.dumps(grants) if "grants" in identity else None,
        })
        _created(ctx, "identity", where)

    _attempt(ctx, f"{where} identity", work)


def _import_resource(ctx: _Context, resource: Any, parent_external_id: str | None) -> None:
    if not isinstance(resource, dict):
        _error(ctx, "resource", "it is not an object")
        return
    label = _label("resource", resource)

    def work() -> None:
        external_id = resource.get("id")
        if not isinstance(external_id, str) or not external_id:
            raise RecordError("it has no id")
        if external_id in ctx.resource_ids:
            raise RecordError(f"the id '{external_id}' is used more than once in this workspace")
        name = resource.get("name")
        if not isinstance(name, str) or not name.strip():
            raise RecordError("it has no name")

        values: dict[str, Any] = {
            "external_id": external_id,
            "name": name,
            "type": resource.get("type"),
            "kind": resource.get("kind"),
            "subkind": resource.get("subkind"),
            "capacity": resource.get("capacity"),
            "description": resource.get("description"),
            "attributes_json": json.dumps(resource["attributes"]) if "attributes" in resource else None,
        }
        if resource.get("type") == "room" and values["kind"] is None:
            values["kind"] = "space"
            values["subkind"] = values["subkind"] or "room"
        _note_unknown_keys(ctx, resource, RESOURCE_KEYS, label)

        resource_row = store.new_row(ctx.conn, "resources", {
            "workspace_id": ctx.workspace_id, "created_utc": store.utc_now(), "updated_utc": store.utc_now(),
        }, pending=("external_id", "name"))
        _fill(ctx, "resources", resource_row, values)
        _check_complete(ctx, "resources", resource_row, "id and name")
        _created(ctx, "resource", name)
        ctx.resource_ids[external_id] = resource_row

        explicit_parent = resource.get("parent_id")
        parent = explicit_parent if explicit_parent is not None else parent_external_id
        if parent is not None:
            ctx.parent_links.append((external_id, str(parent), label))
        if resource.get("location") is not None:
            _import_location(ctx, "resource", resource_row, resource["location"], label)
        for amenity in _list(resource, "amenities"):
            _import_resource_amenity(ctx, resource_row, amenity, label)
        for space in _list(resource, "spaces"):
            _import_resource(ctx, space, parent_external_id=external_id)

    _attempt(ctx, label, work)


def _import_resource_amenity(ctx: _Context, resource_row: int, amenity: Any, where: str) -> None:
    def work() -> None:
        if not isinstance(amenity, dict) or not isinstance(amenity.get("key"), str) or not amenity["key"]:
            raise RecordError("it has no key")
        quantity = amenity.get("quantity")
        if quantity is not None and not (isinstance(quantity, int) and not isinstance(quantity, bool)):
            raise RecordError(f"its quantity '{quantity}' is not a whole number")
        details = amenity.get("details")
        if details is not None and not isinstance(details, dict):
            raise RecordError("its details are not an object")
        _note_unknown_keys(ctx, amenity, AMENITY_KEYS, f"{where} amenity '{amenity['key']}'")
        amenity_row = store.new_row(ctx.conn, "amenities", {"resource_id": resource_row}, pending=("key",))
        _fill(ctx, "amenities", amenity_row, {
            "key": amenity["key"],
            "quantity": quantity,
            "details_json": json.dumps(details) if details is not None else None,
        })
        _check_complete(ctx, "amenities", amenity_row, "key")
        _created(ctx, "amenity", amenity["key"])

    _attempt(ctx, f"{where} amenity", work)


def _import_rule(ctx: _Context, rule: Any) -> None:
    if not isinstance(rule, dict):
        _error(ctx, "rule", "it is not an object")
        return
    label = _label("rule", rule)

    def work() -> None:
        external_id = rule.get("id")
        if not isinstance(external_id, str) or not external_id:
            raise RecordError("it has no id")
        name = rule.get("name")
        if not isinstance(name, str) or not name.strip():
            raise RecordError("it has no name")
        value_text = _rule_value_text(rule.get("value"))
        value_cents = None
        if rule.get("type") == "pricing" and value_text is not None:
            if value_text.isdigit():
                value_cents = int(value_text)
            else:
                _queue(ctx, "import problem", workspace_id=ctx.workspace_id,
                       message=f"{label}: price '{value_text}' is not a whole number of cents; kept as text")
        if isinstance(rule.get("value"), (int, float)) and not isinstance(rule.get("value"), bool):
            _queue(ctx, "import problem", workspace_id=ctx.workspace_id,
                   message=f"{label}: value was a number; it is kept as text")
        _note_unknown_keys(ctx, rule, RULE_KEYS, label)

        subtype = rule.get("subtype")
        if (rule.get("type") == "policy" and str(name).strip() == PUBLIC_LISTING_NAME
                and str(value_text or "").strip().lower() in ("", PUBLIC_LISTING_VALUE) and subtype != "access"):
            changes = [f"subtype '{subtype}' changed to 'access'"]
            if not str(value_text or "").strip():
                value_text = PUBLIC_LISTING_VALUE
                changes.append(f"value set to '{PUBLIC_LISTING_VALUE}' (it was empty)")
            _queue(ctx, "import change", workspace_id=ctx.workspace_id, field="subtype",
                   new="access", record="rule",
                   message=f"{label}: the 'Public listing' policy is the access policy; " + "; ".join(changes))
            subtype = "access"
        rule_row = store.new_row(ctx.conn, "rules", {
            "workspace_id": ctx.workspace_id, "created_utc": store.utc_now(), "updated_utc": store.utc_now(),
        }, pending=("external_id", "name"))
        departure = rule.get("departure_times")
        _fill(ctx, "rules", rule_row, {
            "external_id": external_id,
            "name": name,
            "type": rule.get("type"),
            "subtype": subtype,
            "description": rule.get("description"),
            "value_text": value_text,
            "value_cents": value_cents,
            "currency": rule.get("currency"),
            "frequency": rule.get("frequency"),
            "season": rule.get("season"),
            "season_start": rule.get("season_start"),
            "season_end": rule.get("season_end"),
            "min_days": rule.get("min_days"),
            "max_days": rule.get("max_days"),
            "applicable_week_days": rule.get("applicable_week_days"),
            "check_in_time": _clock(ctx, rule, "check_in_time"),
            "check_out_time": _clock(ctx, rule, "check_out_time"),
            "departure_times_json": json.dumps(departure) if departure is not None else None,
            "blocked_start": rule.get("blocked_start"),
            "blocked_end": rule.get("blocked_end"),
        })
        _check_complete(ctx, "rules", rule_row, "id and name")
        _created(ctx, "rule", name)
        for location in _list(rule, "locations"):
            _import_location(ctx, "rule", rule_row, location, label)
        ctx.rule_ids.add(external_id)

    _attempt(ctx, label, work)


def _rule_value_text(value: Any) -> str | None:
    if value is None or isinstance(value, str):
        return value
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise RecordError(f"its value '{value}' is not text or a number")
    return str(value)


def _import_file(ctx: _Context, item: Any) -> None:
    if not isinstance(item, dict):
        _error(ctx, "photo", "it is not an object")
        return
    label = _label("photo", item)

    def work() -> None:
        external_id = item.get("id")
        if not isinstance(external_id, str) or not external_id:
            raise RecordError("it has no id")
        _note_unknown_keys(ctx, item, FILE_KEYS, label)
        file_row = store.new_row(ctx.conn, "files", {"workspace_id": ctx.workspace_id}, pending=("external_id",))
        url = item.get("url")
        permission = editor.photo_permission_for(ctx.conn, url) if isinstance(url, str) and url else None
        _fill(ctx, "files", file_row, {"external_id": external_id, "name": item.get("name"), "url": url,
                                       "permission": permission})
        _check_complete(ctx, "files", file_row, "id")
        _created(ctx, "photo", external_id)

    _attempt(ctx, label, work)


def _import_listing(ctx: _Context, listing: Any) -> None:
    if not isinstance(listing, dict):
        _error(ctx, "listing", "it is not an object")
        return
    label = _label("listing", listing)

    def work() -> None:
        external_id = listing.get("id")
        if not isinstance(external_id, str) or not external_id:
            raise RecordError("it has no id")
        name = listing.get("name")
        if not isinstance(name, str) or not name.strip():
            raise RecordError("it has no name")
        bookable = listing.get("is_bookable")
        if bookable is not None and not isinstance(bookable, bool):
            raise RecordError(f"is_bookable '{bookable}' is not true or false")
        _note_unknown_keys(ctx, listing, LISTING_KEYS, label)
        composition = listing.get("composition")
        rule_ids = listing.get("rule_ids")
        listing_row = store.new_row(ctx.conn, "listings", {
            "workspace_id": ctx.workspace_id, "created_utc": store.utc_now(), "updated_utc": store.utc_now(),
        }, pending=("external_id", "name"))
        _fill(ctx, "listings", listing_row, {
            "external_id": external_id,
            "name": name,
            "category": listing.get("category"),
            "primary_category": listing.get("primary_category"),
            "description": listing.get("description"),
            "booking_mode": listing.get("booking_mode"),
            "is_bookable": int(bookable) if bookable is not None else None,
            "file_is_bookable": int(bookable) if bookable is not None else None,
            "lifecycle_state": listing.get("lifecycle_state"),
            "rule_ids_json": json.dumps(rule_ids) if rule_ids is not None else None,
            "composition_json": json.dumps(composition) if composition is not None else None,
        })
        _check_complete(ctx, "listings", listing_row, "id and name")
        _created(ctx, "listing", name)
        ctx.listing_ids[external_id] = listing_row
        for location in _list(listing, "locations"):
            _import_location(ctx, "listing", listing_row, location, label)

    _attempt(ctx, label, work)


def _import_relationship(ctx: _Context, relationship: Any) -> None:
    def work() -> None:
        if not isinstance(relationship, dict):
            raise RecordError("it is not an object")
        for key in ("source_id", "source_type", "target_id", "target_type"):
            if not isinstance(relationship.get(key), str) or not relationship.get(key):
                raise RecordError(f"it has no {key}")
        _note_unknown_keys(ctx, relationship, RELATIONSHIP_KEYS, "relationship")
        row = store.new_row(ctx.conn, "relationships", {"workspace_id": ctx.workspace_id},
                            pending=("source_type", "source_external_id", "target_type", "target_external_id"))
        _fill(ctx, "relationships", row, {
            "source_type": relationship["source_type"],
            "source_external_id": relationship["source_id"],
            "target_type": relationship["target_type"],
            "target_external_id": relationship["target_id"],
            "role": relationship.get("role"),
        })
        _check_complete(ctx, "relationships", row, "source and target")
        _created(ctx, "relationship", f"{relationship['source_id']} to {relationship['target_id']}")

    _attempt(ctx, "relationship", work)


def _import_old_amenities(ctx: _Context, workspace: dict[str, Any], relationships: list[Any]) -> None:
    """Older files list each amenity once, then link it to listings and resources by relationship.

    Each link becomes its own amenity record on the listing or resource it belongs to, so the
    original name is kept with that owner.
    """
    described = {a["id"]: a for a in _list(workspace, "amenities")
                 if isinstance(a, dict) and isinstance(a.get("id"), str)}
    linked: set[str] = set()
    for relationship in relationships:
        if not isinstance(relationship, dict) or relationship.get("source_type") != "amenity":
            continue
        amenity_id = str(relationship.get("source_id"))
        target_type = relationship.get("target_type")
        target_id = relationship.get("target_id")
        linked.add(amenity_id)

        def work(amenity_id=amenity_id, target_type=target_type, target_id=target_id) -> None:
            amenity = described.get(amenity_id)
            if amenity is None:
                raise RecordError("it is linked but not described in the amenities list")
            if target_type == "listing":
                owner_column, owner_id = "listing_id", ctx.listing_ids.get(target_id)
            elif target_type == "resource":
                owner_column, owner_id = "resource_id", ctx.resource_ids.get(target_id)
            else:
                raise RecordError(f"it is linked to a {target_type}, which is not supported")
            if owner_id is None:
                raise RecordError(f"it is linked to '{target_id}', which was not saved")
            name = amenity.get("name")
            if not isinstance(name, str) or not name.strip():
                raise RecordError("it has no name")
            _note_unknown_keys(ctx, amenity, AMENITY_OLD_KEYS, f"amenity '{amenity_id}'")
            row = store.new_row(ctx.conn, "amenities", {owner_column: owner_id}, pending=("original_name",))
            _fill(ctx, "amenities", row, {
                "external_id": amenity_id,
                "original_name": name,
                "category": amenity.get("category"),
                "description": amenity.get("description"),
            })
            _check_complete(ctx, "amenities", row, "name")
            _created(ctx, "amenity", name)

        _attempt(ctx, f"amenity '{amenity_id}' linked to {target_type} '{target_id}'", work)

    for amenity_id, amenity in described.items():
        if amenity_id not in linked:
            _error(ctx, f"amenity '{amenity_id}'",
                   "it is not linked to any listing or resource, so it was not saved. Its details: "
                   + json.dumps(amenity, ensure_ascii=False))


def _derive_listing_links(ctx: _Context, workspace: dict[str, Any]) -> None:
    """Make sure every listing > rule and listing > resource link in the file is a relationship row.

    Some files (such as the USVI file) say which rules and resources a listing uses only in
    rule_ids and composition. Each such link becomes a relationship row, unless the file's
    relationships list already has it. Nothing is invented: a link is made only when the
    file names both ends, and each link is logged as a record created.
    """
    existing = {
        (row["source_external_id"], row["target_external_id"])
        for row in ctx.conn.execute(
            "SELECT source_external_id, target_external_id FROM relationships "
            "WHERE workspace_id = ? AND source_type = 'listing'", (ctx.workspace_id,))
    }

    def link(listing_id: str, target_type: str, target_id: str, role: str | None) -> None:
        if (listing_id, target_id) in existing:
            return
        existing.add((listing_id, target_id))

        def work() -> None:
            row = store.new_row(ctx.conn, "relationships", {"workspace_id": ctx.workspace_id},
                                pending=("source_type", "source_external_id", "target_type", "target_external_id"))
            _fill(ctx, "relationships", row, {
                "source_type": "listing",
                "source_external_id": listing_id,
                "target_type": target_type,
                "target_external_id": target_id,
                "role": role,
            })
            _check_complete(ctx, "relationships", row, "source and target")
            _created(ctx, "relationship", f"listing {listing_id} to {target_type} {target_id}")

        _attempt(ctx, f"link listing {listing_id} to {target_type} {target_id}", work)

    for listing in _list(workspace, "listings"):
        if not isinstance(listing, dict) or listing.get("id") not in ctx.listing_ids:
            continue
        listing_id = listing["id"]
        for rule_id in listing.get("rule_ids") or []:
            if rule_id in ctx.rule_ids:
                link(listing_id, "rule", rule_id, None)
            else:
                _queue(ctx, "import problem", workspace_id=ctx.workspace_id,
                       message=f"listing '{listing_id}' lists rule '{rule_id}', which is not in this workspace; no link was made")
        for slot in listing.get("composition") or []:
            if not isinstance(slot, dict):
                continue
            for resource_id in slot.get("resource_ids") or []:
                if resource_id in ctx.resource_ids:
                    link(listing_id, "resource", resource_id, slot.get("slot"))
                else:
                    _queue(ctx, "import problem", workspace_id=ctx.workspace_id,
                           message=f"listing '{listing_id}' uses resource '{resource_id}', which is not in this workspace; no link was made")


def _link_rooms_to_buildings(ctx: _Context, relationships: list[Any]) -> None:
    """A building is the source of a resource > resource link; the room is the target."""
    for relationship in relationships:
        if isinstance(relationship, dict) and relationship.get("source_type") == "resource" \
                and relationship.get("target_type") == "resource":
            ctx.parent_links.append((str(relationship.get("target_id")), str(relationship.get("source_id")),
                                     f"link {relationship.get('source_id')} > {relationship.get('target_id')}"))

    for child_id, parent_id, label in ctx.parent_links:
        child_row = ctx.resource_ids.get(child_id)
        parent_row = ctx.resource_ids.get(parent_id)
        if child_row is None:
            continue  # the child itself was not saved; already logged
        if parent_row is None:
            _queue(ctx, "import problem", workspace_id=ctx.workspace_id,
                   message=f"{label}: its building '{parent_id}' was not saved, so the room is not linked to one")
            continue
        _attempt(ctx, f"{label} parent link",
                 lambda child_row=child_row, parent_row=parent_row:
                 _fill(ctx, "resources", child_row, {"parent_id": parent_row}))
    ctx.parent_links = []


def _note_rooms_without_buildings(ctx: _Context) -> None:
    rows = ctx.conn.execute(
        "SELECT name FROM resources WHERE workspace_id = ? AND type = 'room' AND parent_id IS NULL",
        (ctx.workspace_id,),
    ).fetchall()
    for row in rows:
        _queue(ctx, "import problem", workspace_id=ctx.workspace_id,
               message=f"room '{row['name']}' is not linked to a building")


# ---------------------------------------------------------------- filling, checking, logging

def _fill(ctx: _Context, table: str, row_id: int, values: dict[str, Any]) -> None:
    """Fill values through the store. Field-level detail is kept in field_sources, not in the log.

    Only a skipped value that a person edited by hand is a problem worth a log line.
    """
    result = store.fill_from_import(ctx.conn, table, row_id, values, source_kind="scrape", source_id=ctx.source_id)
    for name, reason in result.skipped:
        if reason != "already has a value":
            _queue(ctx, "import problem", workspace_id=ctx.workspace_id, field=f"{table}.{name}",
                   message=f"not changed: {reason}", record=f"{table} row {row_id}")


def _created(ctx: _Context, kind: str, label: str) -> None:
    """One log line per record created."""
    _queue(ctx, "record created", workspace_id=ctx.workspace_id, record=kind, message=str(label))


def _check_complete(ctx: _Context, table: str, row_id: int, friendly: str) -> None:
    if store.pending_fields(ctx.conn, table, row_id):
        raise RecordError(f"it is missing its {friendly}")


def _attempt(ctx: _Context, label: str, work: Callable[[], None]) -> None:
    """Run one record in its own savepoint. A failure undoes only that record and is logged."""
    mark = len(ctx.logs)
    try:
        with store._tx(ctx.conn):
            work()
    except RecordError as error:
        del ctx.logs[mark:]
        _error(ctx, label, str(error))
    except (sqlite3.Error, ValueError, TypeError, KeyError) as error:
        del ctx.logs[mark:]
        _error(ctx, label, f"unexpected problem ({type(error).__name__}): {error}")


def _note_unknown_keys(ctx: _Context, item: dict[str, Any], known: set[str], where: str) -> None:
    for key in item:
        if key not in known:
            _queue(ctx, "import problem", workspace_id=ctx.workspace_id,
                   message=f"{where}: field '{key}' is not used by the importer, so it was not saved")


def _note_unknown_top_level(ctx: _Context, data: dict[str, Any]) -> None:
    for key in data:
        if key not in {"schema_version", "workspaces"}:
            _queue(ctx, "import problem", message=f"file: top-level field '{key}' is not used, so it was not saved")


def _error(ctx: _Context, label: str, reason: str) -> None:
    """A record that was skipped. Counted in the import's error total."""
    ctx.job.errors += 1
    ctx.error_logs.append({
        "action": "import problem", "record": label, "message": f"skipped, could not be read: {reason}",
        "is_error": 1,
    })


def _clock(ctx: _Context, rule: dict[str, Any], key: str) -> Any:
    """A check-in or check-out time in 24-hour form. Converted values and unreadable ones are logged."""
    original = rule.get(key)
    value, status = clock.to_24h(original)
    name = rule.get("name") or rule.get("id") or "a rule"
    if status == clock.CONVERTED:
        _queue(ctx, "time converted", workspace_id=ctx.workspace_id, field=key, new=str(value),
               record=str(name), message=f"{key.replace('_', ' ')} '{original}' changed to 24-hour '{value}'")
    elif status == clock.UNREADABLE:
        _queue(ctx, "import problem", workspace_id=ctx.workspace_id, field=key, record=str(name), is_error=1,
               message=f"{key.replace('_', ' ')} '{original}' cannot be read as a time; left as it is")
    return value


def _queue(ctx: _Context, action: str, *, workspace_id: int | None = None, field: str | None = None,
           new: str | None = None, value_source: str | None = None, record: str | None = None,
           message: str | None = None, is_error: int = 0) -> None:
    ctx.logs.append({
        "action": action, "workspace_id": workspace_id, "field": field, "new": new,
        "value_source": value_source, "record": record, "message": message, "is_error": is_error,
    })


def _flush_logs(ctx: _Context) -> None:
    """Write the queued activity lines in one batch."""
    entries = ctx.logs + ctx.error_logs
    ctx.logs.clear()
    ctx.error_logs.clear()
    if not entries:
        return
    now_local, now_utc = store.local_now(), store.utc_now()
    rows = [(
        now_local, now_utc, entry["action"], entry.get("workspace_id"), entry.get("field"),
        entry.get("new"), entry.get("value_source"), ctx.file_name, entry.get("record"),
        entry.get("message"), entry.get("is_error", 0),
    ) for entry in entries]
    ctx.conn.executemany(
        "INSERT INTO activity_log (created_local, created_utc, action, workspace_id, field, new_value, "
        "value_source, file_name, record, message, is_error) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        rows,
    )


def _write_log(ctx: _Context, action: str, *, workspace_id: int | None = None, field: str | None = None,
               new: str | None = None, value_source: str | None = None, record: str | None = None,
               message: str | None = None, is_error: int = 0) -> None:
    store.insert(ctx.conn, "activity_log", {
        "created_local": store.local_now(),
        "created_utc": store.utc_now(),
        "action": action,
        "workspace_id": workspace_id,
        "field": field,
        "new_value": new,
        "value_source": value_source,
        "file_name": ctx.file_name,
        "record": record,
        "message": message,
        "is_error": is_error,
    })


def _count_saved(conn: sqlite3.Connection, import_id: int) -> dict[str, int]:
    """Counts come from the database, so a rolled-back record is never counted."""
    counts: dict[str, int] = {}
    counts["workspaces"] = conn.execute(
        "SELECT COUNT(*) FROM workspaces WHERE import_id = ?", (import_id,)).fetchone()[0]
    scoped = "workspace_id IN (SELECT id FROM workspaces WHERE import_id = ?)"
    for table in ("identities", "resources", "rules", "files", "listings", "relationships"):
        counts[table] = conn.execute(f"SELECT COUNT(*) FROM {table} WHERE {scoped}", (import_id,)).fetchone()[0]
    counts["amenities"] = conn.execute(
        "SELECT COUNT(*) FROM amenities WHERE resource_id IN (SELECT id FROM resources WHERE " + scoped + ") "
        "OR listing_id IN (SELECT id FROM listings WHERE " + scoped + ")",
        (import_id, import_id)).fetchone()[0]
    return counts


def _finish(ctx: _Context, status: str, message: str | None = None) -> None:
    """Write the one summary line for this import and close the imports row."""
    if ctx.conn.in_transaction:
        ctx.conn.commit()
    counts = _count_saved(ctx.conn, ctx.import_id) if status == "done" else {}
    ctx.job.counts = counts
    ctx.job.state = status
    ctx.job.message = message or ""
    summary = {"status": status, "counts": counts, "records_skipped": ctx.job.errors}
    if message:
        summary["reason"] = message
    _write_log(ctx, "import summary", message=json.dumps(summary, sort_keys=True))
    ctx.conn.execute(
        "UPDATE imports SET status = ?, counts_json = ?, error_count = ?, finished_utc = ?, message = ? WHERE id = ?",
        (status, json.dumps(counts, sort_keys=True), ctx.job.errors, store.utc_now(), message, ctx.import_id),
    )
    ctx.conn.commit()


def _label(kind: str, item: dict[str, Any]) -> str:
    """Names a record in the log: its name if it has one, otherwise its id."""
    if item.get("name"):
        return f"{kind} '{item['name']}'"
    if item.get("id"):
        return f"{kind} '{item['id']}'"
    return kind


def _list(container: dict[str, Any], key: str) -> list[Any]:
    value = container.get(key, [])
    return value if isinstance(value, list) else []
