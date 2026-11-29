"""herdr.md shared log: every agent writes Active work / Shared log through this.

  python log.py show                  active work + latest log entries
  python log.py start "task — files"  add yourself to Active work (replaces your old line)
  python log.py note "text"           add a dated one-line entry to the Shared log
  python log.py done ["result"]       remove your Active work line and log the result
Writing needs an agent name: the HERDR_AGENT env var, or --agent NAME.
Writes take the same OS lock as the Herdr panel and sync.py and replace the file atomically.
"""
import datetime
import os
import sys

from common import locked, read_doc, source_path, stdout_utf8, write_doc

ACTIVE, LOG = "## Active work", "## Shared log"
SEP = " · "


def section(lines, heading):
    """(start, end): the lines after `heading` up to the next '## ' heading."""
    try:
        i = next(n for n, s in enumerate(lines) if s.strip() == heading)
    except StopIteration:
        raise SystemExit(f"herdr.md has no '{heading}' section; add it back")
    j = next((n for n in range(i + 1, len(lines)) if lines[n].startswith("## ")), len(lines))
    return i + 1, j


def entries(lines, heading):
    a, b = section(lines, heading)
    return [n for n in range(a, b) if lines[n].startswith("- ")]


def owner(line):
    """Agent field of '- <time> · <agent> · <text>', or None."""
    parts = line.split(SEP, 2)
    return parts[1].strip() if len(parts) == 3 else None


def main():
    stdout_utf8()
    args = sys.argv[1:]
    agent = os.environ.get("HERDR_AGENT", "").strip()
    if "--agent" in args:
        k = args.index("--agent")
        if k + 1 >= len(args):
            sys.exit("--agent needs a name")
        agent = args[k + 1].strip()
        del args[k:k + 2]
    if not args:
        sys.exit(__doc__)
    cmd, text = args[0], " ".join(args[1:]).strip().replace("\n", " ")
    source = source_path()

    if cmd == "show":
        lines = read_doc(source).text.split("\n")
        print(ACTIVE)
        print("\n".join(lines[n] for n in entries(lines, ACTIVE)) or "- (empty)")
        print(LOG)
        print("\n".join(lines[n] for n in entries(lines, LOG)[:10]) or "- (empty)")
        return
    if cmd not in ("start", "done", "note"):
        sys.exit(__doc__)
    if not agent or SEP.strip() in agent:
        sys.exit("set HERDR_AGENT or pass --agent NAME (so your entries aren't mixed up with another agent's)")
    if cmd in ("start", "note") and not text:
        sys.exit("what are you working on?" if cmd == "start" else "the note is empty")

    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    entry = f"- {now}{SEP}{agent}{SEP}"
    with locked():
        doc = read_doc(source)
        lines = doc.text.split("\n")
        mine = [n for n in entries(lines, ACTIVE) if owner(lines[n]) == agent]
        note = None
        if cmd == "start":
            for n in reversed(mine):
                del lines[n]
            a, _ = section(lines, ACTIVE)
            lines.insert(a, entry + text)
        elif cmd == "done":
            task = lines[mine[0]].split(SEP, 2)[2].strip() if mine else ""
            for n in reversed(mine):
                del lines[n]
            note = f"done: {task}" + (f" → {text}" if text else "")
        else:
            note = text
        if note:
            a, b = section(lines, LOG)
            first = next((n for n in range(a, b) if lines[n].startswith("- ")), a)
            lines.insert(first, entry + note)
        write_doc(source, "\n".join(lines), like=doc, source_style=True)
    print("ok")


if __name__ == "__main__":
    main()
