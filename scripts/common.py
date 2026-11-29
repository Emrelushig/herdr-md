"""Shared helpers for herdr.md: config, an OS-level file lock and atomic, format-preserving writes."""
import contextlib
import hashlib
import json
import os
import tempfile

ROOT = os.path.dirname(os.path.abspath(__file__))
CONFIG = os.path.join(ROOT, "config.json")
DEFAULTS = {
    "source": "herdr.md",
    "log_keep": 15,
    "targets": ["~/.codex/AGENTS.md", "~/.gemini/GEMINI.md", "~/.grok/AGENTS.md"],
    "claude_import": "~/.claude/CLAUDE.md",
}


def expand(p):
    p = os.path.expandvars(os.path.expanduser(p))
    return p if os.path.isabs(p) else os.path.join(ROOT, p)


def validate(cfg):
    """Refuse a config that would only fail halfway through a save or sync."""
    if not isinstance(cfg.get("source"), str) or not cfg["source"].strip():
        raise ValueError("config.json: 'source' must be a non-empty string")
    keep = cfg.get("log_keep")
    if isinstance(keep, bool) or not isinstance(keep, int) or keep < 0:
        raise ValueError("config.json: 'log_keep' must be an integer >= 0")
    t = cfg.get("targets")
    if not isinstance(t, list) or not all(isinstance(x, str) and x for x in t):
        raise ValueError("config.json: 'targets' must be a list of path strings")
    ci = cfg.get("claude_import")
    if ci is not None and not isinstance(ci, str):
        raise ValueError("config.json: 'claude_import' must be a string (or empty)")


def config():
    """Config with defaults. Raises ValueError with a readable message on a broken config.json."""
    cfg = dict(DEFAULTS)
    if os.path.exists(CONFIG):
        try:
            with open(CONFIG, encoding="utf-8-sig") as f:  # tolerate a BOM (PowerShell 5.1)
                loaded = json.load(f)
        except json.JSONDecodeError as e:
            raise ValueError(f"config.json is not valid JSON: {e}") from e
        if not isinstance(loaded, dict):
            raise ValueError("config.json must contain a JSON object")
        cfg.update(loaded)
    validate(cfg)
    return cfg


def source_path(cfg=None):
    return expand((cfg or config())["source"])


def sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# ---- text files: keep BOM and newline style -------------------------------------------------

MAX_SOURCE = 2 * 1024 * 1024  # bigger sources/drafts are refused (the panel reads them through a 8 MiB pipe)


class ChangedError(OSError):
    """The file changed between reading it and replacing it."""


class Doc:
    """Text of a file plus how it was stored (BOM, newline), so a rewrite keeps the format.
    `raw` is the exact bytes read (None if the file did not exist), for write_doc(check=True)."""

    def __init__(self, text="", bom=False, newline="\n", exists=False, raw=None, path=None):
        self.text, self.bom, self.newline, self.exists, self.raw, self.path = text, bom, newline, exists, raw, path


def dominant_newline(text):
    crlf = text.count("\r\n")
    return "\r\n" if crlf > text.count("\n") - crlf else "\n"


def _decode(raw, path, preserve_newlines=False):
    bom = raw.startswith(b"\xef\xbb\xbf")
    data = raw.decode("utf-8-sig")
    newline = dominant_newline(data)
    text = data if preserve_newlines else data.replace("\r\n", "\n")
    return Doc(text, bom, newline, True, raw, path)


def read_doc(path, *, preserve_newlines=False):
    """Read a target through symlinks (the real file is what gets replaced later).
    A missing file gives an empty Doc: fine for targets, never use it for the source (see read_file)."""
    path = os.path.realpath(path)
    try:
        with open(path, "rb") as f:
            raw = f.read()
    except FileNotFoundError:
        return Doc(path=path)
    return _decode(raw, path, preserve_newlines)


