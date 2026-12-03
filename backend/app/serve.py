"""Starts the app for the Mac app and for everyday use: back up the database first, then serve the site and API.

Run from the backend folder with the project's .venv:  python -m app.serve
"""

import sqlite3
import sys

import uvicorn

from . import backup, db
from .main import app

HOST = "127.0.0.1"
PORT = 8000


def main() -> int:
    db_path = db.database_path()
    try:
        made = backup.make_backup(db_path, db_path.parent / "backups")
    except (OSError, sqlite3.Error) as problem:
        # Without a backup the app does not start: losing data is worse than not opening.
        print(f"Backup failed, so the app did not start: {problem}", file=sys.stderr, flush=True)
        return 1
    print(f"Backup made: {made}" if made else "No database yet, so there was nothing to back up.", flush=True)
    uvicorn.run(app, host=HOST, port=PORT, log_level="info")
    return 0


if __name__ == "__main__":
    sys.exit(main())
