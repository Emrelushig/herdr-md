"""herdr.md regression tests using an isolated temporary home."""
import atexit
import concurrent.futures as cf
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BASE = tempfile.mkdtemp(prefix="herdr-md-test-")
atexit.register(shutil.rmtree, BASE)
TEST_HOME = os.path.join(BASE, "home dir")  # Exercise paths with spaces.
APP = os.path.join(BASE, "app")
for d in [".codex", ".gemini", ".claude", "agents/codex-1", "agents/codex-2"]:
    os.makedirs(os.path.join(TEST_HOME, d))
ENV = dict(os.environ, HOME=TEST_HOME, USERPROFILE=TEST_HOME, HERDR_APP_HOME=APP, PYTHONUTF8="1")
ENV.pop("HERDR_AGENT", None)
ok = fail = 0


def check(name, cond, extra=""):
    global ok, fail
    cond = bool(cond)
    print(("OK   " if cond else "FAIL ") + name + (f"  [{extra}]" if extra and not cond else ""))
    ok += cond; fail += (not cond)


def run(args, **kw):
    return subprocess.run(args, env={**ENV, **kw.pop("env", {})}, capture_output=True, text=True, encoding="utf-8", **kw)


S = os.path.join(TEST_HOME, ".herdr-md")
# Pre-existing user content with a BOM and CRLF.
open(os.path.join(TEST_HOME, ".gemini", "GEMINI.md"), "wb").write(b"\xef\xbb\xbfmy rule 1\r\nmy rule 2\r\n")
open(os.path.join(TEST_HOME, ".codex", "AGENTS.md"), "w", encoding="utf-8").write("keep me\n")

# Git Bash's mkdir can use relative paths without accessing parent directories of the temp root.
shell_env = {"HOME": os.path.basename(TEST_HOME), "HERDR_APP_HOME": os.path.basename(APP)} if os.name == "nt" else {}
r = run(["sh", os.path.join(REPO, "install.sh")], cwd=BASE, env=shell_env)
check("install.sh succeeded", r.returncode == 0, r.stderr + r.stdout)
check("All scripts were copied", all(os.path.exists(os.path.join(S, f)) for f in ["common.py", "sync.py", "store.py", "log.py", "herdr.md", "config.json"]))
check("The mod was copied", os.path.exists(os.path.join(APP, "mods", "herdr-md", "main.js")))

g = open(os.path.join(TEST_HOME, ".gemini", "GEMINI.md"), "rb").read()
check("GEMINI.md retained its BOM", g.startswith(b"\xef\xbb\xbf<!-- HERDR-CONTEXT:BEGIN") and g.count(b"\xef\xbb\xbf") == 1)
check("GEMINI.md retained CRLF", b"\r\n" in g and b"\n" not in g.replace(b"\r\n", b""))
check("GEMINI.md retained the user rules", b"my rule 1\r\nmy rule 2" in g)
c = open(os.path.join(TEST_HOME, ".codex", "AGENTS.md"), encoding="utf-8").read()
check("AGENTS.md contains one block and the user content", c.count("HERDR-CONTEXT:BEGIN") == 1 and "keep me" in c)
cl = open(os.path.join(TEST_HOME, ".claude", "CLAUDE.md"), encoding="utf-8").read()
check("CLAUDE.md uses a home-relative import", "@~/.herdr-md/herdr.md" in cl and "HERDR-CONTEXT:BEGIN" in cl, cl)

# Glob matches account folders without target files.
cfg = json.load(open(os.path.join(S, "config.json"), encoding="utf-8"))
cfg["targets"].append("~/agents/codex-*/AGENTS.md")
open(os.path.join(S, "config.json"), "w", encoding="utf-8-sig").write(json.dumps(cfg))  # Include a BOM.
r = run([sys.executable, os.path.join(S, "sync.py")])
check("Read config.json with a BOM", r.returncode == 0, r.stderr)
check("Glob found folders without target files", all(os.path.exists(os.path.join(TEST_HOME, "agents", d, "AGENTS.md")) for d in ["codex-1", "codex-2"]))
r2 = run([sys.executable, os.path.join(S, "sync.py")])
check("Second sync made no changes", "0 updated" in r2.stdout, r2.stdout)

