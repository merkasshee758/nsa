import json
from pathlib import Path

from app import editor, db, importer, rebuild

SEED = Path(__file__).resolve().parents[2] / "reference" / "seed-super.json"


# The sample files' photos come from these websites. A team approves a website before its photos are allowed,
# so the tests approve them first (the list is empty by default).
SAMPLE_PHOTO_SOURCES = ("example.com", "thevillacollection.com", "philovillas.com", "i0.wp.com",
                        "www.antiguayachtshow.com", "www.stjohnsignature.com", "caribbean-getaway.com")


def approve_sample_sources(conn) -> None:
    for domain in SAMPLE_PHOTO_SOURCES:
        editor.add_approved_source(conn, domain)



def test_round_trip_seed_super_gives_back_exactly_the_same_content(tmp_path: Path) -> None:
    """Import reference/seed-super.json, rebuild the file from the database, and compare.

    Nothing may be lost, added or changed on the way in and back out.
    """
    conn = db.connect(tmp_path / "round-trip.sqlite")
    approve_sample_sources(conn)
    try:
        job = importer.import_file(conn, SEED)
        assert job.state == "done" and job.errors == 0
        rebuilt = rebuild.rebuild_file(conn, job.import_id)
    finally:
        conn.close()
    original = json.loads(SEED.read_text(encoding="utf-8"))
    assert rebuilt == original
    assert json.dumps(rebuilt, sort_keys=True) == json.dumps(original, sort_keys=True)


def test_round_trip_goes_through_the_real_export(tmp_path: Path) -> None:
    """The same seed file, exported with the export module (whole workspaces), must match exactly too."""
    from app import exporter

    conn = db.connect(tmp_path / "round-trip-export.sqlite")

    approve_sample_sources(conn)
    try:
        job = importer.import_file(conn, SEED)
        ws_ids = [r["id"] for r in conn.execute("SELECT id FROM workspaces WHERE import_id = ?", (job.import_id,))]
        data, _report, _listing_ids = exporter.build_export(conn, "workspaces", ws_ids)
    finally:
        conn.close()
    original = json.loads(SEED.read_text(encoding="utf-8"))
    assert data == original