def read_file(real, limit=MAX_SOURCE):
    """Open `real` once and read at most limit+1 bytes. Missing file or over the limit is an error,
    never an empty stand-in."""
    try:
        with open(real, "rb") as f:
            raw = f.read(limit + 1)
    except (FileNotFoundError, NotADirectoryError, IsADirectoryError):
        raise FileNotFoundError(f"source {real} not found; nothing was changed") from None
    if len(raw) > limit:
        raise ValueError(f"{real} is over the {limit // 1048576} MiB limit")
    return _decode(raw, real)


def source_real(cfg):
    """The resolved source path, computed once and used for read, sha and write."""
    return os.path.realpath(source_path(cfg))


def read_source(cfg, limit=MAX_SOURCE):
    return read_file(source_real(cfg), limit)


def _current_bytes(path):
    try:
        with open(path, "rb") as f:
            return f.read()
    except FileNotFoundError:
        return None


def write_doc(path, text, like=None, check=False, limit=None, *, source_style=False):
    """Atomically replace `path` (symlinks are followed), preserving the BOM of `like`.
    Keep the supplied newlines unless source_style=True, which applies the source's dominant style.
    With check=True, `like` must come from read_doc/read_file and the
    file is re-read right before EVERY replace attempt; ChangedError if it changed in between.
    `limit` caps the final byte size (after BOM/CRLF). This narrows the race window; a program that
    ignores our lock can still win the last milliseconds."""
    like = like or Doc()
    if source_style:
        text = text.replace("\r\n", "\n").replace("\n", like.newline)
    raw = (b"\xef\xbb\xbf" if like.bom else b"") + text.encode("utf-8")
    if limit is not None and len(raw) > limit:
        raise ValueError(f"result would be {len(raw) / 1048576:.1f} MiB, over the {limit // 1048576} MiB limit; not written")
    real = os.path.realpath(path)
    fd, tmp = tempfile.mkstemp(prefix=".herdr-md-", dir=os.path.dirname(real))
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(raw)
            f.flush()
            os.fsync(f.fileno())
        if os.path.exists(real):
            try:
                os.chmod(tmp, os.stat(real).st_mode & 0o7777)
            except OSError:
                pass
        _replace(tmp, real, like.raw if check else False)
    except BaseException:
        with contextlib.suppress(OSError):
            os.remove(tmp)
        raise


def _replace(tmp, real, expect=False, tries=10):
    """os.replace with the expected bytes verified right before every attempt (expect=False: no
    check). Retried briefly only for a Windows sharing/access violation (another program has the
    file open); any other PermissionError is final."""
    import time
    for n in range(tries):
        if expect is not False and _current_bytes(real) != expect:
            raise ChangedError(f"{real} changed while it was being updated")
        try:
            os.replace(tmp, real)
            return
        except PermissionError as e:
            if getattr(e, "winerror", None) not in (5, 32, 33):
                raise OSError(f"cannot replace {real}: {e}") from None
            if n == tries - 1:
                raise OSError(f"cannot replace {real}: another program has it open; try again") from None
            time.sleep(0.05 * (n + 1))


# ---- lock: held by the OS, released when the process exits ----------------------------------

@contextlib.contextmanager
def locked(name="herdr-md", timeout=15.0):
    """Exclusive lock on a fixed file next to the scripts. The OS drops it if the holder dies,
    so there is no stale-lock cleanup that could steal a live lock."""
    import time
    path = os.path.join(ROOT, f".{name}.lock")
    f = open(path, "a+b")
    try:
        deadline = time.monotonic() + timeout
        while True:
            try:
                _try_lock(f)
                break
            except OSError:
                if time.monotonic() > deadline:
                    raise TimeoutError(f"{path} is locked by another process")
                time.sleep(0.05)
        yield
    finally:
        with contextlib.suppress(OSError):
            _unlock(f)
        f.close()


if os.name == "nt":
    import msvcrt

    def _try_lock(f):
        f.seek(0)
        msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)

    def _unlock(f):
        f.seek(0)
        msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
else:
    import fcntl

    def _try_lock(f):
        fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)

    def _unlock(f):
        fcntl.flock(f.fileno(), fcntl.LOCK_UN)


def stdout_utf8():
    import sys
    with contextlib.suppress(Exception):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