# Malformed markers leave that target alone and allow other targets to update.
bad = os.path.join(TEST_HOME, ".codex", "AGENTS.md")
open(bad, "w", encoding="utf-8").write("<!-- HERDR-CONTEXT:BEGIN x -->\nold\nmy precious rule\n")
open(os.path.join(S, "herdr.md"), "a", encoding="utf-8").write("\nNEWLINE-1\n")
r = run([sys.executable, os.path.join(S, "sync.py")])
check("Malformed marker returned exit code 1", r.returncode == 1, r.stdout + r.stderr)
check("Malformed target stayed unchanged", open(bad, encoding="utf-8").read() == "<!-- HERDR-CONTEXT:BEGIN x -->\nold\nmy precious rule\n")
check("Other targets still updated", "NEWLINE-1" in open(os.path.join(TEST_HOME, ".gemini", "GEMINI.md"), encoding="utf-8-sig").read())
open(bad, "w", encoding="utf-8").write("keep me\n")
run([sys.executable, os.path.join(S, "sync.py")])

# log.py
r = run([sys.executable, os.path.join(S, "log.py"), "note", "x"])
check("Log requires an agent name", r.returncode != 0 and "HERDR_AGENT" in (r.stderr + r.stdout))
r = run([sys.executable, os.path.join(S, "log.py"), "start", "task A — src/"], env={"HERDR_AGENT": "codex"})
r = run([sys.executable, os.path.join(S, "log.py"), "--agent", "claude", "start", "task B"])
r = run([sys.executable, os.path.join(S, "log.py"), "--agent", "claude", "done", "ok"])
src = open(os.path.join(S, "herdr.md"), encoding="utf-8").read()
check("Log preserved another agent's active work", "· codex · task A" in src and "· claude · task B" not in src.split("## Shared log")[0])
check("Log recorded the completed task", "· claude · done: task B → ok" in src)

# Concurrent writes: all 30 notes must survive the 10 syncs.
def note(i):
    return run([sys.executable, os.path.join(S, "log.py"), "--agent", f"a{i}", "note", f"n{i}"]).returncode
def syn(_):
    return run([sys.executable, os.path.join(S, "sync.py")]).returncode
with cf.ThreadPoolExecutor(12) as ex:
    codes = list(ex.map(note, range(30))) + list(ex.map(syn, range(10)))
src = open(os.path.join(S, "herdr.md"), encoding="utf-8").read()
check("Concurrent commands succeeded", all(c == 0 for c in codes), codes)
check("All 30 concurrent notes survived", all(f"· a{i} · n{i}" in src for i in range(30)))

# store.py read, save and conflicts.
d = json.loads(run([sys.executable, os.path.join(S, "store.py"), "read"]).stdout)
STORE = os.path.join(S, "store.py")
SRC = os.path.join(S, "herdr.md")
PY = sys.executable
_n = [0]


def mkdraft(text):
    _n[0] += 1
    os.makedirs(os.path.join(APP, "data"), exist_ok=True)
    p = os.path.join(APP, "data", f"herdr-md-draft-t{_n[0]}.md")  # a Herdr app home: has mods/herdr-md
    open(p, "w", encoding="utf-8", newline="").write(text)
    return p


def save(text, path, sha_):
    p = mkdraft(text)
    r = run([PY, STORE, "save", p, path, sha_])
    return r, p


draft = mkdraft(d["text"] + "\nPANEL-EDIT\n")
run([sys.executable, os.path.join(S, "log.py"), "--agent", "z", "note", "agent wrote meanwhile"])
r = run([sys.executable, os.path.join(S, "store.py"), "save", draft, d["path"], d["sha"]])
check("Store rejected a stale save (exit 3)", r.returncode == 3 and json.loads(r.stdout).get("conflict"), r.stdout)
check("B2: Conflict removed the accepted draft", not os.path.exists(draft))
src = open(os.path.join(S, "herdr.md"), encoding="utf-8").read()
check("Store preserved the intervening agent note", "agent wrote meanwhile" in src and "PANEL-EDIT" not in src)
d = json.loads(run([sys.executable, os.path.join(S, "store.py"), "read"]).stdout)
draft = mkdraft(d["text"] + "\nPANEL-EDIT\n")
r = run([sys.executable, os.path.join(S, "store.py"), "save", draft, d["path"], d["sha"]])
check("B2: Successful save removed the draft", not os.path.exists(draft))
j = json.loads(r.stdout)
check("Store saved the current version without running sync", r.returncode == 0 and j.get("saved") and "checked" not in j and j.get("path"), r.stdout)
check("Item 8: Save left the copy untouched", "PANEL-EDIT" not in open(os.path.join(TEST_HOME, ".codex", "AGENTS.md"), encoding="utf-8").read())
r = run([sys.executable, os.path.join(S, "sync.py")])
check("Item 8: A separate sync updated the copy", r.returncode == 0 and "PANEL-EDIT" in open(os.path.join(TEST_HOME, ".codex", "AGENTS.md"), encoding="utf-8").read(), r.stderr)

