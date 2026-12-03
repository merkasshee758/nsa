"""Reading and writing rows.

Every saved field records where it came from (field_sources). Imports fill only
empty fields and never touch a field that was edited or approved by hand.

Each save runs inside a savepoint, so a failed record can be rolled back on its own
without undoing the records around it.
"""

from __future__ import annotations

import itertools
import sqlite3
import uuid
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Iterator

TABLES = {
    "sources", "imports", "workspaces", "locations", "identities", "resources",
    "amenities", "rules", "files", "listings", "relationships", "history",
    "activity_log", "field_sources", "bulk_actions", "price_checks", "approved_photo_sources", "workspace_history",
    "drops",
}
# Tables whose fields must say where they came from.
TRACKED_TABLES = {
    "workspaces", "locations", "identities", "resources", "amenities", "rules", "files", "listings", "relationships",
}
SOURCE_KINDS = ("scrape", "pdf", "screenshot", "pasted_text", "ai", "me", "bulk")
IMPORT_SOURCE_KINDS = tuple(k for k in SOURCE_KINDS if k not in ("me", "bulk"))
MONEY_COLUMNS = {"value_cents"}
# A new row starts with this marker in its required text fields until a value is filled in.
PENDING = "pending:"

_savepoint_numbers = itertools.count(1)


@dataclass
class FillResult:
    """What an import did to one row: the fields it filled, and the ones it left alone (with the reason)."""

    written: list[str] = field(default_factory=list)
    skipped: list[tuple[str, str]] = field(default_factory=list)


@contextmanager
def _tx(conn: sqlite3.Connection) -> Iterator[None]:
    """A savepoint: everything inside is kept, or everything inside is undone."""
    name = f"sp{next(_savepoint_numbers)}"
    conn.execute(f"SAVEPOINT {name}")
    try:
        yield
    except BaseException:
        conn.execute(f"ROLLBACK TO {name}")
        conn.execute(f"RELEASE {name}")
        raise
    else:
        conn.execute(f"RELEASE {name}")


# Completeness scores (SPEC section 6) are recalculated by every save of a listing or of anything linked to it.
# Outside a batch, each save recalculates its workspace at once. Inside a batch (an import), saves only
# mark the workspace, and flush_scores recalculates each marked workspace once.
SCORE_TABLES = frozenset({"workspaces", "listings", "resources", "rules", "files", "identities",
                          "relationships", "amenities", "locations"})
_score_depth: dict[int, int] = {}
_score_dirty: dict[int, set[int]] = {}


@contextmanager
def score_batch(conn: sqlite3.Connection) -> Iterator[None]:
    key = id(conn)
    _score_depth[key] = _score_depth.get(key, 0) + 1
    try:
        yield
    except BaseException:
        _leave_batch(key)
        _score_dirty.pop(key, None)
        raise
    else:
        _leave_batch(key)
        if _score_depth.get(key, 0) == 0:
            flush_scores(conn)


def _leave_batch(key: int) -> None:
    _score_depth[key] = _score_depth.get(key, 1) - 1
    if _score_depth[key] <= 0:
        _score_depth.pop(key, None)


def flush_scores(conn: sqlite3.Connection) -> None:
    """Recalculate every workspace marked since the last flush."""
    from . import scoring  # imported here to avoid a circular import

    for workspace_id in sorted(_score_dirty.pop(id(conn), set())):
        scoring.refresh_workspace(conn, workspace_id)


def _after_write(conn: sqlite3.Connection, table: str, row_id: int) -> None:
    if table not in SCORE_TABLES:
        return
    from . import scoring  # imported here to avoid a circular import

    workspace_id = scoring.workspace_of(conn, table, row_id)
    if workspace_id is None:
        return
    if _score_depth.get(id(conn), 0) > 0:
        _score_dirty.setdefault(id(conn), set()).add(workspace_id)
    else:
        scoring.refresh_workspace(conn, workspace_id)


def _clear_stale_records(conn: sqlite3.Connection, table: str) -> None:
    """Remove field records of rows that no longer exist, so a new row that reuses their number starts clean."""
    _check_table(table)
    conn.execute(f"DELETE FROM field_sources WHERE table_name = ? AND row_id > "
                 f"(SELECT COALESCE(MAX(id), 0) FROM {table})", (table,))


def insert(
    conn: sqlite3.Connection,
    table: str,
    values: dict[str, Any],
    *,
    source_kind: str | None = None,
    source_id: int | None = None,
) -> int:
    _check_table(table)
    _refuse_decimal_money(table, values)
    if table in TRACKED_TABLES:
        if source_kind is None:
            raise ValueError(f"saving to {table} needs a source: one of {', '.join(SOURCE_KINDS)}")
        _check_source_kind(source_kind)
    now = utc_now()
    columns = ", ".join(values)
    placeholders = ", ".join("?" for _ in values)
    with _tx(conn):
        _clear_stale_records(conn, table)
        cursor = conn.execute(f"INSERT INTO {table} ({columns}) VALUES ({placeholders})", list(values.values()))
        row_id = int(cursor.lastrowid)
        if table in TRACKED_TABLES:
            for name, value in values.items():
                if value is not None:
                    _record_source(conn, table, row_id, name, source_kind, source_id, now, by_hand=source_kind == "me")
    _after_write(conn, table, row_id)
    return row_id


