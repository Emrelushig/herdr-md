import json, os, sys, time
sys.path.insert(0, sys.argv[1])
import common, sync
time.sleep = lambda s: None
mode, path = sys.argv[2], sys.argv[3]
res = {}
if mode == "b4":
    orig = common._current_bytes
    state = {"n": 0, "always": False}
    def cb(p):
        state["n"] += 1
        if state["always"] or state["n"] == 1:
            with open(p, "ab") as f:
                f.write(b"EXTERNAL-EDIT\n")
        return orig(p)
    common._current_bytes = cb
    res["changed"] = sync.write_target(path, "BODY1")
    res["text"] = open(path, encoding="utf-8").read()
    res["calls"] = state["n"]
    state["always"] = True
    open(path, "w").write("fresh\n")
    try:
        sync.write_target(path, "BODY2")
        res["err"] = None
    except OSError as e:
        res["err"] = str(e)
    res["after"] = open(path, encoding="utf-8").read()
else:
    real = os.replace
    st = {"n": 0, "fail": 2}
    def rep(a, b):
        st["n"] += 1
        if st["n"] <= st["fail"]:
            error = PermissionError(13, "in use")
            error.winerror = 32
            raise error
        return real(a, b)
    os.replace = rep
    common.write_doc(path, "hello\n")
    res["ok_calls"] = st["n"]
    res["text"] = open(path, encoding="utf-8").read()
    st["n"] = 0; st["fail"] = 99
    try:
        common.write_doc(path, "never\n")
        res["err"] = None
    except OSError as e:
        res["err"] = str(e)
    res["tmp_left"] = [f for f in os.listdir(os.path.dirname(path)) if f.startswith(".herdr-md-")]
    res["text2"] = open(path, encoding="utf-8").read()
print(json.dumps(res))
