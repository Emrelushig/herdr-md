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


def config():
    """Config with defaults. Raises ValueError with a readable message on a broken config.json."""
    cfg = dict(DEFAULTS)
    if os.path.exists(CONFIG):
        try:
            with open(CONFIG, encoding="utf-8-sig") as f:  # tolerate a BOM (PowerShell 5.1)
                cfg.update(json.load(f))
        except json.JSONDecodeError as e:
            raise ValueError(f"config.json is not valid JSON: {e}") from e
    return cfg


def source_path(cfg=None):
    return expand((cfg or config())["source"])


def sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# ---- text files: keep BOM and newline style -------------------------------------------------

class Doc:
    """Text of a file plus how it was stored (BOM, newline), so a rewrite keeps the format."""

    def __init__(self, text="", bom=False, newline="\n", exists=False):
        self.text, self.bom, self.newline, self.exists = text, bom, newline, exists


def read_doc(path):
    if not os.path.exists(path):
        return Doc()
    raw = open(path, "rb").read()
    bom = raw.startswith(b"\xef\xbb\xbf")
    data = raw.decode("utf-8-sig")
    newline = "\r\n" if "\r\n" in data else "\n"
    return Doc(data.replace("\r\n", "\n"), bom, newline, True)


def write_doc(path, text, like=None):
    """Atomically replace `path` with `text` (LF inside), restoring the BOM/newline style of `like`."""
    like = like or Doc()
    data = text.replace("\r\n", "\n")
    if like.newline == "\r\n":
        data = data.replace("\n", "\r\n")
    raw = (b"\xef\xbb\xbf" if like.bom else b"") + data.encode("utf-8")
    folder = os.path.dirname(os.path.abspath(path))
    fd, tmp = tempfile.mkstemp(prefix=".herdr-md-", dir=folder)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(raw)
            f.flush()
            os.fsync(f.fileno())
        if os.path.exists(path):
            try:
                os.chmod(tmp, os.stat(path).st_mode & 0o7777)
            except OSError:
                pass
        os.replace(tmp, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.remove(tmp)
        raise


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
