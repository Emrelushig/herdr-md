"""herdr.md sync: copies the shared context into every agent's global instruction file.

Each target gets the file as one marked block (the rest of the target file is untouched).
Targets come from config.json next to this script; a target is only written when its
folder already exists (so tools you don't have installed are skipped).

    python sync.py            # sync once
    python sync.py --list     # show which targets exist
"""
import glob
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
CONFIG = os.path.join(ROOT, "config.json")
BEGIN = "<!-- HERDR-CONTEXT:BEGIN (generated; edit herdr.md instead) -->"
END = "<!-- HERDR-CONTEXT:END -->"
BLOCK = re.compile(r"<!-- HERDR-CONTEXT:BEGIN[^>]*-->.*?<!-- HERDR-CONTEXT:END -->", re.S)

DEFAULTS = {
    "source": "herdr.md",
    "log_keep": 15,
    "targets": [
        "~/.codex/AGENTS.md",
        "~/.gemini/GEMINI.md",
        "~/.grok/AGENTS.md",
    ],
    "claude_import": "~/.claude/CLAUDE.md",
}


def config():
    cfg = dict(DEFAULTS)
    if os.path.exists(CONFIG):
        cfg.update(json.load(open(CONFIG, encoding="utf-8")))
    return cfg


def expand(p):
    p = os.path.expandvars(os.path.expanduser(p))
    return p if os.path.isabs(p) else os.path.join(ROOT, p)


def targets(cfg):
    seen = set()
    for pattern in cfg["targets"]:
        for path in sorted(glob.glob(expand(pattern))) or [expand(pattern)]:
            if os.path.isdir(os.path.dirname(path)) and path not in seen:
                seen.add(path)
                yield path


def trim_log(text, keep):
    """Keep only the newest `keep` Shared log entries in the copies (the source stays complete)."""
    lines = text.splitlines()
    try:
        i = next(n for n, x in enumerate(lines) if x.startswith("## Shared log"))
    except StopIteration:
        return text
    j = next((n for n in range(i + 1, len(lines)) if lines[n].startswith("## ")), len(lines))
    entries = [x for x in lines[i + 1:j] if x.startswith("- ")]
    more = [f"- … {len(entries) - keep} older entries in the source (log.py show)"] if len(entries) > keep else []
    return "\n".join(lines[:i + 1] + entries[:keep] + more + lines[j:])


def write(path, block):
    old = open(path, encoding="utf-8").read() if os.path.exists(path) else ""
    new = BLOCK.sub(lambda _m: block, old, count=1) if BLOCK.search(old) else block + ("\n\n" + old if old.strip() else "\n")
    if new == old:
        return False
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(new)
    return True


def claude_import(path, source):
    """Claude Code expands @path imports, so it reads the live file instead of a copy."""
    if not path or not os.path.isdir(os.path.dirname(path)):
        return
    line = "@" + source.replace("\\", "/")
    old = open(path, encoding="utf-8").read() if os.path.exists(path) else ""
    if line not in old:
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write(f"# Herdr shared context (shared with every agent)\n{line}\n" + ("\n" + old if old else ""))


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    cfg = config()
    source = expand(cfg["source"])
    if "--list" in sys.argv:
        for p in targets(cfg):
            print(p)
        return
    try:
        text = open(source, encoding="utf-8").read().rstrip()
        block = f"{BEGIN}\n{trim_log(text, cfg['log_keep'])}\n{END}"
        paths = list(targets(cfg))
        changed = sum(write(p, block) for p in paths)
        claude_import(expand(cfg["claude_import"]) if cfg.get("claude_import") else None, source)
        print(f"{len(paths)} agent copies checked, {changed} updated.")
    except Exception as e:  # never block an agent launch
        print(f"[herdr.md] warning: {e}")


if __name__ == "__main__":
    main()
