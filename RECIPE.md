# herdr.md

A panel that shows and edits one shared context file, `~/.herdr-md/herdr.md`, which every coding agent (Claude Code, Codex, Antigravity/Gemini, Grok) reads at launch. Saving it rewrites a marked block in each agent's global instruction file, so they all start from the same rules and can see each other's Active work and Shared log.

![herdr.md](preview.png)

**What you see:** a column the theme's `chrome` colour. A 38px header shows a document icon in `accent`, "herdr.md" in 13px semibold, "● unsaved" in `working` when the text differs from disk, then the Reload, Sync and Save buttons (24px high, 6px radius, `surface` background with a `border`; Save turns `solid` while unsaved) and a close ×. Below that is a soft-wrapped Markdown editor without line numbers, using the theme's ANSI colours for headings, bold, code, lists and links. A 24px footer shows the last status ("Saved · 4 agent files checked, 1 updated").

**How it behaves:**
- **Save** (or a key bound to `herdr-md.save`): writes the editor text to a draft under the app's `data/`, then runs `store.py save DRAFT SHA`, which, under the shared OS lock, refuses if herdr.md changed since the panel loaded it (warning toast, edits kept) and otherwise replaces it atomically and syncs.
- **Sync:** runs `sync.py` only.
- **Reload:** loads from disk and discards unsaved edits.
- **Outside changes:** a `watchFolder` loop on `~/.herdr-md` reloads the editor when `herdr.md` changes and nothing is unsaved; with unsaved edits it keeps the draft and its base version and flags "● changed outside". If watching fails it polls every 10 s.
- One operation at a time: buttons and key commands share a busy guard; after a save, `dirty` is recomputed from the editor so text typed during the save stays unsaved.
- **×:** closes the overlay when opened as a window, or runs `layout.hide` on its block when docked (`props.block`, default `"herdr-md"`).

**Built from:** one mod, `mods/herdr-md` (`main.js`, `mod.json` with `place: "none"`, `focusable`, an `overlay` size and a palette entry `mod.open {name:"herdr-md"}`). It uses `EditorState`/`Editor` from gpui-base and, from herdr, `readTextFile`, `writeTextFile`, `watchFolder`, `exec`, `notify`, `nextCommand`, `run`, `props`, `closeOverlay`. It reads and saves through `~/.herdr-md/store.py` (Python 3.8+, found by running `python3`, `python`, `py -3` with a version check), so files over Herdr's 1 MiB `readTextFile` limit and outside the app folder work. Optionally, a layout block with id `herdr-md` docks it beside the terminals.

**Watch out:**
- Async work must run in `cx.spawn(async (cx) => …)`. Calling the `on_click` `cx` after an `await` throws silently and leaves the UI stuck.
- Windows ships a `python3` store stub, and PowerShell 5.1 drops empty arguments: detect Python by running a non-empty version check.
- Write `mod.json` before `main.js`. Herdr docks a mod folder it sees without one at the layout's right edge.
- `sync.py` recognises its block by the `HERDR-CONTEXT:BEGIN/END` comments and leaves the rest of the target files alone.

**Done when:**
- The command palette (Ctrl+Shift+P, Cmd+Shift+P on macOS) → "herdr.md" opens the panel with the file's text.
- Typing shows "● unsaved". Save clears it, and the footer reports the agent copies checked.
- `log.py note "x"` from a terminal makes the panel show the new line without a click.
- `~/.codex/AGENTS.md` (if present) contains the file between the `HERDR-CONTEXT` markers.
