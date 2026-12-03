import os
import shutil
import sqlite3
import uuid
from pathlib import Path

from typing import Any, Callable

from fastapi import Body, FastAPI, File, Form, HTTPException, Query, Response, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel

from . import bulk, calendar_pricing, db, drop_apply, editor, exporter, geocode, importer, logbook, season_dates
from .db import PROJECT_ROOT

app = FastAPI(title="NSA Task Force")
UPLOAD_DIR = PROJECT_ROOT / "uploads"  # gitignored; temporary, removed once copied to imports/
DROP_UPLOAD_DIR = UPLOAD_DIR / "drops"


class ImportRequest(BaseModel):
    path: str


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/api/imports/upload", status_code=202)
def upload_import(file: UploadFile = File(...)) -> dict[str, object]:
    """Upload a JSON scrape file and import it in the background."""
    name = Path(file.filename or "upload.json").name
    if not name.lower().endswith(".json"):
        raise HTTPException(status_code=400, detail="the file must be a .json file")
    UPLOAD_DIR.mkdir(exist_ok=True)
    stored = UPLOAD_DIR / f"{uuid.uuid4().hex}.json"
    with stored.open("wb") as target:
        shutil.copyfileobj(file.file, target)
    job = importer.start_import(stored, file_name=name, keep_copy=True)
    return {"import_id": job.import_id, "state": job.state, "file_name": job.file_name}


@app.post("/api/imports", status_code=202)
def start_import(request: ImportRequest) -> dict[str, object]:
    """Import a file that is already on this computer (used by tests and scripts)."""
    path = Path(request.path).expanduser()
    if not path.is_file():
        raise HTTPException(status_code=400, detail=f"no file at {path}")
    job = importer.start_import(path)
    return {"import_id": job.import_id, "state": job.state, "file_name": job.file_name}


@app.get("/api/imports/{import_id}")
def import_progress(import_id: int) -> dict[str, object]:
    job = importer.JOBS.get(import_id)
    if job is not None:
        return {
            "import_id": import_id, "file_name": job.file_name, "state": job.state,
            "total": job.total, "processed": job.processed, "errors": job.errors,
            "counts": job.counts, "message": job.message,
        }
    conn = db.connect()
    try:
        row = conn.execute("SELECT * FROM imports WHERE id = ?", (import_id,)).fetchone()
    finally:
        conn.close()
    if row is None:
        raise HTTPException(status_code=404, detail="no such import")
    return {
        "import_id": import_id, "file_name": row["file_name"], "state": row["status"],
        "total": None, "processed": None, "errors": row["error_count"],
        "counts": row["counts_json"], "message": row["message"] or "",
    }


@app.post("/api/imports/{import_id}/standard-access")
def add_standard_access(import_id: int) -> dict[str, object]:
    """Add the standard public access policy to every listing in the import that has none."""
    conn = db.connect()
    try:
        if conn.execute("SELECT 1 FROM imports WHERE id = ?", (import_id,)).fetchone() is None:
            raise HTTPException(status_code=404, detail="no such import")
        try:
            return bulk.apply_standard_access(conn, import_id)
        except bulk.BulkError as error:
            raise HTTPException(status_code=409, detail=str(error)) from error
    finally:
        conn.close()


@app.get("/api/workspaces/{workspace_id}/listings")
def get_workspace_listings(workspace_id: int, search: str = "", status: str = "all", type: str = "",
                           offset: int = Query(0, ge=0), limit: int = Query(24, ge=1, le=100),
                           around: int | None = None, window: int = Query(3, ge=0, le=20)) -> dict[str, Any]:
    return _run(lambda conn: editor.workspace_listings(conn, workspace_id, search, status, type, offset, limit,
                                                       around, window))


@app.post("/api/workspaces/{workspace_id}/people/undo")
def post_undo_people(workspace_id: int) -> list[dict[str, Any]]:
    return _run(lambda conn: editor.undo_people(conn, workspace_id))


@app.post("/api/workspaces/{workspace_id}/people")
def post_person(workspace_id: int, values: dict[str, Any] = Body(...)) -> list[dict[str, Any]]:
    return _run(lambda conn: editor.add_person(conn, workspace_id, values))


@app.patch("/api/workspaces/{workspace_id}/people/{person_id}")
def patch_person(workspace_id: int, person_id: int, values: dict[str, Any] = Body(...)) -> list[dict[str, Any]]:
    return _run(lambda conn: editor.edit_person(conn, workspace_id, person_id, values))


