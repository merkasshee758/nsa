"""The drop endpoints, called over HTTP the way the listing page calls them."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import db, drop_apply, importer, main

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "usvi-shape-sample.json"
DROP_FIX = Path(__file__).resolve().parents[1] / "fixtures" / "drop"


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    database = tmp_path / "drop-api.sqlite"
    monkeypatch.setenv("NSA_DB_PATH", str(database))
    # Keep dropped files out of the project's uploads folder during tests.
    monkeypatch.setattr(main, "DROP_UPLOAD_DIR", tmp_path / "uploads" / "drops")
    connection = db.connect(database)
    importer.import_file(connection, FIXTURE)
    connection.close()
    with TestClient(main.app) as test_client:
        yield test_client


def _cottage(client: TestClient) -> int:
    conn = db.connect()
    try:
        return conn.execute("SELECT id FROM listings WHERE name = 'Cottage'").fetchone()[0]
    finally:
        conn.close()


def _detail(client: TestClient, listing_id: int) -> dict:
    conn = db.connect()
    try:
        return drop_apply.editor.listing_detail(conn, listing_id)
    finally:
        conn.close()


def _without_history(detail: dict) -> dict:
    return {k: v for k, v in detail.items() if k != "history"}


def _post_drop(client: TestClient, listing_id: int, files=None, text: str = ""):
    return client.post(f"/api/listings/{listing_id}/drop", files=files or [], data={"text": text})


def _pdf(name: str = "printed.pdf"):
    return ("files", (name, (DROP_FIX / name).read_bytes(), "application/pdf"))


def _jpeg(name: str = "tilted.jpg"):
    return ("files", (name, (DROP_FIX / name).read_bytes(), "image/jpeg"))


def test_a_pdf_jpeg_and_pasted_text_drop_in_one_go(client: TestClient) -> None:
    lid = _cottage(client)
    text = (DROP_FIX / "pasted.txt").read_text(encoding="utf-8")
    response = _post_drop(client, lid, files=[_pdf(), _jpeg()], text=text)
    assert response.status_code == 200, response.text
    body = response.json()
    summary = body["drop_summary"]
    kinds = [f["kind"] for f in summary["files"]]
    assert kinds == ["pdf", "screenshot", "pasted_text"]
    assert body["drop_id"]
    total = len(summary["filled"]) + len(summary["updated"]) + len(summary["choices"])
    assert total > 0
    # The counts shown on the page are the lengths of these lists.
    assert all({"field", "label", "value", "source_kind", "file_name", "line"} <= set(c) for c in summary["filled"])


def test_a_drop_with_nothing_in_it_is_refused(client: TestClient) -> None:
    response = _post_drop(client, _cottage(client))
    assert response.status_code == 400
    assert "drop a file or paste some text" in response.json()["detail"]


def test_a_broken_file_is_refused_in_plain_words_and_logged(client: TestClient) -> None:
    lid = _cottage(client)
    broken = ("files", ("broken.pdf", b"this is not a pdf at all", "application/pdf"))
    response = _post_drop(client, lid, files=[broken])
    assert response.status_code == 400
    assert "could not read 'broken.pdf'" in response.json()["detail"]
    conn = db.connect()
    try:
        logged = conn.execute("SELECT message FROM activity_log WHERE action = 'drop error'").fetchall()
        assert any("broken.pdf" in row[0] for row in logged)
        # Nothing from the broken drop is kept on the listing.
        assert conn.execute("SELECT COUNT(*) FROM files WHERE drop_kind IS NOT NULL").fetchone()[0] == 0
    finally:
        conn.close()


def test_undo_over_http_restores_the_listing(client: TestClient) -> None:
    lid = _cottage(client)
    before = _detail(client, lid)
    drop_id = _post_drop(client, lid, text=(DROP_FIX / "pasted.txt").read_text(encoding="utf-8")).json()["drop_id"]

    response = client.post(f"/api/listings/{lid}/drops/{drop_id}/undo")
    assert response.status_code == 200, response.text
    assert _without_history(response.json()) == _without_history(before)

    again = client.post(f"/api/listings/{lid}/drops/{drop_id}/undo")
    assert again.status_code == 400


def test_keep_mine_and_use_this_over_http(client: TestClient) -> None:
    lid = _cottage(client)
    conn = db.connect()
    try:
        from app import store
        store.set_by_hand(conn, "listings", lid, "name", "Our own name")
        conn.commit()
    finally:
        conn.close()
    body = _post_drop(client, lid, text=(DROP_FIX / "pasted.txt").read_text(encoding="utf-8")).json()
    choice = next(c for c in body["drop_summary"]["choices"] if c["field"] == "name")

    kept = client.post(f"/api/listings/{lid}/drops/choices", json={"choice": choice, "use_theirs": False})
    assert kept.status_code == 200, kept.text
    assert kept.json()["name"] == "Our own name"

    used = client.post(f"/api/listings/{lid}/drops/choices", json={"choice": choice, "use_theirs": True})
    assert used.status_code == 200, used.text
    assert used.json()["name"] == "Belle Vue Villa"


def test_choice_with_a_made_up_field_is_refused(client: TestClient) -> None:
    lid = _cottage(client)
    bad = {"table": "listings", "row_id": lid, "field": "name; drop table listings", "mine": "a", "theirs": "b"}
    response = client.post(f"/api/listings/{lid}/drops/choices", json={"choice": bad, "use_theirs": True})
    assert response.status_code == 400


def test_the_photo_question_is_asked_and_answered_with_one_click(client: TestClient) -> None:
    lid = _cottage(client)
    body = _post_drop(client, lid, files=[("files", ("property-photo.jpg", (DROP_FIX / "property-photo.jpg").read_bytes(), "image/jpeg"))]).json()
    question = body["drop_summary"]["photo_question"]
    assert question and question["file_name"] == "property-photo.jpg"
    assert question["answered"] is None

    # Nothing is added until the answer comes.
    conn = db.connect()
    try:
        links_before = conn.execute("SELECT COUNT(*) FROM relationships WHERE source_type = 'file' AND target_type = 'listing' AND target_external_id = (SELECT external_id FROM listings WHERE id = ?)", (lid,)).fetchone()[0]
    finally:
        conn.close()

    bad = client.post(f"/api/listings/{lid}/drops/{body['drop_id']}/photo", json={})
    assert bad.status_code == 400

    yes = client.post(f"/api/listings/{lid}/drops/{body['drop_id']}/photo", json={"add_as_photo": True})
    assert yes.status_code == 200, yes.text
    conn = db.connect()
    try:
        links_after = conn.execute("SELECT COUNT(*) FROM relationships WHERE source_type = 'file' AND target_type = 'listing' AND target_external_id = (SELECT external_id FROM listings WHERE id = ?)", (lid,)).fetchone()[0]
    finally:
        conn.close()
    assert links_after == links_before + 1

    again = client.post(f"/api/listings/{lid}/drops/{body['drop_id']}/photo", json={"add_as_photo": False})
    assert again.status_code == 400

    # Undoing the drop takes the photo link back out, too.
    client.post(f"/api/listings/{lid}/drops/{body['drop_id']}/undo")
    conn = db.connect()
    try:
        links_undone = conn.execute("SELECT COUNT(*) FROM relationships WHERE source_type = 'file' AND target_type = 'listing' AND target_external_id = (SELECT external_id FROM listings WHERE id = ?)", (lid,)).fetchone()[0]
    finally:
        conn.close()
    assert links_undone == links_before


def test_saying_no_to_the_photo_question_adds_nothing(client: TestClient) -> None:
    lid = _cottage(client)
    body = _post_drop(client, lid, files=[("files", ("property-photo.jpg", (DROP_FIX / "property-photo.jpg").read_bytes(), "image/jpeg"))]).json()
    no = client.post(f"/api/listings/{lid}/drops/{body['drop_id']}/photo", json={"add_as_photo": False})
    assert no.status_code == 200, no.text
    assert no.json()["drop_summary"]["photo_question"]["answered"] == "not_a_photo"
