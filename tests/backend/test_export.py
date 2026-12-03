import json
from pathlib import Path

import pytest

from app import editor, contract, db, exporter, importer, store

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
USVI_SHAPE = FIXTURES / "usvi-shape-sample.json"
SCORING = FIXTURES / "scoring-cases.json"


# The sample files' photos come from these websites. A team approves a website before its photos are allowed,
# so the tests approve them first (the list is empty by default).
SAMPLE_PHOTO_SOURCES = ("example.com", "thevillacollection.com", "philovillas.com", "i0.wp.com",
                        "www.antiguayachtshow.com", "www.stjohnsignature.com", "caribbean-getaway.com")


def approve_sample_sources(conn) -> None:
    for domain in SAMPLE_PHOTO_SOURCES:
        editor.add_approved_source(conn, domain)


@pytest.fixture
def conn(tmp_path: Path):
    connection = db.connect(tmp_path / "export.sqlite")
    approve_sample_sources(connection)
    yield connection
    connection.close()


def _listing_id(conn, name: str) -> int:
    return conn.execute("SELECT id FROM listings WHERE name = ?", (name,)).fetchone()[0]


def test_usvi_shape_export_writes_country_code_only(conn) -> None:
    importer.import_file(conn, USVI_SHAPE)
    villa = conn.execute("SELECT id FROM workspaces WHERE name = 'Shape sample villa'").fetchone()[0]
    data, _report, _ids = exporter.build_export(conn, "workspaces", [villa])
    for ws in data["workspaces"]:
        for location in [ws.get("location")] + [loc for l in ws["listings"] for loc in l.get("locations", [])]:
            assert location is None or "country" not in location


def test_usvi_shape_export_passes_the_checker(conn) -> None:
    job = importer.import_file(conn, USVI_SHAPE)
    assert job.errors == 0
    villa = conn.execute("SELECT id FROM workspaces WHERE name = 'Shape sample villa'").fetchone()[0]
    data, report, _ids = exporter.build_export(conn, "workspaces", [villa])
    problems = exporter.check(data)
    refused = [p for p in problems if p.severity == contract.IMPORTER_REFUSES]
    assert refused == []
    assert report["counts"]["listings"] > 0
    assert len(data["workspaces"][0]["relationships"]) > 0  # links were written as rows


def test_ready_export_writes_file_report_marks_and_logs_once(conn, tmp_path: Path) -> None:
    importer.import_file(conn, SCORING)
    ready = conn.execute("SELECT COUNT(*) FROM listings WHERE status = 'ready'").fetchone()[0]
    assert ready >= 1
    result = exporter.save_export(conn, "ready", [], directory=tmp_path)

    saved = Path(result["file"])
    assert saved.exists() and saved.name.startswith("export-") and saved.suffix == ".json"
    assert Path(result["report_file"]).exists()
    text = Path(result["report_file"]).read_text(encoding="utf-8")
    assert "Left out, and why:" in text and "Listings:" in text
    assert json.loads(saved.read_text(encoding="utf-8"))["schema_version"] == "2.0"

    assert conn.execute("SELECT COUNT(*) FROM listings WHERE status = 'exported'").fetchone()[0] == ready
    lines = conn.execute("SELECT message FROM activity_log WHERE action = 'export'").fetchall()
    assert len(lines) == 1 and saved.name in lines[0]["message"]

    with pytest.raises(ValueError, match="nothing to export"):
        exporter.save_export(conn, "ready", [], directory=tmp_path)


def test_a_listing_with_an_importer_problem_is_refused(conn, tmp_path: Path) -> None:
    importer.import_file(conn, SCORING)
    listing_id = _listing_id(conn, "Stay")
    rule = conn.execute(
        "SELECT ru.id FROM rules ru JOIN relationships r ON r.target_external_id = ru.external_id "
        "AND r.workspace_id = ru.workspace_id WHERE r.source_external_id = "
        "(SELECT external_id FROM listings WHERE id = ?) AND ru.type = 'pricing' LIMIT 1", (listing_id,)).fetchone()
    assert rule is not None
    store.set_by_hand(conn, "rules", rule["id"], "value_text", "12.50")  # not whole cents: the importer refuses it

    out_folder = tmp_path / "exports"
    with pytest.raises(exporter.ExportRefused) as refused:
        exporter.save_export(conn, "listings", [listing_id], directory=out_folder)
    assert any("not a whole number of cents" in p.reason for p in refused.value.problems)
    assert not out_folder.exists() or list(out_folder.iterdir()) == []  # nothing saved
    assert conn.execute("SELECT status FROM listings WHERE id = ?", (listing_id,)).fetchone()[0] != "exported"
    logged = conn.execute("SELECT message, is_error FROM activity_log WHERE action = 'export'").fetchall()
    assert len(logged) == 1 and logged[0]["is_error"] == 1 and "nothing saved" in logged[0]["message"]


def test_unknown_mode_is_refused(conn) -> None:
    with pytest.raises(ValueError, match="unknown mode"):
        exporter.build_export(conn, "everything", [])


def test_amenity_details_and_attributes_the_team_list_does_not_allow_are_left_out(conn, tmp_path: Path) -> None:
    importer.import_file(conn, FIXTURES / "export-cleanup.json")
    ws = conn.execute("SELECT id FROM workspaces WHERE name = 'Cleanup'").fetchone()[0]
    data, report_, _ids = exporter.build_export(conn, "workspaces", [ws])
    house = data["workspaces"][0]["resources"][0]
    assert "attributes" not in house
    assert "details" not in house["amenities"][0]
    left = {item["what"]: item["count"] for item in report_["left_out"]}
    assert left["amenity details named 'from_description'"] == 1
    assert left["attribute 'bedroom_records'"] == 1
    # The source copy is still in the database.
    kept = conn.execute("SELECT details_json FROM amenities WHERE details_json LIKE '%from_description%'").fetchone()
    assert kept is not None