def new_row(conn: sqlite3.Connection, table: str, fixed: dict[str, Any], pending: tuple[str, ...] = ()) -> int:
    """Create an empty row for an import. Its links are set now; its data fields are filled by fill_from_import.

    Fields in `pending` start with the PENDING marker. No source is recorded yet: the source is recorded
    when each value is filled in.
    """
    _check_table(table)
    values = dict(fixed)
    for name in pending:
        values[name] = PENDING + uuid.uuid4().hex
    for name in values:
        _check_field(conn, table, name)
    columns = ", ".join(values)
    placeholders = ", ".join("?" for _ in values)
    with _tx(conn):
        _clear_stale_records(conn, table)
        cursor = conn.execute(f"INSERT INTO {table} ({columns}) VALUES ({placeholders})", list(values.values()))
    row_id = int(cursor.lastrowid)
    _after_write(conn, table, row_id)
    return row_id


def pending_fields(conn: sqlite3.Connection, table: str, row_id: int) -> list[str]:
    row = get(conn, table, row_id) or {}
    return [name for name, value in row.items() if isinstance(value, str) and value.startswith(PENDING)]


def clear_pending(conn: sqlite3.Connection, table: str, row_id: int, names: list[str]) -> None:
    """Set still-pending optional fields back to NULL. Used when the file did not supply them."""
    for name in names:
        _check_field(conn, table, name)
    if names:
        assignments = ", ".join(f"{name} = NULL" for name in names)
        with _tx(conn):
            conn.execute(f"UPDATE {table} SET {assignments} WHERE id = ?", (row_id,))
        _after_write(conn, table, row_id)


def get(conn: sqlite3.Connection, table: str, row_id: int) -> dict[str, Any] | None:
    _check_table(table)
    row = conn.execute(f"SELECT * FROM {table} WHERE id = ?", (row_id,)).fetchone()
    return dict(row) if row else None


def field_source(conn: sqlite3.Connection, table: str, row_id: int, name: str) -> dict[str, Any] | None:
    row = conn.execute(
        "SELECT * FROM field_sources WHERE table_name = ? AND row_id = ? AND field = ?",
        (table, row_id, name),
    ).fetchone()
    return dict(row) if row else None


def set_by_hand(
    conn: sqlite3.Connection,
    table: str,
    row_id: int,
    name: str,
    value: Any,
    *,
    source_id: int | None = None,
) -> None:
    """Save a value you typed. It is marked as edited by hand, so imports will not overwrite it."""
    _check_tracked(table)
    _check_field(conn, table, name)
    _refuse_decimal_money(table, {name: value})
    now = utc_now()
    with _tx(conn):
        if "updated_utc" in _columns(conn, table):
            cursor = conn.execute(f"UPDATE {table} SET {name} = ?, updated_utc = ? WHERE id = ?", (value, now, row_id))
        else:
            cursor = conn.execute(f"UPDATE {table} SET {name} = ? WHERE id = ?", (value, row_id))
        if cursor.rowcount != 1:
            raise ValueError(f"{table} row {row_id} does not exist")
        if table == "listings" and name == "listing_type":
            conn.execute("UPDATE listings SET type_guessed = 0 WHERE id = ?", (row_id,))
        if table == "listings" and name == "is_bookable":
            conn.execute("UPDATE listings SET is_bookable_guessed = 0 WHERE id = ?", (row_id,))
        _record_source(conn, table, row_id, name, "me", source_id, now, by_hand=True)
    _after_write(conn, table, row_id)


def set_many_by_hand(conn: sqlite3.Connection, table: str, row_id: int, values: dict[str, Any]) -> None:
    """Save several values you typed in one step (for example latitude and longitude, which must change together)."""
    _check_tracked(table)
    for name in values:
        _check_field(conn, table, name)
    _refuse_decimal_money(table, values)
    now = utc_now()
    assignments = ", ".join(f"{name} = ?" for name in values)
    with _tx(conn):
        cursor = conn.execute(f"UPDATE {table} SET {assignments} WHERE id = ?", (*values.values(), row_id))
        if cursor.rowcount != 1:
            raise ValueError(f"{table} row {row_id} does not exist")
        for name in values:
            _record_source(conn, table, row_id, name, "me", None, now, by_hand=True)
    _after_write(conn, table, row_id)