# Regression checks.
SYNC = os.path.join(S, "sync.py")
CFG = os.path.join(S, "config.json")
TARGETS = [os.path.join(TEST_HOME, p) for p in [".codex/AGENTS.md", ".gemini/GEMINI.md", "agents/codex-1/AGENTS.md",
                                           "agents/codex-2/AGENTS.md", ".claude/CLAUDE.md"]]


def snap():
    return {p: open(p, "rb").read() for p in TARGETS}


def rd(p):
    return open(p, "rb").read()


def sha_(t):
    return hashlib.sha256(t.encode("utf-8")).hexdigest()


def sync_run():
    return run([PY, SYNC])


good_src = rd(SRC)
good_cfg = rd(CFG)

# B1: a missing source fails without touching targets.
before = snap()
os.rename(SRC, SRC + ".bak")
r = sync_run()
check("B1: Sync reported a missing source", r.returncode != 0 and "not found" in r.stderr, r.stderr)
check("B1: Targets stayed unchanged with a missing source", snap() == before)
r = run([PY, STORE, "read"])
check("B1: Store read reported a missing source", r.returncode != 0 and "error" in json.loads(r.stdout), r.stdout)
# B3: a missing source must not match the hash of an empty file.
r, p = save("new text\n", SRC, sha_(""))
check("B3: Save did not treat a missing source as empty", r.returncode == 2 and not os.path.exists(SRC), r.stdout)
os.rename(SRC + ".bak", SRC)

# B3/B2: wrong path and stale version conflicts.
d = json.loads(run([PY, STORE, "read"]).stdout)
r, p = save("OTHER PATH\n", os.path.join(BASE, "other.md"), d["sha"])
check("B3: A different source path caused a conflict without writing", r.returncode == 3 and rd(SRC) == good_src and not os.path.exists(p), r.stdout)
rA, pA = save(d["text"] + "\nPANEL-A\n", d["path"], d["sha"])
rB, pB = save(d["text"] + "\nPANEL-B\n", d["path"], d["sha"])
s_now = rd(SRC).decode("utf-8")
check("B2: The first panel saved and the stale panel conflicted without writing",
      rA.returncode == 0 and rB.returncode == 3 and "PANEL-A" in s_now and "PANEL-B" not in s_now, rA.stdout + rB.stdout)
check("B2: Both accepted drafts were removed", not os.path.exists(pA) and not os.path.exists(pB))
good_src = rd(SRC)

# B5: only markers outside code fences count.
t1 = TARGETS[2]
open(t1, "w", encoding="utf-8", newline="").write("```\n<!-- HERDR-CONTEXT:END -->\n<!-- HERDR-CONTEXT:BEGIN -->\n```\nuser\n")
r = sync_run()
c1 = rd(t1).decode("utf-8")
check("B5: Sync inserted a block and preserved fenced marker examples", r.returncode == 0 and c1.startswith("<!-- HERDR-CONTEXT:BEGIN") and "```\n<!-- HERDR-CONTEXT:END -->" in c1 and c1.endswith("user\n"), r.stderr + c1[:200])
b1 = rd(t1)
sync_run()
check("B5: Second sync left the same bytes", rd(t1) == b1)
open(t1, "w", encoding="utf-8", newline="").write("<!-- HERDR-CONTEXT:BEGIN some text -->\nx\n")
r = sync_run()
check("B5: A BEGIN prefix alone was rejected", r.returncode == 1 and rd(t1) == b"<!-- HERDR-CONTEXT:BEGIN some text -->\nx\n", r.stderr)
open(t1, "w", encoding="utf-8", newline="").write("keep\n")
sync_run()
# A source with a marker or open fence must leave every target unchanged.
before = snap()
open(SRC, "wb").write(good_src + b"\n<!-- HERDR-CONTEXT:END -->\n")
r = sync_run()
check("B5: A source marker was rejected and targets stayed unchanged", r.returncode != 0 and "marker" in r.stderr and snap() == before, r.stderr)
open(SRC, "wb").write(good_src + b"\n```\nunclosed\n")
r = sync_run()
check("B5: An open source fence was rejected and targets stayed unchanged", r.returncode != 0 and "fence" in r.stderr and snap() == before, r.stderr)
open(SRC, "wb").write(good_src)

