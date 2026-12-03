"""SQLite storage for NSA Task Force (one file in the project folder).

The schema changes only through numbered migrations. Each migration runs in its
own transaction, and the database version is stored in PRAGMA user_version, so an
old database is upgraded step by step without losing data.

The database runs in WAL mode, so a crash in the middle of a save leaves the last
complete state intact.

Prices are whole numbers of cents (INTEGER). The database refuses decimals.
The activity log is append-only: the database itself refuses edits and deletes.
"""

from __future__ import annotations

import os
import sqlite3
from pathlib import Path

from . import store

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DB_PATH = Path.home() / "Library" / "Application Support" / "NSA Task Force" / "nsa.sqlite"  # your real data, outside the project and outside Documents

# ---------------------------------------------------------------- migration 1: first schema (frozen)

SCHEMA_V1 = """
CREATE TABLE sources (
    id INTEGER PRIMARY KEY,
    kind TEXT NOT NULL CHECK (kind IN ('scrape', 'pdf', 'screenshot', 'pasted_text', 'ai', 'me')),
    label TEXT NOT NULL,
    created_utc TEXT NOT NULL
);

CREATE TABLE imports (
    id INTEGER PRIMARY KEY,
    file_name TEXT NOT NULL,
    imported_utc TEXT NOT NULL,
    workspace_count INTEGER NOT NULL DEFAULT 0,
    listing_count INTEGER NOT NULL DEFAULT 0,
    source_id INTEGER REFERENCES sources(id)
);

CREATE TABLE workspaces (
    id INTEGER PRIMARY KEY,
    external_id TEXT,
    name TEXT NOT NULL,
    import_id INTEGER REFERENCES imports(id),
    source_id INTEGER REFERENCES sources(id),
    created_utc TEXT NOT NULL,
    updated_utc TEXT NOT NULL
);

-- Addresses and coordinates for workspaces, resources, listings and rules.
-- owner_type says which table owner_id points at. role is set for listing and rule places.
CREATE TABLE locations (
    id INTEGER PRIMARY KEY,
    owner_type TEXT NOT NULL CHECK (owner_type IN ('workspace', 'resource', 'listing', 'rule')),
    owner_id INTEGER NOT NULL,
    role TEXT,
    address TEXT,
    city TEXT,
    country_code TEXT CHECK (country_code IS NULL OR length(country_code) = 2),
    latitude REAL,
    longitude REAL,
    source_id INTEGER REFERENCES sources(id),
    CHECK ((latitude IS NULL) = (longitude IS NULL))
);
CREATE INDEX locations_owner ON locations(owner_type, owner_id);

CREATE TABLE identities (
    id INTEGER PRIMARY KEY,
    workspace_id INTEGER NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    email TEXT,
    phone TEXT,
    display_name TEXT,
    relation TEXT,
    source_id INTEGER REFERENCES sources(id)
);
CREATE INDEX identities_workspace ON identities(workspace_id);

-- Buildings, rooms and other spaces, vehicles, vessels and staff.
-- A room is a resource with parent_id pointing at its building (or at another room).
CREATE TABLE resources (
    id INTEGER PRIMARY KEY,
    workspace_id INTEGER NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    external_id TEXT NOT NULL,
    parent_id INTEGER REFERENCES resources(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    type TEXT,
    kind TEXT,
    subkind TEXT,
    capacity INTEGER,
    description TEXT,
    attributes_json TEXT,
    source_id INTEGER REFERENCES sources(id),
    created_utc TEXT NOT NULL,
    updated_utc TEXT NOT NULL,
    UNIQUE (workspace_id, external_id)
);
CREATE INDEX resources_workspace ON resources(workspace_id);

-- Amenities on a resource or on a room inside it.
CREATE TABLE amenities (
    id INTEGER PRIMARY KEY,
    resource_id INTEGER NOT NULL REFERENCES resources(id) ON DELETE CASCADE,
    key TEXT NOT NULL,
    quantity INTEGER,
    details_json TEXT,
    confidence TEXT NOT NULL DEFAULT 'claimed' CHECK (confidence IN ('verified', 'claimed')),
    source_id INTEGER REFERENCES sources(id)
);
CREATE INDEX amenities_resource ON amenities(resource_id);

CREATE TABLE rules (
    id INTEGER PRIMARY KEY,
    workspace_id INTEGER NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    external_id TEXT NOT NULL,
    name TEXT NOT NULL,
    type TEXT,
    subtype TEXT,
    description TEXT,
    value_cents INTEGER CHECK (value_cents IS NULL OR (typeof(value_cents) = 'integer' AND value_cents >= 0)),
    currency TEXT CHECK (currency IS NULL OR length(currency) = 3),
    frequency TEXT,
    season TEXT,
    season_start TEXT,
    season_end TEXT,
    min_days INTEGER,
    max_days INTEGER,
    applicable_week_days TEXT,
    check_in_time TEXT,
    check_out_time TEXT,
    departure_times_json TEXT,
    blocked_start TEXT,
    blocked_end TEXT,
    source_id INTEGER REFERENCES sources(id),
    created_utc TEXT NOT NULL,
    updated_utc TEXT NOT NULL,
    UNIQUE (workspace_id, external_id)
);
CREATE INDEX rules_workspace ON rules(workspace_id);

CREATE TABLE files (
    id INTEGER PRIMARY KEY,
    workspace_id INTEGER NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    external_id TEXT NOT NULL,
    name TEXT,
    url TEXT,
    photo_type TEXT,
    permission TEXT CHECK (permission IS NULL OR permission IN ('allowed', 'not_allowed')),
    source_id INTEGER REFERENCES sources(id),
    UNIQUE (workspace_id, external_id)
);
CREATE INDEX files_workspace ON files(workspace_id);

CREATE TABLE listings (
    id INTEGER PRIMARY KEY,
    workspace_id INTEGER NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    external_id TEXT NOT NULL,
    name TEXT NOT NULL,
    category TEXT,
    primary_category TEXT,
    description TEXT,
    booking_mode TEXT,
    is_bookable INTEGER CHECK (is_bookable IS NULL OR is_bookable IN (0, 1)),
    lifecycle_state TEXT,
    rule_ids_json TEXT,
    composition_json TEXT,
    status TEXT NOT NULL DEFAULT 'not_started'
        CHECK (status IN ('not_started', 'in_progress', 'ready', 'exported')),
    source_id INTEGER REFERENCES sources(id),
    created_utc TEXT NOT NULL,
    updated_utc TEXT NOT NULL,
    UNIQUE (workspace_id, external_id)
);
CREATE INDEX listings_workspace ON listings(workspace_id);

-- Links between records. Ids are the external ids used in the export file, inside one workspace.
CREATE TABLE relationships (
    id INTEGER PRIMARY KEY,
    workspace_id INTEGER NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    source_type TEXT NOT NULL,
    source_external_id TEXT NOT NULL,
    target_type TEXT NOT NULL,
    target_external_id TEXT NOT NULL,
    role TEXT
);
CREATE INDEX relationships_workspace ON relationships(workspace_id);

-- Every save of a listing, so changes can be seen and undone.
CREATE TABLE history (
    id INTEGER PRIMARY KEY,
    listing_id INTEGER NOT NULL REFERENCES listings(id) ON DELETE CASCADE,
    changed_utc TEXT NOT NULL,
    snapshot_json TEXT NOT NULL,
    note TEXT
);
CREATE INDEX history_listing ON history(listing_id);

-- One line per action. Never edited or deleted: the triggers below refuse both.
CREATE TABLE activity_log (
    id INTEGER PRIMARY KEY,
    created_local TEXT NOT NULL,
    created_utc TEXT NOT NULL,
    action TEXT NOT NULL,
    workspace_id INTEGER,
    listing_id INTEGER,
    field TEXT,
    old_value TEXT,
    new_value TEXT,
    value_source TEXT,
    file_name TEXT,
    record TEXT,
    message TEXT,
    is_error INTEGER NOT NULL DEFAULT 0 CHECK (is_error IN (0, 1))
);

CREATE TRIGGER activity_log_no_update BEFORE UPDATE ON activity_log
BEGIN
    SELECT RAISE(ABORT, 'the activity log is append-only and cannot be edited');
END;

CREATE TRIGGER activity_log_no_delete BEFORE DELETE ON activity_log
BEGIN
    SELECT RAISE(ABORT, 'the activity log is append-only and cannot be deleted');
END;
"""

