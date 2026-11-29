# herdr.md

**One context file, every agent.** A [Herdr](https://herdr.dev) mod that keeps Claude Code, Codex, Antigravity/Gemini and Grok on the same page: a single `herdr.md` they all read at launch, a shared log they write to, and a panel inside Herdr to edit it.

![herdr.md](assets/hero.png)

## Why

When you run several coding agents side by side, each one starts blind: different instruction files, no idea what the others are doing, the same mistakes repeated. `herdr.md` gives them one source of truth:

- **One file, every agent.** `sync.py` copies `herdr.md` into each tool's global instruction file (`~/.codex/AGENTS.md`, `~/.gemini/GEMINI.md`, `~/.grok/AGENTS.md`) as a marked block, leaving the rest of those files alone. Claude Code gets a live `@import` line in `~/.claude/CLAUDE.md` instead of a copy.
- **A shared log.** Agents run `log.py start / note / done`, which writes to the *Active work* and *Shared log* sections, so they can see who is working on which files. Writes are locked, so two agents writing at once don't overwrite each other.
- **Inside Herdr.** The `herdr-md` mod shows the file in an editor panel: **Save** (Ctrl+S) writes it and syncs every agent, **Sync** pushes the current file again, **Reload** picks up outside changes. The panel also reloads by itself when an agent writes to the log.

## Install

Needs Python 3 and [Herdr](https://herdr.dev).

```sh
git clone https://github.com/Emrelushig/herdr-md
cd herdr-md
./install.sh            # macOS / Linux / Git Bash
# or: powershell -File install.ps1   (Windows)
```

The installer:

- puts `sync.py`, `log.py`, `herdr.md` and `config.json` in `~/.herdr-md/` (an existing `herdr.md` or `config.json` is kept),
- copies the mod to `~/.config/herdr-app/mods/herdr-md`,
- runs a first sync.

Then open the panel in Herdr: **Ctrl+Shift+P → "herdr.md"**.

### As a side panel (optional)

To dock it next to your terminals, add a block to your layout (`~/.config/herdr-app/layouts/<yours>.json`), e.g. beside `main`:

```json
{ "id": "herdr-md", "type": "block", "content": { "mod": "herdr-md" },
  "size": { "px": 460 }, "min": 320, "max": 900, "hidden": true,
  "background": "chrome", "border": { "width": 1, "color": "border" } }
```

Toggle it with `layout.toggle {"id": "herdr-md"}`, from a key in `keys.json`, for example:

```json
"global": { "ctrl-shift-m": { "command": "layout.toggle", "args": { "id": "herdr-md" } } }
```

Ctrl+S inside the panel:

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

The agent's name comes from `HERDR_AGENT` (set it in your launcher), or `--agent <name>`.

Run `python ~/.herdr-md/sync.py` from your agent launchers so each agent starts with the latest copy. `sync.py --list` shows which targets were found.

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

- Targets accept globs, e.g. `~/agents/codex-*/AGENTS.md` for several `CODEX_HOME`s.
- A target is only written when its folder exists, so tools you don't use are skipped.
- `log_keep` trims the log in the copies; the source keeps every entry.

## Files

```
mods/herdr-md/     the Herdr panel (main.js, mod.json, doc.svg)
scripts/sync.py    copies herdr.md into every agent's instruction file
scripts/log.py     Active work / Shared log writer (file-locked)
scripts/herdr.md   template
scripts/config.json
install.sh, install.ps1
```

## License

MIT. Claude, ChatGPT/OpenAI, Antigravity/Google and Grok/xAI names and logos are trademarks of their respective owners and are used only to show compatibility. The logo artwork in the banner comes from [LobeHub Icons](https://github.com/lobehub/lobe-icons) (MIT).
