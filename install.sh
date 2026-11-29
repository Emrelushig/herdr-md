#!/bin/sh
# herdr.md installer (macOS / Linux / Git Bash on Windows)
# - scripts  -> ~/.herdr-md          (your herdr.md and config.json are never overwritten)
# - mod      -> $HERDR_APP_HOME or ~/.config/herdr-app, in mods/herdr-md
set -e
HERE="$(cd "$(dirname "$0")" && pwd)"
DEST="$HOME/.herdr-md"
APP="${HERDR_APP_HOME:-$HOME/.config/herdr-app}"

# A real Python 3 (Windows ships a python3 stub that only opens the Store).
PY=""
for c in python3 python "py -3"; do
  if $c -c "import sys; sys.exit(0 if sys.version_info >= (3, 8) else 1)" >/dev/null 2>&1; then PY="$c"; break; fi
done
[ -n "$PY" ] || { echo "herdr.md needs Python 3.8+ (python3, python or py -3)." >&2; exit 1; }

mkdir -p "$DEST" "$APP/mods/herdr-md" "$APP/data"
for f in common.py sync.py store.py log.py; do cp "$HERE/scripts/$f" "$DEST/"; done
[ -f "$DEST/herdr.md" ] || cp "$HERE/scripts/herdr.md" "$DEST/"
[ -f "$DEST/config.json" ] || cp "$HERE/scripts/config.json" "$DEST/"
# mod.json first: Herdr docks a mod folder it sees without one.
cp "$HERE/mods/herdr-md/mod.json" "$APP/mods/herdr-md/"
cp "$HERE/mods/herdr-md/doc.svg" "$HERE/mods/herdr-md/main.js" "$APP/mods/herdr-md/"

if $PY "$DEST/sync.py"; then
  echo "herdr.md installed: scripts in $DEST, mod in $APP/mods/herdr-md (Python: $PY)."
  echo "Edit $DEST/herdr.md, then open it in Herdr from the command palette: \"herdr.md\"."
else
  echo "herdr.md installed, but the first sync reported errors (see above)." >&2
  exit 1
fi