# B6: preserve a symlink while updating its target.
real_dir = os.path.join(TEST_HOME, "real"); os.makedirs(real_dir)
real_f = os.path.join(real_dir, "AGENTS.real.md")
link = TARGETS[3]
os.remove(link)
open(real_f, "w", encoding="utf-8").write("linked user text\n")
try:
    os.symlink(real_f, link)
    can_link = True
except (OSError, NotImplementedError):
    can_link = False
    open(link, "w", encoding="utf-8").write("keep\n")
    print("SKIP B6 (could not create a symlink)")
if can_link:
    run([PY, os.path.join(S, "log.py"), "--agent", "q", "note", "for symlink test"])
    r = sync_run()
    check("B6: Sync kept the symlink and updated the real file",
          r.returncode == 0 and os.path.islink(link) and b"for symlink test" in rd(real_f) and b"linked user text" in rd(real_f), r.stderr)
    os.remove(link)
    open(link, "w", encoding="utf-8").write("keep\n")
    sync_run()
good_src = rd(SRC)

# B4/B7: use a separate process for injected failures.
drv = os.path.join(REPO, "tests", "write_driver.py")

tp = os.path.join(BASE, "b4.md")
open(tp, "w", encoding="utf-8", newline="").write("user text\n")
r = run([PY, "-I", drv, S, "b4", tp])
try:
    j = json.loads(r.stdout)
except Exception:
    j = {}
check("B4: Sync merged an intervening external edit",
      j.get("changed") is True and "EXTERNAL-EDIT" in j.get("text", "") and "user text" in j.get("text", "") and "BODY1" in j.get("text", "") and j.get("calls") == 2, r.stdout + r.stderr)
check("B4: A second external change skipped the target with an error",
      j.get("err") and "changed by another program" in j["err"] and "BODY2" not in j.get("after", "BODY2"), r.stdout + r.stderr)
tp7 = os.path.join(BASE, "b7.md")
r = run([PY, "-I", drv, S, "b7", tp7])
try:
    j = json.loads(r.stdout)
except Exception:
    j = {}
check("B7: Two sharing violations were retried successfully", j.get("ok_calls") == 3 and j.get("text") == "hello\n", r.stdout + r.stderr)
check("B7: Repeated sharing violations reported the target and cleaned up the temp file",
      j.get("err") and "b7.md" in j["err"] and j.get("tmp_left") == [] and j.get("text2") == "hello\n", r.stdout + r.stderr)

# B8: reject invalid config before writing any files.
before = snap()
for bad_cfg in ({"log_keep": -1}, {"log_keep": "15"}, {"targets": "~/.codex/AGENTS.md"}, {"source": 5}):
    c = json.loads(good_cfg.decode("utf-8-sig")); c.update(bad_cfg)
    open(CFG, "w", encoding="utf-8").write(json.dumps(c))
    r1 = sync_run()
    dr = mkdraft("SHOULD NOT BE WRITTEN\n")
    r2 = run([PY, STORE, "save", dr, SRC, sha_(good_src.decode("utf-8").replace("\r\n", "\n"))])
    check(f"B8: Invalid {list(bad_cfg)[0]} config was rejected without writing",
          r1.returncode != 0 and r2.returncode != 0 and snap() == before and rd(SRC) == good_src and os.path.exists(dr), r1.stderr + r2.stdout)
    os.remove(dr)  # Invalid config left the draft intact.
open(CFG, "wb").write(good_cfg)
# log_keep=0 omits every log entry from copies.
c = json.loads(good_cfg.decode("utf-8-sig")); c["log_keep"] = 0
open(CFG, "w", encoding="utf-8").write(json.dumps(c))
r = sync_run()
cx = rd(TARGETS[0]).decode("utf-8")
log_lines = cx.split("## Shared log")[1].split("<!-- HERDR-CONTEXT:END")[0].splitlines()
check("B8: log_keep=0 omitted all log entries from the copy",
      r.returncode == 0 and not any(line.startswith("- ") and not line.startswith("- … ") for line in log_lines),
      r.stderr)
