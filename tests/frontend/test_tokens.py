"""Fails when a page or shared component uses a value that is not a design token (docs/DESIGN.md).

Checked: raw colours (hex, rgb, hsl, the default Tailwind palette, white and black), spacing numbers that are
off the 4 px scale, arbitrary Tailwind values in square brackets, and raw pixel or hex values in inline styles.
The token file itself (frontend/src/index.css) is the one place these are allowed.
"""

import re
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parents[2] / "frontend" / "src"
SCANNED = sorted(list((SRC / "pages").rglob("*.tsx")) + list((SRC / "ui").rglob("*.tsx")) + [SRC / "App.tsx"])

# The only spacing numbers allowed: 0 1 2 3 4 5 6 8 12 (0 to 48 px on the 4 px scale).
ALLOWED_SPACING = {"0", "1", "2", "3", "4", "5", "6", "8", "12"}
SPACING = re.compile(
    r"(?<![\w.])-?(?:[a-z]+:)*(?:p|px|py|pt|pb|pl|pr|m|mx|my|mt|mb|ml|mr|gap|gap-x|gap-y|space-x|space-y|inset)-(\d+(?:\.\d+)?)(?![\w.])"
)
PALETTE = re.compile(
    r"(?<![\w-])(?:[a-z]+:)*(?:text|bg|border|ring|from|via|to|fill|stroke|shadow|outline|divide|placeholder|accent|decoration)"
    r"-(?:slate|gray|zinc|neutral|stone|red|orange|amber|yellow|lime|green|emerald|teal|cyan|sky|blue|indigo|violet|"
    r"purple|fuchsia|pink|rose|white|black)(?:-\d{2,3})?(?:/\d+)?(?![\w-])"
)
HEX = re.compile(r"#(?![/!])[0-9a-fA-F]{3,8}\b")
FUNC_COLOUR = re.compile(r"\b(?:rgba?|hsla?)\(")
ARBITRARY = re.compile(r"(?<![\w$])[a-z:-]+-\[[^\]\s]+\]")
STYLE_RAW = re.compile(r"style=\{\{[^}]*\b(?:\d+(?:\.\d+)?(?:px|rem|em)|#[0-9a-fA-F]{3,8})\b")


def violations():
    found = []
    for path in SCANNED:
        for number, line in enumerate(path.read_text().splitlines(), start=1):
            where = f"{path.relative_to(SRC.parent.parent)}:{number}"
            for match in SPACING.finditer(line):
                if match.group(1) not in ALLOWED_SPACING:
                    found.append(f"{where} spacing '{match.group(0).strip()}' is off the 4 px scale")
            for match in PALETTE.finditer(line):
                found.append(f"{where} palette colour '{match.group(0)}' is not a token")
            if HEX.search(line):
                found.append(f"{where} raw hex colour '{HEX.search(line).group(0)}'")
            if FUNC_COLOUR.search(line):
                found.append(f"{where} raw rgb/hsl colour")
            for match in ARBITRARY.finditer(line):
                found.append(f"{where} arbitrary value '{match.group(0)}'")
            if STYLE_RAW.search(line):
                found.append(f"{where} raw pixel or hex value in an inline style")
    return found


def test_pages_and_components_use_only_tokens():
    found = violations()
    assert not found, "Values outside the design tokens (see docs/DESIGN.md):\n" + "\n".join(found)


@pytest.mark.parametrize("sample", ["p-7", "mt-10", "gap-1.5", "px-2.5"])
def test_check_catches_off_scale_spacing(sample):
    assert SPACING.search(f'className="{sample}"'), sample


@pytest.mark.parametrize("sample", ["text-slate-700", "bg-white/60", "hover:border-blue-400", "text-white"])
def test_check_catches_palette_colours(sample):
    assert PALETTE.search(f'className="{sample}"'), sample


def test_check_allows_tokens_and_routes():
    line = 'className="p-4 text-ink bg-glass border-line" href="#/listing/3"'
    assert all(m.group(1) in ALLOWED_SPACING for m in SPACING.finditer(line))
    assert not PALETTE.search(line)
    assert not HEX.search(line)
