#!/bin/bash
# Makes build/NSA-Task-Force.dmg: the app, an Applications shortcut to drag it onto, and the logo as the disk icon.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
BUILD="$ROOT/build"
APP="$BUILD/NSA Task Force.app"
DMG="$BUILD/NSA-Task-Force.dmg"
WORK="$BUILD/dmg-work"
[ -d "$APP" ] || { echo "The app is missing. Run make mac-app first."; exit 1; }

rm -rf "$WORK" "$DMG"
mkdir -p "$WORK/stage"
ditto "$APP" "$WORK/stage/NSA Task Force.app"
ln -s /Applications "$WORK/stage/Applications"
hdiutil create -volname "NSA Task Force" -srcfolder "$WORK/stage" -ov -format UDRW "$WORK/writable.dmg" >/dev/null

# Put the logo on the disk and mark the disk as having its own icon.
mount_point="$(hdiutil attach -nobrowse -noverify "$WORK/writable.dmg" | awk -F'\t' '/\/Volumes\// {print $NF}' | tail -n 1)"
cp "$BUILD/AppIcon.icns" "$mount_point/.VolumeIcon.icns"
SetFile -a C "$mount_point"
SetFile -a V "$mount_point/.VolumeIcon.icns"
sync
hdiutil detach "$mount_point" >/dev/null

hdiutil convert "$WORK/writable.dmg" -format UDZO -o "$DMG" >/dev/null
rm -rf "$WORK"
echo "Made $DMG"
