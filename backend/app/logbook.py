"""The activity log page: newest first, paged, with filters, and a CSV download. Read only."""

from __future__ import annotations

import csv
import io
import sqlite3
from typing import Any

COLUMNS = ["id", "when", "workspace", "listing", "action", "field", "old_value", "new_value", "file_name",
           "record", "message", "error"]
CSV_LIMIT = 50_000


def _where(workspace_id: int | None, action: str | None, errors_only: bool,
           date_from: str | None, date_to: str | None, workspace: str | None = None) -> tuple[str, list[Any]]:
    clauses: list[str] = []
    args: list[Any] = []
    if workspace:
        clauses.append("w.name LIKE ?")
        args.append(f"%{workspace.strip()}%")
    if date_from:
        clauses.append("substr(a.created_local, 1, 10) >= ?")
        args.append(date_from)
    if date_to:
        clauses.append("substr(a.created_local, 1, 10) <= ?")
        args.append(date_to)
    if workspace_id is not None:
        clauses.append("a.workspace_id = ?")
        args.append(workspace_id)
    if action:
        clauses.append("a.action = ?")
        args.append(action)
    if errors_only:
        clauses.append("a.is_error = 1")
    return (" WHERE " + " AND ".join(clauses)) if clauses else "", args


_FROM = """FROM activity_log a LEFT JOIN workspaces w ON w.id = a.workspace_id LEFT JOIN listings l ON l.id = a.listing_id"""

_SELECT = """SELECT a.id, a.created_local AS when_local, w.name AS workspace, l.name AS listing, a.action,
       a.field, a.old_value, a.new_value, a.file_name, a.record, a.message, a.is_error
"""


def page(conn: sqlite3.Connection, *, workspace_id: int | None = None, action: str | None = None,
         errors_only: bool = False, date_from: str | None = None, date_to: str | None = None,
         workspace: str | None = None, offset: int = 0, limit: int = 50) -> dict[str, Any]:
    where, args = _where(workspace_id, action, errors_only, date_from, date_to, workspace)
    total = conn.execute(f"SELECT COUNT(*) {_FROM}{where}", args).fetchone()[0]
    rows = conn.execute(f"{_SELECT}{_FROM}{where} ORDER BY a.id DESC LIMIT ? OFFSET ?",
                        [*args, limit, offset]).fetchall()
    actions = [r[0] for r in conn.execute("SELECT DISTINCT action FROM activity_log ORDER BY action")]
    return {"total": total, "offset": offset, "limit": limit, "actions": actions,
            "items": [_row(r) for r in rows]}


def csv_text(conn: sqlite3.Connection, **filters: Any) -> str:
    where, args = _where(filters.get("workspace_id"), filters.get("action"), bool(filters.get("errors_only")),
                         filters.get("date_from"), filters.get("date_to"), filters.get("workspace"))
    rows = conn.execute(f"{_SELECT}{_FROM}{where} ORDER BY a.id DESC LIMIT ?", [*args, CSV_LIMIT]).fetchall()
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(COLUMNS)
    for r in rows:
        item = _row(r)
        writer.writerow([item[c] for c in COLUMNS])
    return out.getvalue()


def _row(r: sqlite3.Row) -> dict[str, Any]:
    return {"id": r["id"], "when": r["when_local"], "workspace": r["workspace"] or "",
            "listing": r["listing"] or "", "action": r["action"], "field": r["field"] or "",
            "old_value": r["old_value"] or "", "new_value": r["new_value"] or "", "file_name": r["file_name"] or "",
            "record": r["record"] or "", "message": r["message"] or "", "error": bool(r["is_error"])}
