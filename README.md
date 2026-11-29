# herdr.md

**One context file, every agent.** A [Herdr](https://herdr.dev) mod that keeps Claude Code, Codex, Antigravity/Gemini and Grok on the same page: a single `herdr.md` they all read at launch, a shared log they write to, and a panel inside Herdr to edit it.

![herdr.md](assets/hero.png)

## Why

When you run several coding agents side by side, each one starts blind: different instruction files, no idea what the others are doing, the same mistakes repeated. `herdr.md` gives them one source of truth:

- **One file, every agent.** `sync.py` copies `herdr.md` into each tool's global instruction file (`~/.codex/AGENTS.md`, `~/.gemini/GEMINI.md`, `~/.grok/AGENTS.md`) as a marked block, leaving the rest of those files alone. Claude Code gets a live `@import` line in `~/.claude/CLAUDE.md` instead of a copy.
- **A shared log.** Agents run `log.py start / note / done`, which writes to the *Active work* and *Shared log* sections, so they can see who is working on which files.
- **Safe writes.** The panel, `log.py` and `sync.py` share one OS-level lock and replace files atomically. The panel refuses to save over a file that changed since you opened it. `sync.py` only touches its own marked block, keeps your BOM and line endings, and skips a target whose markers look damaged instead of guessing.
- **Inside Herdr.** The `herdr-md` mod shows the file in an editor panel: **Save** (Ctrl+S) writes it and syncs every agent, **Sync** pushes the current file again, **Reload** picks up outside changes. The panel also reloads by itself when an agent writes to the log.

## Install

Needs Python 3.8+ (`python3`, `python` or `py -3`) and [Herdr](https://herdr.dev).

```sh
git clone https://github.com/Emrelushig/herdr-md
cd herdr-md
sh install.sh           # macOS / Linux / Git Bash
# or: powershell -File install.ps1   (Windows)
```

You can also download the install ZIP from [GitHub Releases](https://github.com/Emrelushig/herdr-md/releases/latest). Extract it and run `sh install.sh` on macOS/Linux or `powershell -File install.ps1` on Windows from the extracted folder.

The installer:

- puts the scripts, `herdr.md` and `config.json` in `~/.herdr-md/` (an existing `herdr.md` or `config.json` is kept),
- copies the mod to `~/.config/herdr-app/mods/herdr-md` (or `$HERDR_APP_HOME/mods/herdr-md`),
- runs a first sync.

Then open the panel from Herdr's command palette (**Ctrl+Shift+P**, **Cmd+Shift+P** on macOS) → **"herdr.md"**.

### As a side panel (optional)

To dock it next to your terminals, add a block to your layout (`~/.config/herdr-app/layouts/<yours>.json`), e.g. beside `main`:

```json
{ "id": "herdr-md", "type": "block", "content": { "mod": "herdr-md" },
  "size": { "px": 460 }, "min": 320, "max": 900, "hidden": true,
  "background": "chrome", "border": { "width": 1, "color": "border" } }
```

If you give the block another id, pass it to the mod so its × button can hide it: `"content": { "mod": "herdr-md", "props": { "block": "my-id" } }`.

Toggle it with `layout.toggle {"id": "herdr-md"}`, from a key in `keys.json`, for example:

```json
"global": { "ctrl-shift-m": { "command": "layout.toggle", "args": { "id": "herdr-md" } } }
```

To save with Ctrl+S inside the panel, bind it in `keys.json` (there is no default binding):

```json
"mod:herdr-md": { "ctrl-s": "herdr-md.save" }
```

## Use

Edit `~/.herdr-md/herdr.md` (or the panel). The template has sections for rules, the user and a map of the machine. Agents follow the rhythm written at the top of the file:

```sh
python ~/.herdr-md/log.py show                     # who is doing what
python ~/.herdr-md/log.py start "fix login — src/auth/"
python ~/.herdr-md/log.py note "API base URL moved to .env"
python ~/.herdr-md/log.py done "merged, see PR #12"
```

Use `python3` instead of `python` where that is your Python; on Windows with only the launcher, use `py -3 ~/.herdr-md/log.py …` (same for `sync.py`). Writing needs an agent name: `HERDR_AGENT` (set it in your launcher) or `--agent <name>`.

Run `python ~/.herdr-md/sync.py` from your agent launchers so each agent starts with the latest copy. It exits with code 1 if any target failed. `sync.py --list` shows which targets were found.

### Configure targets

`~/.herdr-md/config.json`:

```json
{
  "source": "herdr.md",
  "log_keep": 15,
  "targets": ["~/.codex/AGENTS.md", "~/.gemini/GEMINI.md", "~/.grok/AGENTS.md"],
  "claude_import": "~/.claude/CLAUDE.md"
}
```

- Targets accept globs in the folder part, e.g. `~/agents/codex-*/AGENTS.md` for several `CODEX_HOME`s (the file is created if the folder exists).
- A target is only written when its folder exists, so tools you don't use are skipped.
- `log_keep` trims the log in the copies; the source keeps every entry.
- `source` moves herdr.md; the panel (which then watches that folder), `log.py` and `sync.py` all follow it. If the source is missing, `sync.py` and the panel fail with an error and touch nothing (they never treat it as empty). Sources over 2 MiB are refused, as is a save whose result (after BOM/CRLF) would be over 2 MiB. A target that resolves to the source file itself is a config error and nothing is written.
- A broken config (`log_keep` not an integer >= 0, `targets` not a list of strings, ...) is rejected before anything is written. `log_keep: 0` keeps no log entries in the copies.

### How targets are updated

- Only the block between the exact `HERDR-CONTEXT:BEGIN` / `END` lines is replaced. A marker is a line that is exactly `<!-- HERDR-CONTEXT:BEGIN (generated; edit herdr.md instead) -->` (or the bare `BEGIN` form) or `<!-- HERDR-CONTEXT:END -->`, at column 0, outside fenced code blocks (``` or ~~~). Indented or fenced marker-looking lines are plain text. A target with a second pair, an END before BEGIN, an unmatched marker, a column-0 line that starts like a marker but isn't exact, or an unclosed code fence that may hide a marker is skipped with an error and not written. `herdr.md` itself must not contain a column-0 marker outside a fence or end inside an open fence; the panel checks this before it replaces the source. After splicing, the result is re-scanned and written only if it holds exactly one valid pair.
- The first sync inserts the block and one blank line before your original content. Sync preserves the BOM and every byte outside the block, including mixed line endings and existing blank lines. Generated block lines use the target's dominant newline style.
- Symlinked targets are followed: the real file is replaced and the link stays.
- Just before replacing a target, `sync.py` checks that it did not change since it was read and merges again once if it did. This narrows the window; an editor that doesn't use our lock can still race in the last milliseconds. On Windows a replace blocked by another program is retried for a moment, then reported.
- The panel's Save only writes `herdr.md`; it then runs `sync.py` as a separate step ("Saved · syncing…"). If that sync fails or times out, the save still counts; fix the cause and press Sync.

If you used an early version, open `CLAUDE.md` and delete the old unmanaged `# Herdr shared context (shared with every agent)` heading and the `@…herdr.md` line immediately below it once. Keep the live import inside the managed block.

### Known limits

- An external editor that doesn't use our lock and writes a target in the last milliseconds of a sync can still lose that edit (the check narrows the window, it can't close it).
- Swapping a symlink of the source while a save is running is not detected beyond the path check.
- Sources over 2 MiB are refused (and the panel can't open a source whose JSON form doesn't fit Herdr's output limit).

## Files

```
mods/herdr-md/     the Herdr panel (main.js, mod.json, doc.svg)
scripts/sync.py    copies herdr.md into every agent's instruction file
scripts/log.py     Active work / Shared log writer
scripts/store.py   read/save for the panel (refuses stale saves)
scripts/common.py  config, OS lock, atomic format-preserving writes
scripts/herdr.md   template
scripts/config.json
install.sh, install.ps1
tests/             regression suite and subprocess test drivers
```

Run the regression suite from the repository with `python -I tests/test_herdrmd.py`; the panel's sync-warning summary has `node tests/test_panel_errors.js`.

## License

MIT. Claude, ChatGPT/OpenAI, Antigravity/Google and Grok/xAI names and logos are trademarks of their respective owners and are used only to show compatibility. The logo artwork in the banner comes from [LobeHub Icons](https://github.com/lobehub/lobe-icons) (MIT).
