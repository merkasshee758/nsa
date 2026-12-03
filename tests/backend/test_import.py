import json
import sqlite3
import time
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import db, importer, store
from app.main import app

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
REFERENCE = Path(__file__).resolve().parents[2] / "reference"
SEED = REFERENCE / "seed-super.json"
GROK = FIXTURES / "sample-grok-enrichment.json"
RELATIONSHIPS = FIXTURES / "sample-relationships-seed.json"
BAD = FIXTURES / "import-bad-records.json"

# Columns that are links or system values, not data. Every other stored value must have a source.
SYSTEM_COLUMNS = {
    "id", "workspace_id", "resource_id", "listing_id", "owner_id", "owner_type", "import_id", "source_id",
    "created_utc", "updated_utc", "confidence", "status",
    # Worked out by the completeness score, not read from the file. type_guessed says when the type is a guess.
    "listing_type", "type_guessed", "is_bookable_guessed", "score", "missing_json", "scored_utc",
}
DATA_TABLES = ["workspaces", "identities", "resources", "amenities", "rules", "files", "listings", "relationships", "locations"]


@pytest.fixture
def conn(tmp_path: Path):
    connection = db.connect(tmp_path / "import.sqlite")
    yield connection
    connection.close()


def _import(conn, path: Path) -> importer.ImportJob:
    return importer.import_file(conn, path)


def _import_lines(conn, file_name: str, action: str | None = None):
    if action is None:
        return conn.execute("SELECT * FROM activity_log WHERE file_name = ?", (file_name,)).fetchall()
    return conn.execute("SELECT * FROM activity_log WHERE file_name = ? AND action = ?", (file_name, action)).fetchall()


# ---------------------------------------------------------------- 1. both file shapes

def test_seed_super_imports_every_record(conn) -> None:
    job = _import(conn, SEED)
    assert job.state == "done" and job.errors == 0
    assert job.counts == {
        "workspaces": 3, "identities": 3, "resources": 12, "amenities": 41, "rules": 25,
        "files": 19, "listings": 3, "relationships": 66,
    }


def test_grok_shape_imports_with_no_errors(conn) -> None:
    job = _import(conn, GROK)
    assert job.state == "done" and job.errors == 0
    assert job.counts["workspaces"] == 3
    assert job.counts["resources"] == 16
    assert job.counts["listings"] == 6
    assert job.counts["amenities"] == 50


def test_relationships_shape_imports_with_no_errors(conn) -> None:
    job = _import(conn, RELATIONSHIPS)
    assert job.state == "done" and job.errors == 0
    assert job.counts["workspaces"] == 3
    assert job.counts["relationships"] == 27
    assert job.counts["rules"] == 2


def test_older_country_names_become_codes(conn) -> None:
    _import(conn, RELATIONSHIPS)
    row = conn.execute("SELECT country_text, country_code FROM locations WHERE country_text = 'Anguilla' LIMIT 1").fetchone()
    assert row["country_code"] == "AI"
    assert row["country_text"] == "Anguilla"


# ---------------------------------------------------------------- 6. old-format rooms and amenities

def test_old_format_rooms_are_linked_to_their_building(conn) -> None:
    _import(conn, GROK)
    row = conn.execute(
        "SELECT p.name AS building_name FROM resources r JOIN resources p ON p.id = r.parent_id "
        "WHERE r.type = 'room' AND r.name = 'Kitchen' AND p.name LIKE 'Yaya%' LIMIT 1"
    ).fetchone()
    assert row is not None, "the Kitchen of Yaya's Perch should be linked to that building"
    assert row["building_name"] == "Yaya's Perch @ Bordeaux Botanica, VI National Park"
    unlinked = conn.execute(
        "SELECT COUNT(*) FROM resources WHERE type = 'room' AND parent_id IS NULL AND workspace_id IN "
        "(SELECT id FROM workspaces WHERE import_id = (SELECT MAX(id) FROM imports WHERE file_name = ?))",
        (GROK.name,)).fetchone()[0]
    noted = _import_lines(conn, GROK.name, "import note")
    assert unlinked == 0 or all("is not linked to a building" in n["message"] for n in noted if n["message"])


def test_old_format_amenities_keep_their_original_names(conn) -> None:
    _import(conn, GROK)
    names = {row["original_name"] for row in conn.execute("SELECT original_name FROM amenities WHERE original_name IS NOT NULL")}
    assert {"Kitchen", "Garden", "Pool", "Gym"} <= names
    listing_owned = conn.execute("SELECT COUNT(*) FROM amenities WHERE listing_id IS NOT NULL").fetchone()[0]
    resource_owned = conn.execute("SELECT COUNT(*) FROM amenities WHERE resource_id IS NOT NULL").fetchone()[0]
    assert listing_owned > 0 and resource_owned > 0


def test_room_with_no_building_is_noted_not_refused(conn) -> None:
    job = _import(conn, BAD)
    assert job.state == "done"
    notes = [row["message"] for row in _import_lines(conn, BAD.name, "import problem")]
    assert any("room 'Lonely room' is not linked to a building" in note for note in notes)