open(CFG, "wb").write(good_cfg)
sync_run()
# Item 2: reject drafts that sync would refuse before writing the source.
d = json.loads(run([PY, STORE, "read"]).stdout)
r, p = save(d["text"] + "\n<!-- HERDR-CONTEXT:END -->\n", d["path"], d["sha"])
check("Item 2: A draft with a marker was rejected and removed, preserving the source",
      r.returncode == 2 and "marker" in r.stdout and rd(SRC) == good_src and not os.path.exists(p), r.stdout)
r, p = save(d["text"] + "\n```\nopen\n", d["path"], d["sha"])
check("Item 2: A draft with an open fence was rejected", r.returncode == 2 and "fence" in r.stdout and rd(SRC) == good_src, r.stdout)
r, p = save(d["text"] + "\nok line\n", d["path"], d["sha"])
j = json.loads(r.stdout)
check("B8: A valid draft was saved and returned its new hash", r.returncode == 0 and j.get("saved"), r.stdout)
r, p = save(d["text"] + "\nok line 2\n", d["path"], j["sha"])
check("B8: The next save accepted the new hash", r.returncode == 0 and json.loads(r.stdout).get("saved"), r.stdout)
good_src = rd(SRC)
sync_run()

# B11: sources and drafts over 2 MiB.
open(SRC, "wb").write(b"x" * (5 * 1048576))
r = run([PY, STORE, "read"])
check("B11: Store reported an oversized source", r.returncode != 0 and "MiB" in r.stdout, r.stdout)
r = sync_run()
check("B11: Sync refused an oversized source", r.returncode != 0 and "MiB" in r.stderr, r.stderr)
open(SRC, "wb").write(good_src)
r, p = save("y" * (5 * 1048576), SRC, sha_(good_src.decode("utf-8").replace("\r\n", "\n")))
check("B11: Save refused an oversized draft and preserved the source", r.returncode != 0 and "MiB" in r.stdout and rd(SRC) == good_src and not os.path.exists(p), r.stdout)

# Exercise each dominant style with the same mixture of line endings and blank lines.
BOM = b"\xef\xbb\xbf"
BEGIN = b"<!-- HERDR-CONTEXT:BEGIN (generated; edit herdr.md instead) -->"
END = b"<!-- HERDR-CONTEXT:END -->"
t1 = TARGETS[2]
for nl, original in (
    (b"\n", b"\n\r\n\nrule\r\nlast rule\n\n"),
    (b"\r\n", b"\r\n\n\r\nrule\nlast rule\r\n\r\n"),
):
    open(t1, "wb").write(BOM + original)
    r = sync_run()
    first = rd(t1)
    block, end, after = first.partition(END)
    label = "CRLF" if nl == b"\r\n" else "LF"
    check(f"P16 ({label}): first sync kept the BOM and every original byte",
          r.returncode == 0 and block.startswith(BOM + BEGIN + nl) and end == END
          and after == nl * 2 + original and block.count(b"\n") == block.count(nl)
          and (nl != b"\n" or b"\r\n" not in block), r.stderr)
    r = sync_run()
    check(f"P16 ({label}): re-sync was a no-op",
          r.returncode == 0 and "0 updated" in r.stdout and rd(t1) == first, r.stderr)

    # Move the block below a mixed-newline prefix to check both splice boundaries.
    prefix = BOM + b"\r\n\nPersonal heading\r\n\n"
    before_retry = prefix + first[len(BOM):]
    open(t1, "wb").write(before_retry)
    open(SRC, "wb").write(good_src + b"\n" + END + b"\n")
    r = sync_run()
    check(f"P16 ({label}): failed sync left the target byte-for-byte unchanged",
          r.returncode == 1 and "marker" in r.stderr and rd(t1) == before_retry, r.stderr)
    open(SRC, "wb").write(good_src + b"\nP16 retry body\n")
    r = sync_run()
    retried = rd(t1)
    block, end, after = retried.partition(END)
    check(f"P16 ({label}): retry updated the block and kept both sides byte-for-byte",
          r.returncode == 0 and block.startswith(prefix + BEGIN + nl) and end == END
          and b"P16 retry body" + nl in block and after == nl * 2 + original, r.stderr)
    r = sync_run()
    check(f"P16 ({label}): re-sync after retry was a no-op",
          r.returncode == 0 and "0 updated" in r.stdout and rd(t1) == retried, r.stderr)
    open(SRC, "wb").write(good_src)
    sync_run()

