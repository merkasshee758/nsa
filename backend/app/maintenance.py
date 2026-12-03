"""Maintenance: removes internal bookkeeping left behind by deleted rows. It never removes data.

A deleted row can leave its field records (who filled each field) behind. Those records are not shown
anywhere and can be removed safely. Each run writes one activity log line.

    python -m app.maintenance clear-leftovers
"""

from __future__ import annotations

import sqlite3
import sys

from . import db, store


def clear_leftover_field_records(conn: sqlite3.Connection) -> int:
    """Remove field records whose row no longer exists. Returns how many were removed."""
    removed = 0
    with store._tx(conn):
        for table in sorted(store.TRACKED_TABLES):
            cursor = conn.execute(
                f"DELETE FROM field_sources WHERE table_name = ? AND row_id NOT IN (SELECT id FROM {table})",
                (table,))
            removed += cursor.rowcount
        store.insert(conn, "activity_log", {
            "created_local": store.local_now(), "created_utc": store.utc_now(), "action": "maintenance",
            "message": f"removed {removed} leftover field record(s) of deleted rows (internal bookkeeping; no data changed)",
        })
    return removed


def main(argv: list[str]) -> int:
    if argv[1:] != ["clear-leftovers"]:
        print("usage: python -m app.maintenance clear-leftovers", file=sys.stderr)
        return 2
    conn = db.connect()
    try:
        removed = clear_leftover_field_records(conn)
    finally:
        conn.close()
    print(f"removed {removed} leftover field record(s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