# ---------------------------------------------------------------- 3. every value saved through fill, with its source

def test_every_saved_value_has_a_source(conn) -> None:
    job = _import(conn, SEED)
    import_id = job.import_id
    for table in DATA_TABLES:
        if table == "locations":
            rows = conn.execute(
                "SELECT * FROM locations WHERE owner_type = 'workspace' "
                "AND owner_id IN (SELECT id FROM workspaces WHERE import_id = ?)", (import_id,)).fetchall()
        elif table == "workspaces":
            rows = conn.execute("SELECT * FROM workspaces WHERE import_id = ?", (import_id,)).fetchall()
        elif table == "amenities":
            rows = conn.execute(
                "SELECT * FROM amenities WHERE resource_id IN (SELECT r.id FROM resources r "
                "JOIN workspaces w ON w.id = r.workspace_id WHERE w.import_id = ?) "
                "OR listing_id IN (SELECT l.id FROM listings l JOIN workspaces w ON w.id = l.workspace_id "
                "WHERE w.import_id = ?)", (import_id, import_id)).fetchall()
        else:
            rows = conn.execute(
                f"SELECT * FROM {table} WHERE workspace_id IN (SELECT id FROM workspaces WHERE import_id = ?)",
                (import_id,)).fetchall()
        assert rows, f"no {table} rows were saved"
        for row in rows:
            for column, value in dict(row).items():
                if column in SYSTEM_COLUMNS or value is None:
                    continue
                if table == "listings" and column == "is_bookable" and row["is_bookable_guessed"]:
                    continue  # a guessed value, not read from the file
                if table == "locations" and column.startswith("imported_"):
                    continue  # the untouched copy of latitude or longitude, which has its own source
                source = store.field_source(conn, table, row["id"], column)
                assert source is not None, f"{table}.{column} = {value!r} has no source"
                assert source["source_kind"] == "scrape"


def test_import_logs_each_record_created_and_no_field_lines(conn) -> None:
    job = _import(conn, SEED)
    assert _import_lines(conn, SEED.name, "import value") == []
    assert _import_lines(conn, SEED.name, "import skipped") == []
    created = {}
    for row in _import_lines(conn, SEED.name, "record created"):
        created[row["record"]] = created.get(row["record"], 0) + 1
    assert created["workspace"] == 3
    assert created["resource"] == 12
    assert created["rule"] == 25
    assert created["listing"] == 3
    assert created["amenity"] == 41
    names = {row["message"] for row in _import_lines(conn, SEED.name, "record created") if row["record"] == "workspace"}
    assert names == {"Belle Vue Villa", "Rodney Bay Car Rentals", "Island Express Ferry"}
    assert job.errors == 0


def test_each_import_has_exactly_one_summary_line(conn) -> None:
    job = _import(conn, BAD)
    summaries = _import_lines(conn, BAD.name, "import summary")
    assert len(summaries) == 1
    summary = json.loads(summaries[0]["message"])
    assert summary["status"] == "done"
    assert summary["records_skipped"] == 6
    assert summary["counts"]["workspaces"] == 2


# ---------------------------------------------------------------- 4. the imports row, counts and bad records

def test_every_import_creates_an_imports_row_with_counts(conn) -> None:
    job = _import(conn, SEED)
    row = conn.execute("SELECT * FROM imports WHERE id = ?", (job.import_id,)).fetchone()
    assert row["file_name"] == SEED.name
    assert row["status"] == "done" and row["error_count"] == 0
    assert row["schema_version"] == "2.0"
    assert json.loads(row["counts_json"])["resources"] == 12
    summary_line = _import_lines(conn, SEED.name, "import summary")
    assert len(summary_line) == 1
    assert json.loads(summary_line[0]["message"])["counts"] == json.loads(row["counts_json"])


def test_bad_records_are_logged_with_reasons_and_skipped(conn) -> None:
    job = _import(conn, BAD)
    assert job.state == "done", "one bad record must not stop the import"
    assert job.errors == 6
    errors = [row["message"] for row in _import_lines(conn, BAD.name, "import problem") if row["is_error"] == 1]
    assert len(errors) == 6
    joined = "\n".join(errors)
    assert "it has no name" in joined
    assert "it has no key" in joined
    assert "is_bookable 'yes' is not true or false" in joined
    assert "amn_orphan" in joined and "not linked to any listing or resource" in joined
    assert all("could not be read" in e for e in errors)
    assert conn.execute("SELECT error_count FROM imports WHERE id = ?", (job.import_id,)).fetchone()[0] == 6


def test_good_records_around_bad_ones_are_still_saved(conn) -> None:
    job = _import(conn, BAD)
    assert job.counts["workspaces"] == 2
    assert conn.execute("SELECT COUNT(*) FROM workspaces WHERE name = 'Bad records villa'").fetchone()[0] == 1
    assert conn.execute("SELECT COUNT(*) FROM resources WHERE external_id = 'res_house'").fetchone()[0] >= 1
    # The bookable listing with the bad flag was skipped; the others in that workspace were kept.
    bad_listings = conn.execute(
        "SELECT COUNT(*) FROM listings l JOIN workspaces w ON w.id = l.workspace_id "
        "WHERE w.name = 'Bad records villa' AND l.name = 'Belle Vue Villa Stay'").fetchone()[0]
    assert bad_listings == 0


