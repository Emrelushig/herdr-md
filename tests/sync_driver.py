import builtins, contextlib, io, json, os, sys, time
from pathlib import Path

sys.path.insert(0, sys.argv[1])
import common, sync, store

mode = sys.argv[2]
if mode != "windows-sharing":
    time.sleep = lambda s: None
res = {}
if mode == "b3":
    path = sys.argv[3]
    open(path, "wb").write(b"orig\n")
    real = os.replace
    st = {"n": 0}
    def rep(a, b):
        st["n"] += 1
        if st["n"] == 1:
            with open(b, "ab") as f:
                f.write(b"EXTERNAL\n")
            error = PermissionError(13, "in use")
            error.winerror = 32
            raise error
        return real(a, b)
    os.replace = rep
    doc = common.read_doc(path)
    try:
        common.write_doc(path, "never\n", like=doc, check=True)
        res["err"] = None
    except common.ChangedError:
        res["err"] = "changed"
    res["text"] = open(path).read()
    res["calls"] = st["n"]
    st["n"] = 0
    def rep2(a, b):
        st["n"] += 1
        raise PermissionError(13, "denied")
    os.replace = rep2
    try:
        common.write_doc(path, "x\n")
        res["err2"] = None
    except OSError as e:
        res["err2"] = str(e)
    res["calls2"] = st["n"]
    res["tmp_left"] = [f for f in os.listdir(os.path.dirname(path)) if f.startswith(".herdr-md-")]
elif mode == "windows-sharing":
    target, ready, resume = map(Path, sys.argv[3:6])
    target = target.resolve()
    real_replace = os.replace
    real_sleep = time.sleep
    sharing_error = None

    def observe_replace(src, dst):
        global sharing_error
        try:
            return real_replace(src, dst)
        except PermissionError as exc:
            if Path(dst) == target:
                sharing_error = exc.winerror
            raise

    def wait_during_retry(delay):
        if sharing_error not in (5, 32, 33) or ready.exists():
            return real_sleep(delay)
        ready.touch()
        deadline = time.monotonic() + 10
        while not resume.exists():
            if time.monotonic() >= deadline:
                raise TimeoutError("test did not release the sharing-violation handle")
            real_sleep(0.01)

    os.replace = observe_replace
    time.sleep = wait_during_retry
    sys.exit(sync.main())
elif mode == "splice":
    B, E = sync.BEGIN, sync.END
    def refused(old):
        try:
            sync.splice(old, "body")
            return "no error"
        except sync.MarkerError:
            return "refused"
    def kinds(t):
        return [k for _, k in sync.scan(t.split("\n"))[0]]
    res["open_hidden"] = refused("```\nopen\n" + B + "\nx\n" + E + "\n")
    res["indented_end"] = refused(B + "\nold\nmy rule\n    " + E + "\n")
    res["inexact_begin"] = refused("<!-- HERDR-CONTEXT:BEGIN (whatever) -->\nx\n" + E + "\n")
    res["two_pairs"] = refused(B + "\nx\n" + E + "\n" + B + "\ny\n" + E + "\n")
    res["end_first"] = refused(E + "\nx\n" + B + "\n")
    t = sync.splice("``` a`b\n" + B + "\nx\n" + E + "\ntail\n", "body")
    res["info_backtick"] = [kinds(t), "tail" in t and "x\n" not in t]
    t = sync.splice("~~~\n" + E + "\n~~~\nuser\n", "body")
    res["tilde"] = [kinds(t), "~~~\n" + E + "\n~~~\nuser" in t]
    t = sync.splice("````\n```\n" + E + "\n```\n````\nuser\n", "body")
    res["nested"] = kinds(t)
    t = sync.splice("user\n    " + E + "\n", "body")
    res["indented_text"] = [kinds(t), "    " + E in t]
elif mode == "vanish":
    draft, shaval = sys.argv[3], sys.argv[4]
    cfg = common.config()
    src = common.source_real(cfg)
    keep = open(src, "rb").read()
    real_open = builtins.open
    def make():
        state = {"done": False}
        def op(p, *a, **k):
            if not state["done"] and isinstance(p, str) and os.path.normcase(p) == os.path.normcase(src) and a[:1] == ("rb",):
                state["done"] = True
                os.remove(src)
            return real_open(p, *a, **k)
        return op
    builtins.open = make()
    try:
        sync.run(cfg)
        res["sync"] = "no error"
    except FileNotFoundError:
        res["sync"] = "notfound"
    builtins.open = real_open
    res["src_after_sync"] = os.path.exists(src)
    with open(src, "wb") as f:
        f.write(keep)
    builtins.open = make()
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = store.save(cfg, draft, src, shaval)
    builtins.open = real_open
    res["save_code"], res["save_out"], res["src_after_save"] = code, buf.getvalue(), os.path.exists(src)
    with open(src, "wb") as f:
        f.write(keep)
print(json.dumps(res))
