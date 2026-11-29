# herdr.md

A panel that shows and edits one shared context file, `~/.herdr-md/herdr.md`, which every coding agent (Claude Code, Codex, Antigravity/Gemini, Grok) reads at launch. Saving it rewrites a marked block in each agent's global instruction file, so they all start from the same rules and can see each other's Active work and Shared log.

![herdr.md](preview.png)

**What you see:** a column the theme's `chrome` colour. A 38px header shows a document icon in `accent`, "herdr.md" in 13px semibold, "● unsaved" in `working` when the text differs from disk, then the Reload, Sync and Save buttons (24px high, 6px radius, `surface` background with a `border`; Save turns `solid` while unsaved) and a close ×. Below that is a soft-wrapped Markdown editor without line numbers, using the theme's ANSI colours for headings, bold, code, lists and links. A 24px footer shows the last status ("Saved · 3 agent copies checked, 1 updated.").

**How it behaves:**
- **Save** (or Ctrl+S via `mod:herdr-md` → `herdr-md.save`): re-reads the file and refuses to save if it changed since it was loaded (warning toast), otherwise writes it with `writeTextFile(path, text, expected)`, then runs `sync.py`.
- **Sync:** runs `sync.py` only.
- **Reload:** loads from disk and discards unsaved edits.
- **Outside changes:** a `watchFolder` loop on `~/.herdr-md` reloads the editor when `herdr.md` changes outside and nothing is unsaved. With unsaved edits it only says "File changed outside".
- **×:** closes the overlay when opened as a window, or runs `layout.hide {id:"herdr-md"}` when docked.

**Built from:** one mod, `mods/herdr-md` (`main.js`, `mod.json` with `place: "none"`, `focusable`, an `overlay` size and a palette entry `mod.open {name:"herdr-md"}`). It uses `EditorState`/`Editor` from gpui-base and, from herdr, `readTextFile`, `writeTextFile`, `watchFolder`, `exec`, `notify`, `nextCommand`, `run`, `props`, `closeOverlay`. It runs `python3`, falling back to `python`, on `~/.herdr-md/sync.py`. Optionally, a layout block with id `herdr-md` docks it beside the terminals.

**Watch out:**
- Async work must run in `cx.spawn(async (cx) => …)`. Calling the `on_click` `cx` after an `await` throws silently and leaves the UI stuck.
- Windows ships a `python3` store stub that exits non-zero, so try `python3`, check the exit code, then fall back to `python`.
- Write `mod.json` before `main.js`. Herdr docks a mod folder it sees without one at the layout's right edge.
- `sync.py` recognises its block by the `HERDR-CONTEXT:BEGIN/END` comments and leaves the rest of the target files alone.

**Done when:**
- Ctrl+Shift+P → "herdr.md" opens the panel with the file's text.
- Typing shows "● unsaved". Save clears it, and the footer reports the agent copies checked.
- `log.py note "x"` from a terminal makes the panel show the new line without a click.
- `~/.codex/AGENTS.md` (if present) contains the file between the `HERDR-CONTEXT` markers.
