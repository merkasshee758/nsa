from pathlib import Path

from app import drops

FIX = Path(__file__).resolve().parents[1] / "fixtures" / "drop"


def test_read_printed_pdf():
    piece = drops.read_pdf((FIX / "printed.pdf").read_bytes(), "printed.pdf")
    assert piece.kind == "pdf"
    assert "Belle Vue Villa" in piece.text
    assert "Guests: 8" in piece.text
    assert "Bedroom 1" in piece.text


def test_read_image_only_pdf():
    piece = drops.read_pdf((FIX / "image-only.pdf").read_bytes(), "image-only.pdf")
    assert piece.kind == "pdf"
    text = piece.text.lower()
    assert "belle" in text and "villa" in text
    assert "bedroom" in text or "king bed" in text


def test_read_png_screenshot():
    piece = drops.read_image((FIX / "screenshot.png").read_bytes(), "screenshot.png", "image/png")
    assert piece.kind == "screenshot"
    assert "Belle Vue" in piece.text


def test_read_tilted_jpeg():
    piece = drops.read_image((FIX / "tilted.jpg").read_bytes(), "tilted.jpg", "image/jpeg")
    assert piece.kind == "screenshot"
    assert "Guests" in piece.text or "Bedrooms" in piece.text


def test_read_heic():
    piece = drops.read_image((FIX / "photo.heic").read_bytes(), "photo.heic", "image/heic")
    assert piece.kind == "screenshot"
    assert "Belle Vue" in piece.text or "Villa" in piece.text


def test_read_plain_pasted_text():
    piece = drops.read_pasted_text((FIX / "pasted.txt").read_text(encoding="utf-8"), "pasted.txt")
    assert piece.kind == "pasted_text"
    assert "Check-in: 3:00 PM" in piece.text


def test_read_rich_pasted_text():
    html = (FIX / "pasted.html").read_text(encoding="utf-8")
    piece = drops.read_pasted_text(html, "pasted.html")
    assert piece.kind == "pasted_text"
    assert "<h1>" not in piece.text
    assert "Belle Vue Villa" in piece.text
    assert "Guests: 8" in piece.text