# ---------------------------------------------------------------- migration 2

MIGRATION_2 = """
-- Every rule keeps its value exactly as given (text). value_cents is the same number for prices.
ALTER TABLE rules ADD COLUMN value_text TEXT;
UPDATE rules SET value_text = CAST(value_cents AS TEXT) WHERE value_cents IS NOT NULL;

-- Amenities can belong to a resource or to a listing, and keep the old-format fields.
CREATE TABLE amenities_new (
    id INTEGER PRIMARY KEY,
    resource_id INTEGER REFERENCES resources(id) ON DELETE CASCADE,
    listing_id INTEGER REFERENCES listings(id) ON DELETE CASCADE,
    external_id TEXT,
    key TEXT,
    original_name TEXT,
    category TEXT,
    description TEXT,
    quantity INTEGER,
    details_json TEXT,
    confidence TEXT NOT NULL DEFAULT 'claimed' CHECK (confidence IN ('verified', 'claimed')),
    source_id INTEGER REFERENCES sources(id),
    CHECK ((resource_id IS NULL) <> (listing_id IS NULL)),
    CHECK (key IS NOT NULL OR original_name IS NOT NULL)
);
INSERT INTO amenities_new (id, resource_id, key, quantity, details_json, confidence, source_id)
    SELECT id, resource_id, key, quantity, details_json, confidence, source_id FROM amenities;
DROP TABLE amenities;
ALTER TABLE amenities_new RENAME TO amenities;
CREATE INDEX amenities_resource ON amenities(resource_id);
CREATE INDEX amenities_listing ON amenities(listing_id);

-- Where every stored field came from, and whether it was typed or approved by hand.
CREATE TABLE field_sources (
    id INTEGER PRIMARY KEY,
    table_name TEXT NOT NULL,
    row_id INTEGER NOT NULL,
    field TEXT NOT NULL,
    source_kind TEXT NOT NULL CHECK (source_kind IN ('scrape', 'pdf', 'screenshot', 'pasted_text', 'ai', 'me')),
    source_id INTEGER REFERENCES sources(id),
    recorded_utc TEXT NOT NULL,
    edited_by_hand INTEGER NOT NULL DEFAULT 0 CHECK (edited_by_hand IN (0, 1)),
    approved_by_hand INTEGER NOT NULL DEFAULT 0 CHECK (approved_by_hand IN (0, 1)),
    UNIQUE (table_name, row_id, field)
);
"""

