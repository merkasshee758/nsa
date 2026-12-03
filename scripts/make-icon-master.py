"""Makes reference/brand/nsa-icon-master-1024.png: the emblem, unchanged, on a dark rounded square.

Layout follows Apple's 1024 pixel icon grid: a 824 pixel rounded square with 100 pixels of clear space on each side.
The square uses the dark-mode surface colour of the app (#1d2640). The emblem is only scaled and centred, never recoloured.
Run once after the logo changes:  python3 scripts/make-icon-master.py
"""

from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
EMBLEM = ROOT / "reference" / "brand" / "nsa-emblem-square.png"
OUT = ROOT / "reference" / "brand" / "nsa-icon-master-1024.png"
SURFACE = (0x1D, 0x26, 0x40, 255)  # the app's dark-mode surface colour
CANVAS = 1024
TILE = 824          # Apple's grid: the icon body is 824 of 1024
MARGIN = (CANVAS - TILE) // 2
RADIUS = 185        # rounded corners, close to the macOS icon curve
EMBLEM_SHARE = 0.80  # the emblem fills most of the tile, with room around it


def make() -> Image.Image:
    canvas = Image.new("RGBA", (CANVAS, CANVAS), (0, 0, 0, 0))
    mask = Image.new("L", (TILE, TILE), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, TILE - 1, TILE - 1), radius=RADIUS, fill=255)
    tile = Image.new("RGBA", (TILE, TILE), SURFACE)
    canvas.paste(tile, (MARGIN, MARGIN), mask)
    emblem = Image.open(EMBLEM).convert("RGBA")
    side = round(TILE * EMBLEM_SHARE)
    emblem = emblem.resize((side, side), Image.LANCZOS)
    offset = (CANVAS - side) // 2
    canvas.alpha_composite(emblem, (offset, offset))
    return canvas


if __name__ == "__main__":
    make().save(OUT, optimize=True)
    print("made", OUT)
