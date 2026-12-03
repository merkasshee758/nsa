#!/bin/bash
# Makes build/AppIcon.icns from reference/brand/nsa-emblem.png, using sips and iconutil (built into macOS).
# The master (scripts/make-icon-master.py) puts the unchanged emblem on the dark tile. This only scales it.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SRC="$ROOT/reference/brand/nsa-icon-master-1024.png"
ICONSET="$ROOT/build/AppIcon.iconset"

[ -f "$SRC" ] || { echo "The logo is missing: $SRC"; exit 1; }
width=$(sips -g pixelWidth "$SRC" | awk '/pixelWidth/ {print $2}')
height=$(sips -g pixelHeight "$SRC" | awk '/pixelHeight/ {print $2}')
if [ "$width" != "$height" ]; then
  echo "The logo is ${width} by ${height}, not square. Tell the developer before making the icon."
  exit 1
fi

rm -rf "$ICONSET"
mkdir -p "$ICONSET"
for size in 16 32 128 256 512; do
  sips -z "$size" "$size" "$SRC" --out "$ICONSET/icon_${size}x${size}.png" >/dev/null
  double=$((size * 2))
  sips -z "$double" "$double" "$SRC" --out "$ICONSET/icon_${size}x${size}@2x.png" >/dev/null
done
iconutil -c icns "$ICONSET" -o "$ROOT/build/AppIcon.icns"
echo "Made build/AppIcon.icns (16 to 1024 pixels, 1x and 2x)."
