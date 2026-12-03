#!/bin/bash
# Builds build/NSA Task Force.app: a stay-open AppleScript app that starts the backend and opens the site.
# It runs the project in place (this Mac, this project folder). It does not bundle Python.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
BUILD="$ROOT/build"
APP="$BUILD/NSA Task Force.app"

[ -f "$ROOT/frontend/dist/index.html" ] || { echo "The site is not built. Run make build first."; exit 1; }
[ -x "$ROOT/.venv/bin/python" ] || { echo "The Python environment (.venv) is missing. Run make setup first."; exit 1; }

"$ROOT/scripts/make-icon.sh"

rm -rf "$APP"
mkdir -p "$BUILD"
# Put this project's folder into the launcher script. The app is for this Mac only.
sed "s#__PROJECT_DIR__#$ROOT#g" "$ROOT/scripts/NSA-Task-Force.applescript" > "$BUILD/launcher.applescript"
osacompile -s -o "$APP" "$BUILD/launcher.applescript"
cp "$BUILD/AppIcon.icns" "$APP/Contents/Resources/applet.icns"
# Set a key in the app's Info.plist, adding it if it is not there yet.
set_plist() {
  /usr/libexec/PlistBuddy -c "Set :$1 $2" "$APP/Contents/Info.plist" 2>/dev/null \
    || /usr/libexec/PlistBuddy -c "Add :$1 string $2" "$APP/Contents/Info.plist"
}
set_plist CFBundleIdentifier local.nsa-task-force
set_plist CFBundleName "NSA Task Force"
touch "$APP"
echo "Made $APP"
