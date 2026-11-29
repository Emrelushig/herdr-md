"""herdr.md sync: copies the shared context into every agent's global instruction file.

Each target gets the file as one managed block between HERDR-CONTEXT markers; the rest of the
target file is left exactly as it was. Targets come from config.json; a target is only written
when its folder already exists, so tools you don't have installed are skipped. Claude Code gets
a managed block holding a live @import line instead of a copy.

    python sync.py            # sync once (exit code 1 if any target failed)
    python sync.py --list     # show which targets exist
"""
import glob
import os
import re
import sys

from common import ChangedError, config, expand, locked, read_doc, read_source, source_path, stdout_utf8, write_doc

BEGIN = "<!-- HERDR-CONTEXT:BEGIN (generated; edit herdr.md instead) -->"
END = "<!-- HERDR-CONTEXT:END -->"


class MarkerError(Exception):
    pass


def targets(cfg):
    """Existing folders matched by each pattern; the file itself may not exist yet."""
    seen = []
    for pattern in cfg["targets"]:
        pattern = expand(pattern)
        folder, name = os.path.split(pattern)
        for d in sorted(glob.glob(folder)) if glob.has_magic(folder) else [folder]:
            path = os.path.join(d, name)
            if os.path.isdir(d) and path not in seen:
                seen.append(path)
    return seen


def trim_log(text, keep):
    """Keep only the newest `keep` Shared log entries in the copies (the source stays complete)."""
    lines = text.split("\n")
    try:
        i = next(n for n, x in enumerate(lines) if x.strip() == "## Shared log")
    except StopIteration:
        return text
    j = next((n for n in range(i + 1, len(lines)) if lines[n].startswith("## ")), len(lines))
    kept, seen, dropped = [], 0, 0
    for x in lines[i + 1:j]:  # drop only the oldest entries; any other line stays
        if x.startswith("- "):
            seen += 1
            if seen > keep:
                dropped += 1
                continue
        kept.append(x)
    if dropped:
        last = max((n for n, x in enumerate(kept) if x.startswith("- ")), default=len(kept) - 1)
        kept.insert(last + 1, f"- … {dropped} older entries in the source (log.py show)")
    return "\n".join(lines[:i + 1] + kept + lines[j:])


BEGIN_RE = re.compile(r"^<!-- HERDR-CONTEXT:BEGIN(?: \(.*\))? -->$")
FENCE_RE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
LEGACY_HEAD = "# Herdr shared context (shared with every agent)"
LEGACY_IMPORT = re.compile(r"^@\S.*herdr\.md\s*$")


def fenced_lines(lines):
    """(set of line numbers that are fence lines or inside a fenced code block, fence still open?)."""
    fenced, fence = set(), None  # fence = (char, length) while inside one
    for n, line in enumerate(lines):
        m = FENCE_RE.match(line)
        if fence:
            fenced.add(n)
            if m and m.group(1)[0] == fence[0] and len(m.group(1)) >= fence[1] and not m.group(2).strip():
                fence = None
        elif m:
            fenced.add(n)
            fence = (m.group(1)[0], len(m.group(1)))
    return fenced, fence is not None


def scan(lines):
    """([(line number, kind)], fence open at the end?). Kind is 'begin', 'end' or 'bad' (a line that
    starts like a marker but is not exact). Lines inside fenced code blocks are never markers."""
    fenced, open_fence = fenced_lines(lines)
    marks = []
    for n, line in enumerate(lines):
        s = line.strip()
        if n in fenced:
            continue
        if s == END:
            marks.append((n, "end"))
        elif BEGIN_RE.match(s):
            marks.append((n, "begin"))
        elif s.startswith("<!-- HERDR-CONTEXT:"):
            marks.append((n, "bad"))
    return marks, open_fence


def check_body(body):
    """The text we are about to wrap must not contain markers or leave a code fence open,
    otherwise the target could not be parsed back (or would hide our END marker)."""
    marks, open_fence = scan(body.split("\n"))
    if marks:
        raise MarkerError(f"herdr.md contains a HERDR-CONTEXT marker line (line {marks[0][0] + 1}); "
                          "remove it or put it inside a code block. Nothing was written")
    if open_fence:
        raise MarkerError("herdr.md ends inside an unclosed code fence; close it. Nothing was written")