# ---------------------------------------------------------------- migration 3

MIGRATION_3 = """
-- Import runs: status, counts per record type, error count, and the schema version the file declared.
ALTER TABLE imports ADD COLUMN schema_version TEXT;
ALTER TABLE imports ADD COLUMN status TEXT NOT NULL DEFAULT 'done' CHECK (status IN ('running', 'done', 'failed'));
ALTER TABLE imports ADD COLUMN counts_json TEXT;
ALTER TABLE imports ADD COLUMN error_count INTEGER NOT NULL DEFAULT 0;
ALTER TABLE imports ADD COLUMN finished_utc TEXT;
ALTER TABLE imports ADD COLUMN message TEXT;

-- Older files give the country as a name. Keep the name as given; the 2-letter code is separate.
ALTER TABLE locations ADD COLUMN country_text TEXT;

-- Keep every grant an identity has, in the order the file gives them.
ALTER TABLE identities ADD COLUMN grants_json TEXT;
"""

MIGRATION_4 = """
-- Completeness score (SPEC section 6). The type is not in the file format, so it is stored here.
-- type_guessed is 1 when the type was worked out from the category and can be changed later.
ALTER TABLE listings ADD COLUMN listing_type TEXT;
ALTER TABLE listings ADD COLUMN type_guessed INTEGER NOT NULL DEFAULT 0 CHECK (type_guessed IN (0, 1));
ALTER TABLE listings ADD COLUMN score INTEGER CHECK (score IS NULL OR score BETWEEN 0 AND 100);
ALTER TABLE listings ADD COLUMN missing_json TEXT;
ALTER TABLE listings ADD COLUMN scored_utc TEXT;
"""

