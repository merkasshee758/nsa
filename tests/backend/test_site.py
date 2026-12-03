"""The built website is served by the same server as the API, with API routes first and page paths falling back to index.html."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import app


@pytest.fixture
def site(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<!doctype html><title>NSA site</title>")
    (dist / "assets" / "app.js").write_text("console.log('built');")
    (dist / "brand").mkdir()
    (dist / "brand" / "favicon-16.png").write_bytes(b"\x89PNG-test")
    # A file next to the site, outside it, that must never be served.
    (tmp_path / "secret.txt").write_text("not for the web")
    monkeypatch.setenv("NSA_SITE_DIR", str(dist))
    return dist


def test_the_root_and_any_page_path_get_the_site(site: Path) -> None:
    client = TestClient(app)
    assert "NSA site" in client.get("/").text
    assert "NSA site" in client.get("/#/listing/1/basics").text
    assert "NSA site" in client.get("/listing/9/pricing").text


def test_built_files_are_served_as_they_are(site: Path) -> None:
    client = TestClient(app)
    assert client.get("/assets/app.js").text == "console.log('built');"
    response = client.get("/brand/favicon-16.png")
    assert response.status_code == 200
    assert response.headers["content-type"] == "image/png"


def test_api_routes_still_answer_first(site: Path) -> None:
    client = TestClient(app)
    assert client.get("/api/health").json() == {"status": "ok"}
    assert client.get("/api/workspaces").status_code == 200


def test_an_unknown_api_route_is_a_plain_404_not_the_site(site: Path) -> None:
    client = TestClient(app)
    response = client.get("/api/does-not-exist")
    assert response.status_code == 404
    assert "NSA site" not in response.text


def test_a_path_cannot_reach_files_outside_the_site(site: Path) -> None:
    client = TestClient(app)
    response = client.get("/..%2Fsecret.txt")
    assert "not for the web" not in response.text
    assert "NSA site" in response.text


def test_without_a_build_the_page_says_to_build(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("NSA_SITE_DIR", str(tmp_path / "missing"))
    response = TestClient(app).get("/listing/1")
    assert response.status_code == 404
    assert "make build" in response.json()["detail"]
