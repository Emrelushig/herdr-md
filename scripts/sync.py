"""herdr.md sync: copies the shared context into every agent's global instruction file.

Each target gets the file as one managed block between HERDR-CONTEXT markers; the rest of the
target file is left exactly as it was. Targets come from config.json; a target is only written
when its folder already exists, so tools you don't have installed are skipped. Claude Code gets
a managed block holding a live @import line instead of a copy.

Marker rules (anything else is refused, never guessed): a marker is a line that is EXACTLY
  <!-- HERDR-CONTEXT:BEGIN (generated; edit herdr.md instead) -->   (or the bare BEGIN form)
  <!-- HERDR-CONTEXT:END -->
at column 0 and outside fenced code blocks (``` or ~~~). Indented marker-looking lines are plain
text. A target needs exactly one BEGIN followed by one END (or none at all, then the block is added
at the top); a column-0 line starting with "<!-- HERDR-CONTEXT:" that is not exact, a second pair,
an END before BEGIN, or an unclosed code fence hiding a marker makes the target be skipped with an
error. herdr.md itself must not contain a column-0 marker outside a fence or end inside an open fence.
The text is re-scanned after splicing and only written if it holds exactly one valid pair.

    python sync.py            # sync once (exit code 1 if any target failed)
    python sync.py --list     # show which targets exist
"""
import glob
import os
import re
import sys

from common import ChangedError, config, expand, locked, read_doc, read_source, source_path, source_real, stdout_utf8, write_doc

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


BEGIN_RE = re.compile(r"^<!-- HERDR-CONTEXT:BEGIN(?: \(generated; edit herdr\.md instead\))? -->$")
FENCE_RE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
PREFIX = "<!-- HERDR-CONTEXT:"
LEGACY_HEAD = "# Herdr shared context (shared with every agent)"
LEGACY_IMPORT = re.compile(r"^@(\S.*)$")
LEGACY_SUFFIXES = ("/.herdr-hesaplar/herdr.md", "/.herdr-md/herdr.md")


def fenced_lines(lines):
    """(line numbers that are fence lines or inside a fenced code block, index where a fence is
    still open at the end or None). An opening fence is up to 3 spaces + 3 or more ` or ~ (a backtick
    fence's info string must not contain a backtick); it closes on the same character at least as
    long, then only spaces."""
    fenced, fence, opened = set(), None, None  # fence = (char, length) while inside one
    for n, line in enumerate(lines):
        m = FENCE_RE.match(line)
        if fence:
            fenced.add(n)
            if m and m.group(1)[0] == fence[0] and len(m.group(1)) >= fence[1] and not m.group(2).strip(" \t"):
                fence, opened = None, None
        elif m and not (m.group(1)[0] == "`" and "`" in m.group(2)):
            fenced.add(n)
            fence, opened = (m.group(1)[0], len(m.group(1))), n
    return fenced, opened


def scan(lines):
    """([(line number, kind)], index of a fence left open or None). Kind is 'begin', 'end' or 'bad'
    (column-0 line starting like a marker but not exact). Only column-0 lines outside fences count."""
    fenced, opened = fenced_lines(lines)
    marks = []
    for n, line in enumerate(lines):
        if n in fenced or not line.startswith(PREFIX):
            continue
        marks.append((n, "end" if line == END else "begin" if BEGIN_RE.match(line) else "bad"))
    return marks, opened


def check_body(body):
    """The text we are about to wrap must not contain a column-0 marker outside fences or leave a
    code fence open, otherwise the target could not be parsed back (or would hide our END marker)."""
    marks, opened = scan(body.split("\n"))
    if marks:
        raise MarkerError(f"herdr.md contains a HERDR-CONTEXT marker line (line {marks[0][0] + 1}); "
                          "remove it or put it inside a code block. Nothing was written")
    if opened is not None:
        raise MarkerError("herdr.md ends inside an unclosed code fence; close it. Nothing was written")


def prepare_body(text, cfg):
    """Trimmed text for the copies, validated. Raises MarkerError."""
    body = trim_log(text.rstrip("\n"), cfg["log_keep"])
    check_body(body)
    return body


