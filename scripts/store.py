"""Read/save herdr.md for the Herdr panel, under the same lock as log.py and sync.py.

    python store.py read                     -> {"text", "sha", "path"}
    python store.py save DRAFT EXPECTED_SHA  -> {"saved": true, "sha", "checked", "changed", "errors"}
                                                or {"conflict": true, "sha"} (exit 3) when the file
                                                changed since EXPECTED_SHA was read; nothing is written.
The draft is a UTF-8 file the panel writes first (Herdr can't pass large text as an argument).
"""
import json
import sys

import sync
from common import config, locked, read_doc, sha, source_path, stdout_utf8, write_doc


def out(obj, code=0):
    print(json.dumps(obj, ensure_ascii=False))
    return code


def main():
    stdout_utf8()
    args = sys.argv[1:]
    try:
        cfg = config()
        source = source_path(cfg)
        if args[:1] == ["read"]:
            doc = read_doc(source)
            if not doc.exists:
                return out({"error": f"{source} not found"}, 2)
            return out({"text": doc.text, "sha": sha(doc.text), "path": source})
        if args[:1] == ["save"] and len(args) == 3:
            draft = read_doc(args[1])
            if not draft.exists:
                return out({"error": f"draft {args[1]} not found"}, 2)
            with locked():
                cur = read_doc(source)
                if sha(cur.text) != args[2]:
                    return out({"conflict": True, "sha": sha(cur.text)}, 3)
                write_doc(source, draft.text, like=cur)
                checked, changed, errors = sync.run(cfg)
            return out({"saved": True, "sha": sha(draft.text), "checked": checked, "changed": changed, "errors": errors})
        return out({"error": "usage: store.py read | store.py save DRAFT EXPECTED_SHA"}, 2)
    except Exception as e:
        return out({"error": str(e)}, 1)


if __name__ == "__main__":
    sys.exit(main())