def approve(conn: sqlite3.Connection, table: str, row_id: int, name: str) -> None:
    """Mark a field as checked and approved by you. Imports will not overwrite it either."""
    _check_tracked(table)
    _check_field(conn, table, name)
    with _tx(conn):
        cursor = conn.execute(
            "UPDATE field_sources SET approved_by_hand = 1 WHERE table_name = ? AND row_id = ? AND field = ?",
            (table, row_id, name),
        )
        if cursor.rowcount != 1:
            raise ValueError(f"{table} row {row_id} field '{name}' has no source to approve")


def fill_from_import(
    conn: sqlite3.Connection,
    table: str,
    row_id: int,
    values: dict[str, Any],
    *,
    source_kind: str,
    source_id: int | None = None,
) -> FillResult:
    """Write imported values into a row, but only where the field is empty and not edited or approved by hand.

    All the values that are written go in one update, so related fields (such as a latitude and a longitude)
    are always saved together.
    """
    _check_tracked(table)
    if source_kind not in IMPORT_SOURCE_KINDS:
        raise ValueError(f"an import cannot use the source '{source_kind}'. Use one of: {', '.join(IMPORT_SOURCE_KINDS)}")
    _refuse_decimal_money(table, values)
    current_row = get(conn, table, row_id)
    if current_row is None:
        raise ValueError(f"{table} row {row_id} does not exist")

    result = FillResult()
    to_write: dict[str, Any] = {}
    for name, value in values.items():
        if value is None:
            continue
        _check_field(conn, table, name)
        existing = field_source(conn, table, row_id, name)
        if existing and (existing["edited_by_hand"] or existing["approved_by_hand"]):
            result.skipped.append((name, "edited or approved by hand"))
            continue
        if not _is_empty(current_row.get(name)):
            result.skipped.append((name, "already has a value"))
            continue
        to_write[name] = value
        result.written.append(name)

    if to_write:
        now = utc_now()
        assignments = ", ".join(f"{name} = ?" for name in to_write)
        with _tx(conn):
            conn.execute(f"UPDATE {table} SET {assignments} WHERE id = ?", [*to_write.values(), row_id])
            for name in to_write:
                _record_source(conn, table, row_id, name, source_kind, source_id, now, by_hand=False)
        _after_write(conn, table, row_id)
    return result


# ---------------------------------------------------------------- helpers

def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def local_now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _is_empty(value: Any) -> bool:
    return value is None or value == "" or (isinstance(value, str) and value.startswith(PENDING))


def _check_table(table: str) -> None:
    if table not in TABLES:
        raise ValueError(f"unknown table: {table}")


def _check_tracked(table: str) -> None:
    _check_table(table)
    if table not in TRACKED_TABLES:
        raise ValueError(f"{table} does not keep field sources")


def _check_source_kind(kind: str) -> None:
    if kind not in SOURCE_KINDS:
        raise ValueError(f"unknown source '{kind}'. Use one of: {', '.join(SOURCE_KINDS)}")


_COLUMNS: dict[str, frozenset[str]] = {}


def _columns(conn: sqlite3.Connection, table: str) -> frozenset[str]:
    """The real columns of a table. Cached, because they only change when a migration runs."""
    _check_table(table)
    if table not in _COLUMNS:
        _COLUMNS[table] = frozenset(row["name"] for row in conn.execute(f"PRAGMA table_info({table})").fetchall())
    return _COLUMNS[table]


def clear_schema_cache() -> None:
    """Forget cached column lists. Called after migrations change the schema."""
    _COLUMNS.clear()


def _check_field(conn: sqlite3.Connection, table: str, name: str) -> None:
    # Field names are checked against the real columns, so they are safe to place in SQL.
    if name == "id" or name not in _columns(conn, table):
        raise ValueError(f"{table} has no field '{name}'")


def _refuse_decimal_money(table: str, values: dict[str, Any]) -> None:
    for column in MONEY_COLUMNS & set(values):
        # Money is whole cents. Refuse floats (even 40000.0) before they reach the database.
        if isinstance(values[column], float):
            raise TypeError(f"{table}.{column} must be a whole number of cents, not a decimal: {values[column]!r}")


def _record_source(
    conn: sqlite3.Connection,
    table: str,
    row_id: int,
    name: str,
    source_kind: str | None,
    source_id: int | None,
    when: str,
    *,
    by_hand: bool,
) -> None:
    _check_source_kind(source_kind or "")
    conn.execute(
        """
        INSERT INTO field_sources (table_name, row_id, field, source_kind, source_id, recorded_utc, edited_by_hand)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT (table_name, row_id, field) DO UPDATE SET
            source_kind = excluded.source_kind,
            source_id = excluded.source_id,
            recorded_utc = excluded.recorded_utc,
            edited_by_hand = MAX(field_sources.edited_by_hand, excluded.edited_by_hand)
        """,
        (table, row_id, name, source_kind, source_id, when, 1 if by_hand else 0),
    )