@app.delete("/api/workspaces/{workspace_id}/people/{person_id}")
def delete_person(workspace_id: int, person_id: int) -> list[dict[str, Any]]:
    return _run(lambda conn: editor.remove_person(conn, workspace_id, person_id))


@app.post("/api/workspaces/{workspace_id}/photos/allow-all")
def post_allow_all_photos(workspace_id: int) -> dict[str, Any]:
    return _run(lambda conn: editor.allow_all_photos(conn, workspace_id))


@app.get("/api/settings/photo-sources")
def get_photo_sources() -> list[dict[str, Any]]:
    return _run(lambda conn: editor.approved_sources(conn))


@app.post("/api/settings/photo-sources")
def post_photo_source(values: dict[str, Any] = Body(...)) -> list[dict[str, Any]]:
    return _run(lambda conn: editor.add_approved_source(conn, str(values.get("domain") or "")))


@app.delete("/api/settings/photo-sources/{source_id}")
def delete_photo_source(source_id: int) -> list[dict[str, Any]]:
    return _run(lambda conn: editor.remove_approved_source(conn, source_id))


@app.get("/api/workspaces/{workspace_id}/villa-suggestion")
def get_villa_suggestion(workspace_id: int) -> dict[str, Any]:
    """Stay listings with Villa in the name that are not marked yet. Shown as a suggestion; nothing changes here."""
    conn = db.connect()
    try:
        rows = bulk.villa_candidates(conn, workspace_id)
        return {"count": len(rows), "names": [r["name"] for r in rows], "listings": [{"id": r["id"], "name": r["name"]} for r in rows]}
    finally:
        conn.close()


@app.get("/api/workspaces/{workspace_id}/season-suggestions")
def get_season_suggestions(workspace_id: int) -> dict[str, Any]:
    """Season dates read from rate names. Shown for review; nothing is saved here."""
    conn = db.connect()
    try:
        return {"items": season_dates.suggestions(conn, workspace_id)}
    finally:
        conn.close()


@app.post("/api/workspaces/{workspace_id}/season-suggestions/accept")
def post_accept_season_dates(workspace_id: int, values: dict[str, Any] = Body(...)) -> dict[str, Any]:
    """Save the season dates of the chosen rates (rule_ids). One bulk action, undoable."""
    rule_ids = [int(i) for i in values.get("rule_ids") or []]
    conn = db.connect()
    try:
        return season_dates.accept(conn, workspace_id, rule_ids)
    finally:
        conn.close()


@app.post("/api/workspaces/{workspace_id}/mark-villas")
def post_mark_villas(workspace_id: int, values: dict[str, Any] = Body(...)) -> dict[str, Any]:
    """Mark the suggested listings as villas. The body must say confirm: true."""
    conn = db.connect()
    try:
        ids = [int(i) for i in values["listing_ids"]] if "listing_ids" in values else None
        return bulk.mark_villas(conn, workspace_id, values.get("confirm") is True, ids)
    except bulk.BulkError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    finally:
        conn.close()


@app.post("/api/bulk-actions/{action_id}/undo")
def undo_bulk_action(action_id: int) -> dict[str, int]:
    """Undo a whole bulk action in one step."""
    conn = db.connect()
    try:
        return bulk.undo_bulk(conn, action_id)
    except bulk.BulkError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    finally:
        conn.close()


# ---------- pages: workspaces, listings, edits ----------

def _run(action: Callable[[Any], Any]) -> Any:
    """Open the database, run one action, and turn editing errors into plain HTTP errors."""
    conn = db.connect()
    try:
        return action(conn)
    except editor.NotFound as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except editor.EditError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    finally:
        conn.close()


@app.get("/api/imports/{import_id}/workspaces")
def import_workspaces(import_id: int) -> list[dict[str, Any]]:
    return _run(lambda conn: editor.import_workspaces(conn, import_id))


@app.get("/api/imports-recent")
def recent_imports() -> list[dict[str, Any]]:
    return _run(lambda conn: [dict(r) for r in conn.execute(
        "SELECT id, file_name, status, error_count FROM imports ORDER BY id DESC LIMIT 20")])


