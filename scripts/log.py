"""Herdr shared log tool: every agent writes to herdr.md through this (file-locked, no clobbering).

  python log.py show                  active work + latest log entries
  python log.py start "task — files"  add yourself to Active work (replaces your old line)
  python log.py note "text"           add a dated one-line entry to the Shared log
  python log.py done ["result"]       remove your Active work line and log the result
The agent name comes from the HERDR_AGENT env var; otherwise pass --agent NAME.
"""
import datetime
import os
import sys
import time

ROOT = os.path.dirname(os.path.abspath(__file__))
SOURCE = os.path.join(ROOT, "herdr.md")
LOCK = SOURCE + ".lock"
ACTIVE, LOG = "## Active work", "## Shared log"
ALIASES = {}


def lock():
    for _ in range(100):
        try:
            os.close(os.open(LOCK, os.O_CREAT | os.O_EXCL))
            return
        except FileExistsError:
            if time.time() - os.path.getmtime(LOCK) > 30:  # stale lock
                os.remove(LOCK)
            time.sleep(0.1)
    sys.exit("the log is locked, try again")


def section(lines, heading):
    """(start, end): from the line after `heading` to the next '## ' or the end of the file."""
    i = next(n for n, s in enumerate(lines) if s.strip().startswith(heading))
    j = next((n for n in range(i + 1, len(lines)) if lines[n].startswith("## ")), len(lines))
    return i + 1, j


def entries(lines, heading):
    a, b = section(lines, heading)
    return [n for n in range(a, b) if lines[n].startswith("- ")]


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    args = sys.argv[1:]
    agent = os.environ.get("HERDR_AGENT") or "unknown"
    for flag in ("--agent",):
        if flag in args:
            k = args.index(flag); agent = args[k + 1]; del args[k:k + 2]
    if not args:
        sys.exit(__doc__)
    cmd = ALIASES.get(args[0], args[0])
    text = " ".join(args[1:]).strip().replace("\n", " ")
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")

    if cmd == "show":
        lines = open(SOURCE, encoding="utf-8").read().splitlines()
        print(ACTIVE); [print(lines[n]) for n in entries(lines, ACTIVE)] or print("- (empty)")
        print(LOG); [print(lines[n]) for n in entries(lines, LOG)[:10]]
        return
    if cmd not in ("start", "done", "note"):
        sys.exit(__doc__)
    if cmd in ("start", "note") and not text:
        sys.exit("what are you working on?" if cmd == "start" else "the note is empty")

    lock()
    try:
        lines = open(SOURCE, encoding="utf-8").read().splitlines()
        tag = f"· {agent} ·"
        mine = [n for n in entries(lines, ACTIVE) if tag in lines[n]]
        entry = None
        if cmd == "start":
            for n in reversed(mine): del lines[n]
            a, _ = section(lines, ACTIVE)
            lines.insert(a, f"- {now} {tag} {text}")
        elif cmd == "done":
            task = lines[mine[0]].split(tag, 1)[1].strip() if mine else ""
            for n in reversed(mine): del lines[n]
            entry = f"done: {task}" + (f" → {text}" if text else "")
        else:
            entry = text
        if entry:
            a, _ = section(lines, LOG)
            first = next((n for n in range(a, len(lines)) if lines[n].startswith("- ")), a)
            lines.insert(first, f"- {now} {tag} {entry}")
        with open(SOURCE, "w", encoding="utf-8", newline="\n") as f:
            f.write("\n".join(lines) + "\n")
        print("ok")
    finally:
        os.remove(LOCK)


if __name__ == "__main__":
    main()
