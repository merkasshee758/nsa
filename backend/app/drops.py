"""Read files and pasted text dropped onto a listing.

This turns PDFs, images and pasted text into plain text the placement rules can read.
Every original file is kept as a source; nothing is guessed by AI.
"""

from __future__ import annotations

import io
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from PIL import Image, ImageOps

try:
    import pillow_heif

    pillow_heif.register_heif_opener()
except Exception:  # pillow-heif is optional at runtime only if not installed
    pillow_heif = None


IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp", ".heic", ".heif", ".gif", ".tiff", ".tif", ".bmp"}
PDF_SUFFIXES = {".pdf"}
TEXT_SUFFIXES = {".txt", ".text"}


@dataclass
class ReadPiece:
    kind: str  # pdf, screenshot, pasted_text
    name: str
    text: str
    stored_path: str | None = None
    mime_type: str | None = None
    size_bytes: int | None = None
    warnings: list[str] = field(default_factory=list)


def kind_for_name(name: str, mime_type: str | None = None) -> str | None:
    suffix = Path(name).suffix.lower()
    if suffix in PDF_SUFFIXES or mime_type == "application/pdf":
        return "pdf"
    if suffix in IMAGE_SUFFIXES or (mime_type or "").startswith("image/"):
        return "screenshot"
    if suffix in TEXT_SUFFIXES or (mime_type or "").startswith("text/"):
        return "pasted_text"
    return None


def read_pdf(data: bytes, name: str) -> ReadPiece:
    import pdfplumber

    texts: list[str] = []
    warnings: list[str] = []
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        for index, page in enumerate(pdf.pages, start=1):
            page_text = (page.extract_text() or "").strip()
            if page_text:
                texts.append(page_text)
                continue
            # No real text layer: render page and OCR it.
            try:
                image = page.to_image(resolution=300).original
                ocr_text = read_image_text(image)
            except Exception as error:
                warnings.append(f"page {index}: could not read image text ({error})")
                continue
            if ocr_text.strip():
                texts.append(ocr_text.strip())
            else:
                warnings.append(f"page {index}: no text found")
    return ReadPiece(kind="pdf", name=name, text="\n\n".join(texts).strip(), mime_type="application/pdf",
                     size_bytes=len(data), warnings=warnings)


def read_image(data: bytes, name: str, mime_type: str | None = None) -> ReadPiece:
    with Image.open(io.BytesIO(data)) as img:
        img.load()
        prepared = prepare_image(img)
    text = read_image_text(prepared).strip()
    warnings = [] if text else ["no text found in image"]
    return ReadPiece(kind="screenshot", name=name, text=text, mime_type=mime_type, size_bytes=len(data), warnings=warnings)


def prepare_image(image: Image.Image) -> Image.Image:
    """Fix rotation from EXIF, then normalize for OCR."""
    img = ImageOps.exif_transpose(image)
    img = img.convert("RGB")
    # If image is very wide/tall, keep as is; OCR engines handle it.
    return img


def read_image_text(image: Image.Image) -> str:
    from rapidocr_onnxruntime import RapidOCR

    ocr = _ocr_engine()
    import numpy as np

    result, _ = ocr(np.array(image))
    if not result:
        return ""
    # result items: [box, text, score]
    lines = [item[1] for item in result if isinstance(item, (list, tuple)) and len(item) >= 2 and item[1]]
    return "\n".join(str(line).strip() for line in lines if str(line).strip())


_OCR = None


def _ocr_engine():
    global _OCR
    if _OCR is None:
        from rapidocr_onnxruntime import RapidOCR

        _OCR = RapidOCR()
    return _OCR


def read_pasted_text(text: str, name: str = "pasted text") -> ReadPiece:
    cleaned = clean_pasted_text(text)
    return ReadPiece(kind="pasted_text", name=name, text=cleaned, mime_type="text/plain",
                     size_bytes=len(text.encode("utf-8")))


def clean_pasted_text(text: str) -> str:
    """Keep plain text; drop HTML markup if rich text was pasted."""
    raw = text or ""
    if "<" in raw and ">" in raw and re.search(r"<[a-zA-Z!/][^>]*>", raw):
        raw = _html_to_text(raw)
    raw = raw.replace("\r\n", "\n").replace("\r", "\n")
    raw = re.sub(r"[ \t]+\n", "\n", raw)
    raw = re.sub(r"\n{3,}", "\n\n", raw)
    return raw.strip()


def _html_to_text(html: str) -> str:
    from html.parser import HTMLParser

    class _Text(HTMLParser):
        def __init__(self) -> None:
            super().__init__()
            self.parts: list[str] = []
            self._skip = False

        def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
            if tag in {"script", "style"}:
                self._skip = True
            if tag in {"br", "p", "div", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6"}:
                self.parts.append("\n")

        def handle_endtag(self, tag: str) -> None:
            if tag in {"script", "style"}:
                self._skip = False
            if tag in {"p", "div", "li", "tr", "section", "article"}:
                self.parts.append("\n")

        def handle_data(self, data: str) -> None:
            if not self._skip:
                self.parts.append(data)

    parser = _Text()
    parser.feed(html)
    parser.close()
    return "".join(parser.parts)


def read_upload(data: bytes, name: str, mime_type: str | None = None) -> ReadPiece:
    kind = kind_for_name(name, mime_type)
    if kind == "pdf":
        return read_pdf(data, name)
    if kind == "screenshot":
        return read_image(data, name, mime_type)
    if kind == "pasted_text":
        return read_pasted_text(data.decode("utf-8", errors="replace"), name)
    raise ValueError(f"unsupported file type: {name}")