@app.get("/api/workspaces")
def list_workspaces(search: str = "", not_ready: bool = False, offset: int = 0, limit: int = 50) -> dict[str, Any]:
    limit = max(1, min(limit, 200))
    return _run(lambda conn: editor.workspaces(conn, search, not_ready, max(0, offset), limit))


@app.get("/api/price-check")
def price_check_page(workspace_id: int | None = None) -> dict[str, Any]:
    return _run(lambda conn: editor.price_check_page(conn, workspace_id))


@app.get("/api/workspaces/{workspace_id}")
def get_workspace(workspace_id: int) -> dict[str, Any]:
    return _run(lambda conn: editor.workspace_detail(conn, workspace_id))


@app.get("/api/geocode")
def get_geocode(q: str = "") -> dict[str, Any]:
    """Address lookup (OpenStreetMap Nominatim). Results are cached; nothing about the listing is sent."""
    conn = db.connect()
    try:
        return geocode.search(conn, q)
    except geocode.LookupUnavailable as error:
        raise HTTPException(status_code=503, detail=str(error)) from error
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    finally:
        conn.close()


@app.get("/api/listings/{listing_id}")
def get_listing(listing_id: int) -> dict[str, Any]:
    return _run(lambda conn: editor.listing_detail(conn, listing_id))


@app.patch("/api/listings/{listing_id}")
def patch_listing(listing_id: int, values: dict[str, Any] = Body(...)) -> dict[str, Any]:
    return _run(lambda conn: editor.set_listing_fields(conn, listing_id, values))


@app.patch("/api/listings/{listing_id}/locations/head-office")
def patch_head_office(listing_id: int, values: dict[str, Any] = Body(...)) -> dict[str, Any]:
    return _run(lambda conn: editor.set_head_office(conn, listing_id, values))


@app.patch("/api/listings/{listing_id}/locations/resources/{resource_id}")
def patch_resource_location(listing_id: int, resource_id: int, values: dict[str, Any] = Body(...)) -> dict[str, Any]:
    return _run(lambda conn: editor.set_resource_location(conn, listing_id, resource_id, values))


@app.post("/api/listings/{listing_id}/locations/save")
def post_save_locations(listing_id: int, values: dict[str, Any] = Body(...)) -> dict[str, Any]:
    return _run(lambda conn: editor.save_locations(conn, listing_id, values.get("changes")))


@app.post("/api/listings/{listing_id}/locations/points")
def post_point(listing_id: int, values: dict[str, Any] = Body(...)) -> dict[str, Any]:
    return _run(lambda conn: editor.add_point(conn, listing_id, str(values.get("role") or ""), values))


@app.patch("/api/listings/{listing_id}/locations/points/{point_id}")
def patch_point(listing_id: int, point_id: int, values: dict[str, Any] = Body(...)) -> dict[str, Any]:
    return _run(lambda conn: editor.edit_point(conn, listing_id, point_id, values))


@app.delete("/api/listings/{listing_id}/locations/points/{point_id}")
def delete_point(listing_id: int, point_id: int) -> dict[str, Any]:
    return _run(lambda conn: editor.remove_point(conn, listing_id, point_id))


@app.post("/api/listings/{listing_id}/locations/points/from-resource/{resource_id}")
def post_point_from_resource(listing_id: int, resource_id: int) -> dict[str, Any]:
    return _run(lambda conn: editor.copy_resource_as_meeting_point(conn, listing_id, resource_id))


@app.patch("/api/listings/{listing_id}/owner")
def patch_owner(listing_id: int, values: dict[str, Any] = Body(...)) -> dict[str, Any]:
    return _run(lambda conn: editor.set_owner(conn, listing_id, values))


@app.post("/api/listings/{listing_id}/price-rules")
def post_price_rule(listing_id: int, values: dict[str, Any] = Body(...)) -> dict[str, Any]:
    return _run(lambda conn: editor.add_price_rule(
        conn, listing_id, values.get("amount"), str(values.get("frequency", "")), str(values.get("name") or "Rate"),
        values.get("season_start"), values.get("season_end"), values.get("min_days"),
        str(values.get("kind") or "rate"), values.get("description"), values.get("scope"),
        values.get("week_days")))


@app.patch("/api/listings/{listing_id}/times")
def patch_times(listing_id: int, values: dict[str, Any] = Body(...)) -> dict[str, Any]:
    return _run(lambda conn: editor.set_listing_times(conn, listing_id, values.get("check_in"), values.get("check_out")))