def drop_legacy(lines):
    """Remove the old unmanaged Claude import pair (heading line directly followed by an @...herdr.md
    line) outside the managed block and outside code fences, plus one blank line after it."""
    marks, _ = scan(lines)
    begin = next((n for n, k in marks if k == "begin"), None)
    end = next((n for n, k in marks if k == "end"), None)
    skip, _ = fenced_lines(lines)
    if begin is not None and end is not None:
        skip |= set(range(begin, end + 1))
    out, n = [], 0
    while n < len(lines):
        if (n + 1 < len(lines) and lines[n].rstrip() == LEGACY_HEAD and LEGACY_IMPORT.match(lines[n + 1])
                and n not in skip and n + 1 not in skip):
            n += 2
            if n < len(lines) and lines[n].strip() == "":
                n += 1
            continue
        out.append(lines[n])
        n += 1
    return out


def splice(old, body):
    """Put `body` between the markers in `old`. Only one ordered pair of markers, each on its own
    line and outside code fences, is accepted; anything else is refused instead of guessing."""
    lines = drop_legacy(old.split("\n"))
    marks, _ = scan(lines)
    begins = [n for n, k in marks if k == "begin"]
    ends = [n for n, k in marks if k == "end"]
    bad = [n for n, k in marks if k == "bad"]
    block = [BEGIN] + body.split("\n") + [END]
    if not marks:
        rest = "\n".join(lines).lstrip("\n")  # the user's text stays as it was, one blank line apart
        return "\n".join(block) + ("\n\n" + rest if rest.strip() else "\n")
    if bad or len(begins) != 1 or len(ends) != 1 or begins[0] > ends[0]:
        raise MarkerError(f"found {len(begins)} BEGIN and {len(ends)} END markers"
                          + (f" and {len(bad)} malformed HERDR-CONTEXT line(s)" if bad else "")
                          + " (expected one ordered pair); fix the file by hand, nothing was written")
    return "\n".join(lines[:begins[0]] + block + lines[ends[0] + 1:])


def write_target(path, body):
    """Update one target. If it changes between our read and the replace (an editor saved it),
    merge again from the fresh text once; if that also races, skip it with an error."""
    for attempt in (1, 2):
        doc = read_doc(path)
        new = splice(doc.text, body)
        if new == doc.text:
            return False
        try:
            write_doc(path, new, like=doc, check=True)
            return True
        except ChangedError:
            if attempt == 2:
                raise OSError(f"{path} was changed by another program while syncing; skipped, run sync again") from None


def claude_line(source):
    home = os.path.expanduser("~")
    src = os.path.abspath(source)
    if os.path.normcase(src).startswith(os.path.normcase(home) + os.sep):
        src = "~/" + os.path.relpath(src, home)
    return "@" + src.replace("\\", "/").replace(" ", "\\ ")


def run(cfg=None):
    """Sync once. Caller holds the lock. Returns (checked, changed, errors)."""
    cfg = cfg or config()
    source = source_path(cfg)
    text = read_source(cfg).text.rstrip("\n")  # a missing/oversized source raises before any target is touched
    body = trim_log(text, cfg["log_keep"])
    check_body(body)
    jobs = [(p, body) for p in targets(cfg)]
    if cfg.get("claude_import"):
        claude = expand(cfg["claude_import"])
        if os.path.isdir(os.path.dirname(claude)):
            jobs.append((claude, "# Herdr shared context (live import, shared with every agent)\n" + claude_line(source)))
    seen, unique = set(), []
    for path, b in jobs:  # two names for one file (symlinks, same path twice) are written once
        key = os.path.normcase(os.path.realpath(path))
        if key not in seen:
            seen.add(key)
            unique.append((path, b))
    jobs = unique
    changed, errors = 0, []
    for path, b in jobs:
        try:
            changed += write_target(path, b)
        except Exception as e:  # one bad target must not stop the others
            errors.append(f"{path}: {e}")
    return len(jobs), changed, errors


def main():
    stdout_utf8()
    try:
        cfg = config()
        if "--list" in sys.argv:
            for p in targets(cfg):
                print(p)
            return 0
        with locked():
            checked, changed, errors = run(cfg)
    except Exception as e:
        print(f"[herdr.md] sync failed: {e}", file=sys.stderr)
        return 1
    print(f"{checked} agent files checked, {changed} updated" + (f", {len(errors)} failed." if errors else "."))
    for e in errors:
        print(f"[herdr.md] {e}", file=sys.stderr)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