# Round 3 regression checks.
drv2 = os.path.join(REPO, "tests", "sync_driver.py")

def drive(*a):
    r_ = run([PY, "-I", drv2, S, *a])
    try:
        return json.loads(r_.stdout), r_
    except Exception:
        return {}, r_


def check_windows_sharing():
    ready = os.path.join(BASE, "replace-retrying")
    resume = os.path.join(BASE, "replace-resume")
    path = TARGETS[2]
    original = b"\r\n\nPersonal rule\r\n\r\n"
    appended = b"User edit during retry\r\n"
    open(path, "wb").write(BOM + original)
    # A normal Python handle allows reads but blocks replacement on Windows.
    with open(path, "r+b") as held:
        with subprocess.Popen([PY, "-I", drv2, S, "windows-sharing", path, ready, resume],
                              env=ENV, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              text=True, encoding="utf-8") as child:
            deadline = time.monotonic() + 10
            try:
                while not os.path.exists(ready) and child.poll() is None and time.monotonic() < deadline:
                    time.sleep(0.01)
                retrying = os.path.exists(ready)
                if retrying:
                    held.seek(0, os.SEEK_END)
                    held.write(appended)
                held.close()
                open(resume, "wb").close()
                stdout, stderr = child.communicate(timeout=10)
            finally:
                if child.poll() is None:
                    child.kill()
                    child.communicate()

    actual = rd(path)
    merged = child.returncode == 0 and actual.startswith(BOM + BEGIN) and actual.endswith(original + appended)
    skipped = (child.returncode == 1 and os.path.basename(path) in stderr
               and actual == BOM + original + appended)
    check("Windows: A real sharing violation triggered a retry", retrying, stdout + stderr)
    check("Windows: User bytes appended between retries survived", retrying and (merged or skipped), stdout + stderr)


if os.name == "nt":
    check_windows_sharing()
else:
    print("SKIP Windows sharing violation (Windows only)")


# Item 3: preserve edits made between replacement attempts.
j, r = drive("b3", os.path.join(BASE, "b3.md"))
check("Item 3: Sync rechecked bytes before retrying and preserved the external edit",
      j.get("err") == "changed" and j.get("text") == "orig\nEXTERNAL\n" and j.get("calls") == 1, r.stdout + r.stderr)
check("Item 3: A non-sharing permission error failed immediately and cleaned up",
      j.get("calls2") == 1 and j.get("err2") and j.get("tmp_left") == [], r.stdout + r.stderr)

# Item 1: marker rules exercised directly in a subprocess.
j, r = drive("splice")
check("Item 1: An open fence hiding a marker was refused", j.get("open_hidden") == "refused", r.stdout + r.stderr)
check("Item 1: An indented END did not match the BEGIN", j.get("indented_end") == "refused", r.stdout + r.stderr)
check("Item 1: An inexact BEGIN was refused", j.get("inexact_begin") == "refused", r.stdout)
check("Item 1: Duplicate and reversed marker pairs were refused", j.get("two_pairs") == "refused" and j.get("end_first") == "refused", r.stdout)
check("Item 1: A backtick in the info string prevented a fence from opening",
      j.get("info_backtick") == [["begin", "end"], True], r.stdout)
check("Item 1: END markers inside tilde and nested fence examples were ignored",
      j.get("tilde") == [["begin", "end"], True] and j.get("nested") == ["begin", "end"], r.stdout)
check("Item 1: An indented marker was preserved as plain text", j.get("indented_text") == [["begin", "end"], True], r.stdout)
# Item 1: an indented example cannot substitute for a missing END.
t1 = TARGETS[2]
cli = rd(t1).decode("utf-8")
bad_t = ("<!-- HERDR-CONTEXT:BEGIN (generated; edit herdr.md instead) -->\nold\nmy personal rule\n\n- example\n\n"
         "    ```\n    <!-- HERDR-CONTEXT:END -->\n    ```\n")
open(t1, "w", encoding="utf-8", newline="").write(bad_t)
r = sync_run()
check("Item 1: With END missing, the indented example and personal rule stayed intact",
      r.returncode == 1 and rd(t1).decode("utf-8") == bad_t, r.stderr)