MIGRATION_5 = """
-- Bulk actions may record their own source, "bulk". SQLite cannot change a CHECK in place,
-- so the two tables that hold sources are rebuilt with the same columns and ids.
CREATE TABLE sources_new (
    id INTEGER PRIMARY KEY,
    kind TEXT NOT NULL CHECK (kind IN ('scrape', 'pdf', 'screenshot', 'pasted_text', 'ai', 'me', 'bulk')),
    label TEXT NOT NULL,
    created_utc TEXT NOT NULL
);
INSERT INTO sources_new (id, kind, label, created_utc) SELECT id, kind, label, created_utc FROM sources;
DROP TABLE sources;
ALTER TABLE sources_new RENAME TO sources;

CREATE TABLE field_sources_new (
    id INTEGER PRIMARY KEY,
    table_name TEXT NOT NULL,
    row_id INTEGER NOT NULL,
    field TEXT NOT NULL,
    source_kind TEXT NOT NULL CHECK (source_kind IN ('scrape', 'pdf', 'screenshot', 'pasted_text', 'ai', 'me', 'bulk')),
    source_id INTEGER REFERENCES sources(id),
    recorded_utc TEXT NOT NULL,
    edited_by_hand INTEGER NOT NULL DEFAULT 0 CHECK (edited_by_hand IN (0, 1)),
    approved_by_hand INTEGER NOT NULL DEFAULT 0 CHECK (approved_by_hand IN (0, 1)),
    UNIQUE (table_name, row_id, field)
);
INSERT INTO field_sources_new (id, table_name, row_id, field, source_kind, source_id, recorded_utc,
                               edited_by_hand, approved_by_hand)
    SELECT id, table_name, row_id, field, source_kind, source_id, recorded_utc,
           edited_by_hand, approved_by_hand FROM field_sources;
DROP TABLE field_sources;
ALTER TABLE field_sources_new RENAME TO field_sources;

-- Whether a listing is bookable is guessed from its type when the file does not say.
ALTER TABLE listings ADD COLUMN is_bookable_guessed INTEGER NOT NULL DEFAULT 0 CHECK (is_bookable_guessed IN (0, 1));

-- One row per bulk action, so it can be listed and undone as a single step.
CREATE TABLE bulk_actions (
    id INTEGER PRIMARY KEY,
    kind TEXT NOT NULL CHECK (kind IN ('standard_access_policy')),
    import_id INTEGER REFERENCES imports(id),
    source_id INTEGER REFERENCES sources(id),
    created_utc TEXT NOT NULL,
    listing_count INTEGER NOT NULL,
    workspace_count INTEGER NOT NULL,
    made_json TEXT NOT NULL,
    undone_utc TEXT
);
"""

# Numbered migrations. Never edit an applied migration: add a new number instead.
# The file's own is_bookable, kept as imported. Scoring may set is_bookable to a guess, so the export
# sends this value instead. Existing rows that were not guessed get their current value.
MIGRATION_6 = """
ALTER TABLE listings ADD COLUMN file_is_bookable INTEGER
    CHECK (file_is_bookable IS NULL OR file_is_bookable IN (0, 1));
UPDATE listings SET file_is_bookable = is_bookable WHERE is_bookable_guessed = 0;
"""

MIGRATION_7 = """
CREATE TABLE price_checks (
    id INTEGER PRIMARY KEY,
    listing_id INTEGER NOT NULL REFERENCES listings(id) ON DELETE CASCADE,
    rule_id INTEGER NOT NULL REFERENCES rules(id) ON DELETE CASCADE,
    flag TEXT NOT NULL CHECK (flag IN ('weekly_per_unit', 'possible_duplicate', 'may_belong_elsewhere')),
    checked_utc TEXT NOT NULL,
    UNIQUE (listing_id, rule_id, flag)
);
"""

