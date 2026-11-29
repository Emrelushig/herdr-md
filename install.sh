#!/bin/sh
# herdr.md installer (macOS / Linux / Git Bash on Windows)
# - scripts  -> ~/.herdr-md          (your herdr.md and config.json are never overwritten)
# - mod      -> ~/.config/herdr-app/mods/herdr-md
set -e
HERE="$(cd "$(dirname "$0")" && pwd)"
DEST="$HOME/.herdr-md"
APP="${HERDR_APP_HOME:-$HOME/.config/herdr-app}"

mkdir -p "$DEST" "$APP/mods/herdr-md"
cp "$HERE/scripts/sync.py" "$HERE/scripts/log.py" "$DEST/"
[ -f "$DEST/herdr.md" ] || cp "$HERE/scripts/herdr.md" "$DEST/"
[ -f "$DEST/config.json" ] || cp "$HERE/scripts/config.json" "$DEST/"
# mod.json first: Herdr docks a mod folder it sees without one.
cp "$HERE/mods/herdr-md/mod.json" "$APP/mods/herdr-md/"
cp "$HERE/mods/herdr-md/doc.svg" "$HERE/mods/herdr-md/main.js" "$APP/mods/herdr-md/"

PY=python3; python3 -c "" >/dev/null 2>&1 || PY=python  # Windows ships a non-working python3 stub
"$PY" "$DEST/sync.py"
echo "herdr.md installed. Edit $DEST/herdr.md, then open it in Herdr: Ctrl+Shift+P → \"herdr.md\"."
