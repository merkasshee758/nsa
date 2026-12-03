"""Listing links: a file with rule_ids and composition but no relationships list (USVI file 001 shape)."""

import json
import subprocess
import sys
from pathlib import Path

from app import db, importer, rebuild

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
USVI_SHAPE = FIXTURES / "usvi-shape-sample.json"
SEED = Path(__file__).resolve().parents[2] / "reference" / "seed-super.json"
ROOT = Path(__file__).resolve().parents[2]


def _links(conn, import_id: int, workspace_name: str) -> set[tuple[str, str, str, str | None]]:
    rows = conn.execute(
        "SELECT r.source_external_id, r.target_type, r.target_external_id, r.role FROM relationships r "
        "JOIN workspaces w ON w.id = r.workspace_id WHERE w.import_id = ? AND w.name = ? AND r.source_type = 'listing'",
        (import_id, workspace_name)).fetchall()
    return {(row[0], row[1], row[2], row[3]) for row in rows}


def test_rule_and_resource_links_are_written_from_rule_ids_and_composition(tmp_path: Path) -> None:
    conn = db.connect(tmp_path / "links.sqlite")
    try:
        job = importer.import_file(conn, USVI_SHAPE)
        assert job.state == "done" and job.errors == 0
        links = _links(conn, job.import_id, "Shape sample villa")
        assert links == {
            ("w0_lst_stay", "rule", "w0_rul_rate", None),
            ("w0_lst_stay", "rule", "w0_rul_cancel", None),
            ("w0_lst_stay", "resource", "w0_res_house", "space"),
        }
    finally:
        conn.close()


def test_rebuilt_file_contains_the_links_even_though_the_source_had_none(tmp_path: Path) -> None:
    source = json.loads(USVI_SHAPE.read_text(encoding="utf-8"))
    assert all("relationships" not in w for w in source["workspaces"])
    conn = db.connect(tmp_path / "rebuild.sqlite")
    try:
        job = importer.import_file(conn, USVI_SHAPE)
        rebuilt = rebuild.rebuild_file(conn, job.import_id)
    finally:
        conn.close()
    villa = rebuilt["workspaces"][0]
    assert {
        (r["source_id"], r["source_type"], r["target_id"], r["target_type"], r.get("role"))
        for r in villa["relationships"]
    } == {
        ("w0_lst_stay", "listing", "w0_rul_rate", "rule", None),
        ("w0_lst_stay", "listing", "w0_rul_cancel", "rule", None),
        ("w0_lst_stay", "listing", "w0_res_house", "resource", "space"),
    }


def test_a_link_to_something_missing_is_logged_and_not_made(tmp_path: Path) -> None:
    conn = db.connect(tmp_path / "broken.sqlite")
    try:
        job = importer.import_file(conn, USVI_SHAPE)
        assert _links(conn, job.import_id, "Shape sample with a broken link") == set()
        problems = [row["message"] for row in conn.execute(
            "SELECT message FROM activity_log WHERE file_name = ? AND action = 'import problem'", (USVI_SHAPE.name,))]
        assert any("rule 'w1_rul_missing', which is not in this workspace" in p for p in problems)
        assert any("resource 'w1_res_missing', which is not in this workspace" in p for p in problems)
        assert job.errors == 0  # the listing is saved; only the link is left out, as a problem line
    finally:
        conn.close()


def test_seed_super_links_are_not_duplicated(tmp_path: Path) -> None:
    conn = db.connect(tmp_path / "seed.sqlite")
    try:
        job = importer.import_file(conn, SEED)
        duplicates = conn.execute(
            "SELECT COUNT(*) FROM (SELECT workspace_id, source_external_id, target_external_id, COUNT(*) c "
            "FROM relationships WHERE source_type = 'listing' GROUP BY 1, 2, 3 HAVING c > 1)").fetchone()[0]
        assert duplicates == 0
        assert job.counts["relationships"] == 66
    finally:
        conn.close()