def test_unreadable_file_is_logged_and_marked_failed(conn, tmp_path: Path) -> None:
    broken = tmp_path / "broken.json"
    broken.write_text("{ this is not json", encoding="utf-8")
    job = _import(conn, broken)
    assert job.state == "failed"
    row = conn.execute("SELECT status, message FROM imports WHERE id = ?", (job.import_id,)).fetchone()
    assert row["status"] == "failed" and "could not be read" in row["message"]
    summary = _import_lines(conn, broken.name, "import summary")
    assert len(summary) == 1 and json.loads(summary[0]["message"])["status"] == "failed"


def test_file_without_workspaces_is_refused_cleanly(conn, tmp_path: Path) -> None:
    wrong = tmp_path / "wrong.json"
    wrong.write_text(json.dumps({"schema_version": "2.0"}), encoding="utf-8")
    job = _import(conn, wrong)
    assert job.state == "failed" and "no list of workspaces" in job.message


# ---------------------------------------------------------------- 5. large files, progress, the API

def _write_large_file(path: Path, count: int) -> None:
    seed = json.loads(SEED.read_text(encoding="utf-8"))
    template = seed["workspaces"][0]
    workspaces = []
    for index in range(count):
        workspace = json.loads(json.dumps(template))
        workspace["name"] = f"Generated villa {index + 1}"
        workspaces.append(workspace)
    path.write_text(json.dumps({"schema_version": seed["schema_version"], "workspaces": workspaces}), encoding="utf-8")


@pytest.mark.slow
def test_large_file_imports_in_the_background_with_progress(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("NSA_DB_PATH", str(tmp_path / "large.sqlite"))
    big = tmp_path / "large-file.json"
    count = 3000
    _write_large_file(big, count)

    job = importer.start_import(big)
    seen_partial = False
    deadline = time.time() + 240
    while job.state in ("queued", "running") and time.time() < deadline:
        if 0 < job.processed < count:
            seen_partial = True
        time.sleep(0.02)

    assert job.state == "done", job.message
    assert job.total == count and job.processed == count
    assert seen_partial, "progress should be visible while the file is still importing"
    assert job.counts["workspaces"] == count
    assert job.errors == 0


def test_api_starts_an_import_and_reports_its_progress(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("NSA_DB_PATH", str(tmp_path / "api.sqlite"))
    client = TestClient(app)
    response = client.post("/api/imports", json={"path": str(SEED)})
    assert response.status_code == 202
    import_id = response.json()["import_id"]

    deadline = time.time() + 60
    body = {}
    while time.time() < deadline:
        body = client.get(f"/api/imports/{import_id}").json()
        if body["state"] in ("done", "failed"):
            break
        time.sleep(0.05)
    assert body["state"] == "done"
    assert body["counts"]["workspaces"] == 3


def test_upload_accepts_a_json_file_and_removes_it_afterwards(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("NSA_DB_PATH", str(tmp_path / "upload.sqlite"))
    monkeypatch.setattr("app.main.UPLOAD_DIR", tmp_path / "uploads")
    monkeypatch.setattr("app.importer.IMPORTS_DIR", tmp_path / "imports")
    client = TestClient(app)
    with SEED.open("rb") as handle:
        response = client.post("/api/imports/upload", files={"file": ("my-villas.json", handle, "application/json")})
    assert response.status_code == 202
    body = response.json()
    assert body["file_name"] == "my-villas.json"
    deadline = time.time() + 60
    status = {}
    while time.time() < deadline:
        status = client.get(f"/api/imports/{body['import_id']}").json()
        if status["state"] in ("done", "failed"):
            break
        time.sleep(0.05)
    assert status["state"] == "done", status
    assert status["counts"]["workspaces"] == 3
    assert list((tmp_path / "uploads").glob("*.json")) == []
    kept = tmp_path / "imports" / f"import-{body['import_id']}-{date.today().isoformat()}.json"
    assert kept.read_bytes() == SEED.read_bytes()


def test_upload_refuses_a_file_that_is_not_json(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("NSA_DB_PATH", str(tmp_path / "upload2.sqlite"))
    response = TestClient(app).post("/api/imports/upload", files={"file": ("notes.txt", b"hello", "text/plain")})
    assert response.status_code == 400


def test_api_refuses_a_missing_file(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("NSA_DB_PATH", str(tmp_path / "api2.sqlite"))
    response = TestClient(app).post("/api/imports", json={"path": str(tmp_path / "nope.json")})
    assert response.status_code == 400


def test_reference_files_are_not_changed_by_an_import(conn) -> None:
    before = SEED.read_bytes()
    _import(conn, SEED)
    assert SEED.read_bytes() == before