open(t1, "w", encoding="utf-8", newline="").write("user\n    <!-- HERDR-CONTEXT:END -->\n")
r = sync_run()
check("Item 1: Sync added a block and preserved an indented marker", r.returncode == 0 and b"    <!-- HERDR-CONTEXT:END -->\n" in rd(t1) and rd(t1).startswith(b"<!-- HERDR-CONTEXT:BEGIN"), r.stderr)
open(t1, "w", encoding="utf-8", newline="").write("keep\n")
sync_run()

# Item 4: a target that resolves to the source is rejected before writes.
before, src_before = snap(), rd(SRC)
for key, val in (("targets", good_cfg and json.loads(good_cfg.decode("utf-8-sig"))["targets"] + ["~/.herdr-md/herdr.md"]),
                 ("claude_import", "~/.herdr-md/herdr.md")):
    c = json.loads(good_cfg.decode("utf-8-sig")); c[key] = val
    open(CFG, "w", encoding="utf-8").write(json.dumps(c))
    r = sync_run()
    check(f"Item 4: Refused {key} pointing to the source before writing",
          r.returncode == 1 and "source" in r.stderr and snap() == before and rd(SRC) == src_before, r.stderr)
open(CFG, "wb").write(good_cfg)

# Item 5: the source disappearing during read must leave targets unchanged.
d = json.loads(run([PY, STORE, "read"]).stdout)
before = snap()
dv = mkdraft(d["text"] + "\nVANISH\n")
j, r = drive("vanish", dv, d["sha"])
check("Item 5: Sync reported a vanished source without writing",
      j.get("sync") == "notfound" and j.get("src_after_sync") is False and snap() == before, r.stdout + r.stderr)
check("Item 5: Save reported a vanished source without recreating it",
      j.get("save_code") == 2 and "not found" in j.get("save_out", "") and j.get("src_after_save") is False and not os.path.exists(dv), r.stdout + r.stderr)
check("Item 5: The test restored the unchanged source", sha_(rd(SRC).decode("utf-8").replace("\r\n", "\n")) == d["sha"])