# Version 8: approved photo sources (website domains whose photos default to allowed), and the bulk
# action for "mark all photos in this workspace as allowed". SQLite cannot change a CHECK, so bulk_actions is rebuilt.
MIGRATION_8 = """
CREATE TABLE approved_photo_sources (
    id INTEGER PRIMARY KEY,
    domain TEXT NOT NULL UNIQUE CHECK (domain = lower(domain)),
    created_utc TEXT NOT NULL
);
ALTER TABLE bulk_actions RENAME TO bulk_actions_old;
CREATE TABLE bulk_actions (
    id INTEGER PRIMARY KEY,
    kind TEXT NOT NULL CHECK (kind IN ('standard_access_policy', 'photos_allowed')),
    import_id INTEGER REFERENCES imports(id),
    source_id INTEGER REFERENCES sources(id),
    created_utc TEXT NOT NULL,
    listing_count INTEGER NOT NULL,
    workspace_count INTEGER NOT NULL,
    made_json TEXT NOT NULL,
    undone_utc TEXT
);
INSERT INTO bulk_actions SELECT * FROM bulk_actions_old;
DROP TABLE bulk_actions_old;
"""

# Version 9: history for changes that belong to a whole workspace (people), so they can be undone.
MIGRATION_9 = """
CREATE TABLE workspace_history (
    id INTEGER PRIMARY KEY,
    workspace_id INTEGER NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    changed_utc TEXT NOT NULL,
    snapshot_json TEXT NOT NULL,
    note TEXT
);
CREATE INDEX workspace_history_workspace ON workspace_history(workspace_id);
"""

# Whether a price is a normal rate or an extra fee (for example a late arrival charge). Our own column:
# the exporter builds each rule from explicit fields, so this is never sent.
MIGRATION_10 = """
ALTER TABLE rules ADD COLUMN price_kind TEXT CHECK (price_kind IS NULL OR price_kind IN ('rate', 'fee'));
"""

# The dwelling (for example villa) is our own column: it shows on screen and is not exported.
# Bulk actions also learn the "mark as villa" kind, which needs the table rebuilt (SQLite cannot change a CHECK).
MIGRATION_11 = """
ALTER TABLE listings ADD COLUMN dwelling TEXT;
ALTER TABLE bulk_actions RENAME TO bulk_actions_old;
CREATE TABLE bulk_actions (
    id INTEGER PRIMARY KEY,
    kind TEXT NOT NULL CHECK (kind IN ('standard_access_policy', 'photos_allowed', 'mark_villa')),
    import_id INTEGER REFERENCES imports(id),
    source_id INTEGER REFERENCES sources(id),
    created_utc TEXT NOT NULL,
    listing_count INTEGER NOT NULL,
    workspace_count INTEGER NOT NULL,
    made_json TEXT NOT NULL,
    undone_utc TEXT
);
INSERT INTO bulk_actions SELECT * FROM bulk_actions_old;
DROP TABLE bulk_actions_old;
"""

# The role of a price on the calendar: default, weekend, season or dates. Our own column, not exported.
MIGRATION_12 = """
ALTER TABLE rules ADD COLUMN price_scope TEXT;
"""

# Season dates read from rate names and accepted by a person. One bulk action per accept, so it can be undone.
MIGRATION_13 = """
ALTER TABLE bulk_actions RENAME TO bulk_actions_old;
CREATE TABLE bulk_actions (
    id INTEGER PRIMARY KEY,
    kind TEXT NOT NULL CHECK (kind IN ('standard_access_policy', 'photos_allowed', 'mark_villa', 'season_dates')),
    import_id INTEGER REFERENCES imports(id),
    source_id INTEGER REFERENCES sources(id),
    created_utc TEXT NOT NULL,
    listing_count INTEGER NOT NULL,
    workspace_count INTEGER NOT NULL,
    made_json TEXT NOT NULL,
    undone_utc TEXT
);
INSERT INTO bulk_actions SELECT * FROM bulk_actions_old;
DROP TABLE bulk_actions_old;
"""