def drop_legacy(lines, source):
    """Remove the old unmanaged Claude import pair (heading line directly followed by an @path line
    that points at the current source or at an old default herdr.md location) outside the managed
    block and outside code fences, plus one blank line after it. Used for the Claude target only."""
    marks, _ = scan(lines)
    begin = next((n for n, k in marks if k == "begin"), None)
    end = next((n for n, k in marks if k == "end"), None)
    skip, _ = fenced_lines(lines)
    if begin is not None and end is not None:
        skip |= set(range(begin, end + 1))
    src = os.path.normcase(os.path.realpath(source))

    def ours(line):
        m = LEGACY_IMPORT.match(line.rstrip())
        if not m:
            return False
        p = m.group(1).replace("\\ ", " ")
        real = os.path.realpath(os.path.expanduser(p))
        return os.path.normcase(real) == src or real.replace("\\", "/").endswith(LEGACY_SUFFIXES)

    out, n = [], 0
    while n < len(lines):
        if (n + 1 < len(lines) and lines[n].rstrip() == LEGACY_HEAD and n not in skip and n + 1 not in skip
                and ours(lines[n + 1])):
            n += 2
            if n < len(lines) and lines[n].strip() == "":
                n += 1
            continue
        out.append(lines[n])
        n += 1
    return out


def verify(text):
    marks, _ = scan(text.split("\n"))
    if [k for _, k in marks] != ["begin", "end"]:
        raise MarkerError("internal check failed: the result would not hold exactly one valid marker pair; nothing was written")


def splice(old, body, legacy_source=None):
    """Put `body` between the markers in `old` (see the module docstring for the marker rules)."""
    lines = old.split("\n")
    if legacy_source:
        lines = drop_legacy(lines, legacy_source)
    marks, opened = scan(lines)
    if opened is not None and any(x.startswith(PREFIX) for x in lines[opened:]):
        raise MarkerError("a code fence in the file is never closed and may hide the HERDR-CONTEXT markers; "
                          "close it by hand, nothing was written")
    begins = [n for n, k in marks if k == "begin"]
    ends = [n for n, k in marks if k == "end"]
    bad = [n for n, k in marks if k == "bad"]
    block = [BEGIN] + body.split("\n") + [END]
    if not marks:
        rest = "\n".join(lines).lstrip("\n")  # the user's text stays as it was, one blank line apart
        new = "\n".join(block) + ("\n\n" + rest if rest.strip() else "\n")
    else:
        if bad or len(begins) != 1 or len(ends) != 1 or begins[0] > ends[0]:
            raise MarkerError(f"found {len(begins)} BEGIN and {len(ends)} END markers"
                              + (f" and {len(bad)} malformed HERDR-CONTEXT line(s)" if bad else "")
                              + " (expected one ordered pair); fix the file by hand, nothing was written")
        new = "\n".join(lines[:begins[0]] + block + lines[ends[0] + 1:])
    verify(new)
    return new


def write_target(path, body, legacy_source=None):
    """Update one target. If it changes between our read and the replace (an editor saved it),
    merge again from the fresh text once; if that also races, skip it with an error."""
    for attempt in (1, 2):
        doc = read_doc(path)
        new = splice(doc.text, body, legacy_source)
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
    src_real = source_real(cfg)
    doc = read_source(cfg)  # missing/oversized/vanished source raises before any target is touched
    body = prepare_body(doc.text, cfg)
    claude = expand(cfg["claude_import"]) if cfg.get("claude_import") else None
    jobs = [(p, body, None) for p in targets(cfg)]
    if claude and os.path.isdir(os.path.dirname(claude)):
        jobs.append((claude, "# Herdr shared context (live import, shared with every agent)\n"
                     + claude_line(source_path(cfg)), src_real))
    for path in [j[0] for j in jobs] + ([claude] if claude else []):
        if os.path.normcase(os.path.realpath(path)) == os.path.normcase(src_real):
            raise ValueError(f"config error: {path} resolves to the source file {src_real}; "
                             "remove it from targets/claude_import. Nothing was written")
    seen, unique = set(), []
    for job in jobs:  # two names for one file (symlinks, same path twice) are written once
        key = os.path.normcase(os.path.realpath(job[0]))
        if key not in seen:
            seen.add(key)
            unique.append(job)
    changed, errors = 0, []
    for path, b, legacy in unique:
        try:
            changed += write_target(path, b, legacy)
        except Exception as e:  # one bad target must not stop the others
            errors.append(f"{path}: {e}")
    return len(unique), changed, errors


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
