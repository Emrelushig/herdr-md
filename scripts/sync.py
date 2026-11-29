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
import sys

from common import config, expand, locked, read_doc, source_path, stdout_utf8, write_doc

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


def is_begin(line):
    s = line.strip()
    return s.startswith("<!-- HERDR-CONTEXT:BEGIN") and s.endswith("-->")


def splice(old, body):
    """Put `body` between the markers in `old`. Only one ordered pair of markers, each on its own
    line, is accepted; anything else is refused instead of guessing what to delete."""
    lines = old.split("\n")
    begins = [n for n, x in enumerate(lines) if is_begin(x)]
    ends = [n for n, x in enumerate(lines) if x.strip() == END]
    block = [BEGIN] + body.split("\n") + [END]
    if not begins and not ends:
        rest = old.strip("\n")
        return "\n".join(block) + ("\n\n" + rest + "\n" if rest else "\n")
    if len(begins) != 1 or len(ends) != 1 or begins[0] > ends[0]:
        raise MarkerError(f"found {len(begins)} BEGIN and {len(ends)} END markers (expected one ordered pair); "
                          "fix the file by hand, nothing was written")
    return "\n".join(lines[:begins[0]] + block + lines[ends[0] + 1:])


def write_target(path, body):
    doc = read_doc(path)
    new = splice(doc.text, body)
    if new == doc.text:
        return False
    write_doc(path, new, like=doc)
    return True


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
    text = read_doc(source).text.rstrip("\n")
    body = trim_log(text, int(cfg.get("log_keep", 15)))
    jobs = [(p, body) for p in targets(cfg)]
    if cfg.get("claude_import"):
        claude = expand(cfg["claude_import"])
        if os.path.isdir(os.path.dirname(claude)):
            jobs.append((claude, "# Herdr shared context (live import, shared with every agent)\n" + claude_line(source)))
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