# Address lookup results (OpenStreetMap Nominatim), kept so the same address is never looked up twice.
MIGRATION_14 = """
CREATE TABLE geocode_cache (
    query_key TEXT PRIMARY KEY,
    query TEXT NOT NULL,
    results_json TEXT NOT NULL,
    fetched_utc TEXT NOT NULL
);
"""

# Where the imported file first placed a location, so "Reset" can put the pin back. Only the importer sets these.
MIGRATION_15 = """
ALTER TABLE locations ADD COLUMN imported_latitude REAL;
ALTER TABLE locations ADD COLUMN imported_longitude REAL;
"""

# Files dropped onto a listing (PDFs, screenshots, pasted text). They are kept as sources, not as export photos.
MIGRATION_16 = """
ALTER TABLE files ADD COLUMN listing_id INTEGER REFERENCES listings(id) ON DELETE CASCADE;
ALTER TABLE files ADD COLUMN stored_path TEXT;
ALTER TABLE files ADD COLUMN extracted_text TEXT;
ALTER TABLE files ADD COLUMN mime_type TEXT;
ALTER TABLE files ADD COLUMN size_bytes INTEGER;
ALTER TABLE files ADD COLUMN drop_kind TEXT CHECK (drop_kind IS NULL OR drop_kind IN ('pdf', 'screenshot', 'pasted_text'));
CREATE INDEX files_listing ON files(listing_id);

CREATE TABLE drops (
    id INTEGER PRIMARY KEY,
    listing_id INTEGER NOT NULL REFERENCES listings(id) ON DELETE CASCADE,
    created_utc TEXT NOT NULL,
    source_id INTEGER REFERENCES sources(id),
    summary_json TEXT NOT NULL,
    undone_utc TEXT
);
CREATE INDEX drops_listing ON drops(listing_id);
"""

MIGRATIONS: list[tuple[int, str]] = [
    (1, SCHEMA_V1),
    (2, MIGRATION_2),
    (3, MIGRATION_3),
    (4, MIGRATION_4),
    (5, MIGRATION_5),
    (6, MIGRATION_6),
    (7, MIGRATION_7),
    (8, MIGRATION_8),
    (9, MIGRATION_9),
    (10, MIGRATION_10),
    (11, MIGRATION_11),
    (12, MIGRATION_12),
    (13, MIGRATION_13),
    (14, MIGRATION_14),
    (15, MIGRATION_15),
    (16, MIGRATION_16),
]
SCHEMA_VERSION = max(version for version, _ in MIGRATIONS)


def database_path() -> Path:
    """The database file. Set NSA_DB_PATH to use another file (tests do this)."""
    configured = os.environ.get("NSA_DB_PATH")
    return Path(configured) if configured else DEFAULT_DB_PATH


def connect(path: Path | None = None) -> sqlite3.Connection:
    conn = sqlite3.connect(str(path or database_path()))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode = WAL")
    apply_migrations(conn)
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def apply_migrations(conn: sqlite3.Connection, migrations: list[tuple[int, str]] | None = None) -> None:
    """Run every migration newer than the database's version, one transaction each.

    If a step fails, its changes are rolled back and the database stays at the last good version.
    """
    steps = MIGRATIONS if migrations is None else migrations
    current = conn.execute("PRAGMA user_version").fetchone()[0]
    pending = sorted((v, sql) for v, sql in steps if v > current)
    if not pending:
        return
    # Table rebuilds need foreign keys off. Each migration checks its own links before it commits.
    conn.execute("PRAGMA foreign_keys = OFF")
    try:
        for version, sql in pending:
            try:
                conn.executescript("BEGIN;\n" + sql)
                broken = conn.execute("PRAGMA foreign_key_check").fetchall()
                if broken:
                    raise RuntimeError(f"migration {version} would leave {len(broken)} broken link(s)")
                conn.execute(f"PRAGMA user_version = {version}")
                conn.execute("COMMIT")
            except Exception:
                if conn.in_transaction:
                    conn.execute("ROLLBACK")
                raise
    finally:
        conn.execute("PRAGMA foreign_keys = ON")
        store.clear_schema_cache()