@app.post("/api/listings/{listing_id}/blocked-dates")
def post_blocked_dates(listing_id: int, values: dict[str, Any] = Body(...)) -> dict[str, Any]:
    return _run(lambda conn: editor.add_blocked_dates(conn, listing_id, values.get("start"), values.get("end")))


@app.patch("/api/listings/{listing_id}/resources/{resource_id}/capacity")
def patch_capacity(listing_id: int, resource_id: int, values: dict[str, Any] = Body(...)) -> dict[str, Any]:
    return _run(lambda conn: editor.set_capacity(conn, listing_id, resource_id, values.get("guests")))


@app.get("/api/listings/{listing_id}/calendar")
def get_calendar(listing_id: int, year: int, month: int) -> dict[str, Any]:
    """One month of the calendar: every day's price and the rules behind it."""
    return _run(lambda conn: calendar_pricing.month(conn, listing_id, year, month))


@app.post("/api/listings/{listing_id}/calendar/change")
def post_calendar_change(listing_id: int, values: dict[str, Any] = Body(...)) -> dict[str, Any]:
    """One change from the calendar. values.action says which; the rest are its fields."""
    return _run(lambda conn: calendar_pricing.change(conn, listing_id, str(values.get("action", "")), values))


@app.post("/api/listings/{listing_id}/policies")
def post_policy(listing_id: int, values: dict[str, Any] = Body(...)) -> dict[str, Any]:
    return _run(lambda conn: editor.add_policy(
        conn, listing_id, str(values.get("kind") or ""), str(values.get("name") or ""),
        str(values.get("value") or ""), str(values.get("description") or "")))


def _log_filters(workspace_id: int | None, action: str | None, errors_only: bool,
                 date_from: str | None, date_to: str | None, workspace: str | None) -> dict[str, Any]:
    return {"workspace_id": workspace_id, "action": action or None, "errors_only": errors_only,
            "date_from": date_from or None, "date_to": date_to or None, "workspace": workspace or None}


@app.get("/api/log")
def get_log(workspace_id: int | None = None, action: str | None = None, errors_only: bool = False,
            date_from: str | None = None, date_to: str | None = None, workspace: str | None = None,
            offset: int = 0, limit: int = 50) -> dict[str, Any]:
    limit = max(1, min(limit, 200))
    filters = _log_filters(workspace_id, action, errors_only, date_from, date_to, workspace)
    return _run(lambda conn: logbook.page(conn, **filters, offset=max(0, offset), limit=limit))