# Item 6: source, final file and JSON reply size limits.
MiB = 1048576
open(SRC, "wb").write(b'"' * (2 * MiB - 100))
r = run([PY, STORE, "read"])
check("Item 6: A source under 2 MiB fits in a roughly 4 MiB JSON reply", r.returncode == 0 and len(r.stdout) > 3 * MiB, str(len(r.stdout)))
open(SRC, "wb").write(b'"' * (2 * MiB + 1))
r = run([PY, STORE, "read"])
check("Item 6: A 2 MiB + 1 byte source was rejected", r.returncode != 0 and "2 MiB" in r.stdout, r.stdout[:200])
open(SRC, "wb").write(b"\x01" * (2 * MiB - 100))
r = run([PY, STORE, "read"])
check("Item 6: A source with a JSON reply over 7 MiB was refused", r.returncode != 0 and "too large for the panel" in r.stdout, r.stdout[:200])
open(SRC, "wb").write(b"x\r\n" * 10)
r, p = save("a\n" * (3 * MiB // 4), SRC, sha_("x\n" * 10))
check("Item 6: Save rejected a result exceeding 2 MiB after CRLF conversion", r.returncode == 2 and "2 MiB" in r.stdout and rd(SRC) == b"x\r\n" * 10, r.stdout[:200])
open(SRC, "wb").write(good_src)

# Item 7: reject and retain drafts with an invalid directory, name or symlink.
os.makedirs(os.path.join(BASE, "fake", "data"), exist_ok=True)
d = json.loads(run([PY, STORE, "read"]).stdout)
bad_drafts = {
    "outside data": os.path.join(BASE, "herdr-md-draft-zz1.md"),
    "data without mods/herdr-md": os.path.join(BASE, "fake", "data", "herdr-md-draft-zz2.md"),
    "wrong name": os.path.join(APP, "data", "backup.md"),
}
for label, pth in bad_drafts.items():
    open(pth, "w", encoding="utf-8").write(d["text"] + "\nEVIL\n")
    r = run([PY, STORE, "save", pth, d["path"], d["sha"]])
    check(f"Item 7: Invalid draft ({label}) and source were preserved",
          r.returncode == 2 and "draft refused" in r.stdout and os.path.exists(pth) and rd(SRC) == good_src, r.stdout)
lnk_t = os.path.join(BASE, "linked.md")
open(lnk_t, "w", encoding="utf-8").write(d["text"] + "\nEVIL\n")
lnk = os.path.join(APP, "data", "herdr-md-draft-lnk1.md")
try:
    os.symlink(lnk_t, lnk)
    r = run([PY, STORE, "save", lnk, d["path"], d["sha"]])
    check("Item 7: A symlink draft was refused and the linked file survived", r.returncode == 2 and os.path.exists(lnk_t) and rd(SRC) == good_src, r.stdout)
    os.remove(lnk)
except (OSError, NotImplementedError):
    print("SKIP item 7 (could not create a symlink)")

# The old Claude pair is user content until the user removes it.
cl_path = TARGETS[4]
cl0 = rd(cl_path)
for import_line in (b"@~/old-setup/herdr.md", b"@~/.herdr-md/herdr.md", b"@~/other/team.md"):
    personal = b"\n# Herdr shared context (shared with every agent)\r\n" + import_line + b"\n\nuser note\r\n"
    open(cl_path, "wb").write(personal)
    r = sync_run()
    actual = rd(cl_path)
    check(f"Claude preserved the unmanaged import {import_line.decode()} and user bytes",
          r.returncode == 0 and actual.startswith(BEGIN) and actual.endswith(personal)
          and actual.count(BEGIN) == 1 and b"(live import" in actual, r.stderr)
open(cl_path, "wb").write(cl0)

# Final-verification blockers.
cfg0 = open(CFG, "rb").read()
os.makedirs(os.path.join(APP, "data"), exist_ok=True)
draft_src = os.path.join(APP, "data", "herdr-md-draft-src.md")  # a custom source that looks like a draft
open(draft_src, "w", encoding="utf-8").write("# custom source\n\n## Active work\n\n## Shared log\n")
c = json.loads(cfg0.decode("utf-8-sig")); c["source"] = draft_src
open(CFG, "w", encoding="utf-8").write(json.dumps(c))
r = run([PY, STORE, "save", draft_src, draft_src, "0" * 64])
check("Blocker 1: the source passed as a draft is refused and never deleted",
      r.returncode == 2 and "source file itself" in r.stdout and os.path.exists(draft_src), r.stdout)
open(CFG, "wb").write(cfg0)

before = rd(SRC)
d = json.loads(run([PY, STORE, "read"]).stdout)
big = "\x01" * 1_400_000  # 1.4 MB on disk (< 2 MiB) but ~8.4 MB as JSON (> 7 MiB reply cap)
r, p = save(big, d["path"], d["sha"])
check("Blocker 2: text the panel couldn't read back is not saved",
      r.returncode == 2 and "read back" in r.stdout and rd(SRC) == before and not os.path.exists(p), r.stdout[-300:])

if os.name == "nt":
    installer = ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                 os.path.join(REPO, "install.ps1")]
    # B13: install under a path containing brackets.
    H3 = os.path.join(BASE, "home [3]")
    app3 = os.path.join(BASE, "app [3]")
    os.makedirs(os.path.join(H3, ".codex"))
    r = run(installer, env=dict(HOME=H3, USERPROFILE=H3, HERDR_APP_HOME=app3))
    check("B13: install.ps1 worked with brackets in the path",
          r.returncode == 0 and os.path.exists(os.path.join(H3, ".herdr-md", "store.py"))
          and os.path.exists(os.path.join(app3, "mods", "herdr-md", "main.js")), (r.stdout + r.stderr)[-400:])

    H2 = os.path.join(BASE, "home2")
    os.makedirs(os.path.join(H2, ".codex"))
    r = run(installer, env=dict(HOME=H2, USERPROFILE=H2, HERDR_APP_HOME=os.path.join(BASE, "app2")))
    check("install.ps1 succeeded in Windows PowerShell",
          r.returncode == 0 and os.path.exists(os.path.join(H2, ".herdr-md", "store.py")), (r.stdout + r.stderr)[-400:])
    check("install.ps1 found Python", "Python:" in r.stdout, r.stdout[-200:])
else:
    print("SKIP install.ps1 (Windows only)")

print(f"\n{ok} OK, {fail} FAIL")
sys.exit(bool(fail))