@app.get("/api/log.csv")
def get_log_csv(workspace_id: int | None = None, action: str | None = None, errors_only: bool = False,
                date_from: str | None = None, date_to: str | None = None, workspace: str | None = None) -> Response:
    filters = _log_filters(workspace_id, action, errors_only, date_from, date_to, workspace)
    text = _run(lambda conn: logbook.csv_text(conn, **filters))
    return Response(content=text, media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="activity-log.csv"'})


@app.post("/api/exports")
def post_export(values: dict[str, Any] = Body(...)) -> Any:
    """Export chosen workspaces (mode workspaces) or every ready listing (mode ready). Refusals list their reasons."""
    mode = str(values.get("mode") or "")
    ids = [int(i) for i in values.get("ids") or []]
    conn = db.connect()
    try:
        return exporter.save_export(conn, mode, ids)
    except exporter.ExportRefused as error:
        raise HTTPException(status_code=409, detail={
            "message": "NOT SAVED: the importer would refuse this export. Nothing was saved.",
            "reasons": [str(problem) for problem in error.problems]})
    except ValueError as error:
        raise HTTPException(status_code=400, detail=f"NOT SAVED: {error}")
    finally:
        conn.close()


@app.post("/api/listings/{listing_id}/price-checks")
def post_price_check(listing_id: int, values: dict[str, Any] = Body(...)) -> dict[str, Any]:
    return _run(lambda conn: editor.keep_price_flag(conn, listing_id, int(values["rule_id"]), str(values["flag"])))


@app.post("/api/listings/{listing_id}/rule-links/{link_id}/merge-duplicate")
def post_merge_duplicate(listing_id: int, link_id: int) -> dict[str, Any]:
    return _run(lambda conn: editor.merge_duplicate(conn, listing_id, link_id))


@app.post("/api/listings/{listing_id}/cancellation")
def post_cancellation(listing_id: int, values: dict[str, Any] = Body(...)) -> dict[str, Any]:
    return _run(lambda conn: editor.add_cancellation_policy(conn, listing_id, values.get("description")))


@app.post("/api/listings/{listing_id}/rule-links")
def post_rule_link(listing_id: int, values: dict[str, Any] = Body(...)) -> dict[str, Any]:
    return _run(lambda conn: editor.link_rule(conn, listing_id, int(values.get("rule_id", 0))))


@app.post("/api/listings/{listing_id}/photos")
def post_photos(listing_id: int, values: dict[str, Any] = Body(...)) -> dict[str, Any]:
    urls = values.get("urls")
    if not isinstance(urls, list) or not all(isinstance(u, str) for u in urls):
        raise HTTPException(status_code=400, detail="send the photo links as a list of text")
    return _run(lambda conn: editor.add_photos(conn, listing_id, urls))


@app.patch("/api/listings/{listing_id}/photos/{file_id}")
def patch_photo(listing_id: int, file_id: int, values: dict[str, Any] = Body(...)) -> dict[str, Any]:
    def change(conn: sqlite3.Connection) -> dict[str, Any]:
        result: dict[str, Any] = {}
        if "permission" in values:
            result = editor.set_photo_permission(conn, listing_id, file_id, str(values["permission"]))
        if values.get("cover") is True:
            result = editor.set_cover(conn, listing_id, file_id)
        return result or editor.listing_detail(conn, listing_id)
    return _run(change)


@app.delete("/api/listings/{listing_id}/photos/{file_id}")
def delete_photo(listing_id: int, file_id: int) -> dict[str, Any]:
    return _run(lambda conn: editor.remove_photo(conn, listing_id, file_id))


def _project_path(path: Path) -> str:
    """Shows a path relative to the project when it is inside it, and in full otherwise (tests use a temp folder)."""
    try:
        return str(path.relative_to(PROJECT_ROOT))
    except ValueError:
        return str(path)


@app.post("/api/listings/{listing_id}/drop")
async def post_drop(listing_id: int, files: list[UploadFile] = File(default=[]), text: str = Form(default="")) -> dict[str, Any]:
    DROP_UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    pieces = []
    for f in files:
        data = await f.read()
        if not data:
            continue
        safe = Path(f.filename or "drop.bin").name
        stored = DROP_UPLOAD_DIR / f"{uuid.uuid4().hex}-{safe}"
        stored.write_bytes(data)
        pieces.append({"name": safe, "mime_type": f.content_type, "data": data, "stored_path": _project_path(stored)})
    if text and text.strip():
        pieces.append({"name": "pasted text", "text": text.strip()})
    if not pieces:
        raise HTTPException(status_code=400, detail="drop a file or paste some text first")
    return _run(lambda conn: drop_apply.apply_drop(conn, listing_id, pieces))


@app.post("/api/listings/{listing_id}/drops/{drop_id}/undo")
def post_undo_drop(listing_id: int, drop_id: int) -> dict[str, Any]:
    return _run(lambda conn: drop_apply.undo_drop(conn, listing_id, drop_id))


@app.post("/api/listings/{listing_id}/drops/{drop_id}/photo")
def post_drop_photo(listing_id: int, drop_id: int, values: dict[str, Any] = Body(...)) -> dict[str, Any]:
    add = values.get("add_as_photo")
    if not isinstance(add, bool):
        raise HTTPException(status_code=400, detail="say whether to add the picture as a photo (true or false)")
    return _run(lambda conn: drop_apply.answer_photo_question(conn, listing_id, drop_id, add))


@app.post("/api/listings/{listing_id}/drops/choices")
def post_drop_choice(listing_id: int, values: dict[str, Any] = Body(...)) -> dict[str, Any]:
    choice = values.get("choice")
    if not isinstance(choice, dict):
        raise HTTPException(status_code=400, detail="missing choice")
    use_theirs = bool(values.get("use_theirs"))
    return _run(lambda conn: drop_apply.resolve_choice(conn, listing_id, choice, use_theirs))


@app.delete("/api/listings/{listing_id}/rule-links/{link_id}")
def delete_rule_link(listing_id: int, link_id: int) -> dict[str, Any]:
    return _run(lambda conn: editor.unlink_rule(conn, listing_id, link_id))


@app.patch("/api/listings/{listing_id}/rules/{rule_id}")
def patch_rule(listing_id: int, rule_id: int, values: dict[str, Any] = Body(...)) -> dict[str, Any]:
    return _run(lambda conn: editor.edit_rule(conn, listing_id, rule_id, values))


@app.post("/api/listings/{listing_id}/rooms")
def post_room(listing_id: int, values: dict[str, Any] = Body(...)) -> dict[str, Any]:
    return _run(lambda conn: editor.add_room(
        conn, listing_id, int(values.get("building_id", 0)), str(values.get("name") or ""),
        str(values.get("subkind") or "room")))


@app.post("/api/listings/{listing_id}/rooms/{building_id}/from-description")
def post_rooms_from_description(listing_id: int, building_id: int, values: dict[str, Any] = Body(...)) -> dict[str, Any]:
    """Preview (confirm false, the default) or create (confirm true) the rooms a description names."""
    text = values.get("text")
    if text is not None and not isinstance(text, str):
        raise HTTPException(status_code=400, detail="send the description as text")
    if values.get("confirm") is True:
        return _run(lambda conn: editor.create_rooms(conn, listing_id, building_id, text))
    return _run(lambda conn: editor.rooms_plan(conn, listing_id, building_id, text))


@app.patch("/api/listings/{listing_id}/rooms/{resource_id}/attributes")
def patch_space_attributes(listing_id: int, resource_id: int, values: dict[str, Any] = Body(...)) -> dict[str, Any]:
    attributes = values.get("values")
    if not isinstance(attributes, dict):
        raise HTTPException(status_code=400, detail="send the attributes as a set of names and values")
    return _run(lambda conn: editor.set_space_attributes(conn, listing_id, resource_id, attributes))


@app.patch("/api/listings/{listing_id}/rooms/{resource_id}")
def patch_room(listing_id: int, resource_id: int, values: dict[str, Any] = Body(...)) -> dict[str, Any]:
    return _run(lambda conn: editor.rename_room(conn, listing_id, resource_id, str(values.get("name") or "")))


@app.delete("/api/listings/{listing_id}/rooms/{resource_id}")
def delete_room(listing_id: int, resource_id: int) -> dict[str, Any]:
    return _run(lambda conn: editor.remove_room(conn, listing_id, resource_id))


@app.post("/api/listings/{listing_id}/rooms/{resource_id}/amenities")
def post_amenity(listing_id: int, resource_id: int, values: dict[str, Any] = Body(...)) -> dict[str, Any]:
    return _run(lambda conn: editor.add_amenity(
        conn, listing_id, resource_id, str(values.get("key") or ""), values.get("quantity"), values.get("details")))


@app.patch("/api/listings/{listing_id}/amenities/{amenity_id}")
def patch_amenity(listing_id: int, amenity_id: int, values: dict[str, Any] = Body(...)) -> dict[str, Any]:
    return _run(lambda conn: editor.edit_amenity(conn, listing_id, amenity_id, values))


@app.delete("/api/listings/{listing_id}/amenities/{amenity_id}")
def delete_amenity(listing_id: int, amenity_id: int) -> dict[str, Any]:
    return _run(lambda conn: editor.remove_amenity(conn, listing_id, amenity_id))


@app.post("/api/listings/{listing_id}/undo")
def post_undo(listing_id: int) -> dict[str, Any]:
    return _run(lambda conn: editor.undo_last(conn, listing_id))


# The built website (frontend/dist, made by `make build`). API routes are defined above, so they win.
# Any other page path gets the site's index.html, and the app's own router takes over from there.
def _site_dir() -> Path:
    configured = os.environ.get("NSA_SITE_DIR")
    return Path(configured) if configured else PROJECT_ROOT / "frontend" / "dist"


@app.get("/", include_in_schema=False)
@app.get("/{page_path:path}", include_in_schema=False)
def built_site(page_path: str = "") -> Response:
    if page_path == "api" or page_path.startswith("api/"):
        raise HTTPException(status_code=404, detail="no such API route")
    site = _site_dir()
    index = site / "index.html"
    if not index.is_file():
        raise HTTPException(status_code=404, detail="the site is not built yet; run make build")
    root = site.resolve()
    target = (site / page_path).resolve() if page_path else index
    if target.is_file() and target.is_relative_to(root):
        return FileResponse(target)
    return FileResponse(index)
