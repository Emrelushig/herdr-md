"""Read/save herdr.md for the Herdr panel, under the same lock as log.py and sync.py.

    python store.py read                              -> {"text", "sha", "path"}  (path = real path)
    python store.py save DRAFT LOADED_PATH SHA        -> {"saved": true, "sha", "checked", "changed", "errors"}
                                                         or {"conflict": true, "sha"} (exit 3) when the
                                                         source is not the file/version the panel loaded;
                                                         nothing is written then.
The draft is a UTF-8 file the panel writes first under a unique name (herdr-md-draft-<id>.md; Herdr can't
pass large text as an argument). store.py deletes it on every exit path.
If the source was written but syncing the agents failed, the result is still "saved": true, with the
failures in "errors". A missing source or one over 4 MiB is an error, never treated as empty.
"""
import json
import os
import re
import sys

import sync
from common import (MAX_SOURCE, ChangedError, config, locked, read_doc, read_source, sha, source_path,
                    stdout_utf8, write_doc)

DRAFT_NAME = re.compile(r"^herdr-md-draft-[A-Za-z0-9]+\.md$")


def out(obj, code=0):
    print(json.dumps(obj, ensure_ascii=False))
    return code


def same_file(a, b):
    return os.path.normcase(os.path.realpath(a)) == os.path.normcase(os.path.realpath(b))


def save(cfg, draft_path, loaded_path, expected_sha):
    source = source_path(cfg)
    if os.path.isfile(draft_path) and os.path.getsize(draft_path) > MAX_SOURCE:
        return out({"error": f"draft is over the {MAX_SOURCE // 1048576} MiB limit; not saved"}, 2)
    draft = read_doc(draft_path)
    if not draft.exists:
        return out({"error": f"draft {draft_path} not found"}, 2)
    with locked():
        if not same_file(loaded_path, source):
            return out({"conflict": True, "reason": "the source file changed (config.json 'source')", "sha": ""}, 3)
        if not os.path.isfile(source):
            return out({"error": f"source {source} not found; nothing was written"}, 2)
        cur = read_doc(source)
        if sha(cur.text) != expected_sha:
            return out({"conflict": True, "sha": sha(cur.text)}, 3)
        try:
            write_doc(source, draft.text, like=cur, check=True)
        except ChangedError:
            return out({"conflict": True, "sha": sha(read_doc(source).text)}, 3)
        try:
            checked, changed, errors = sync.run(cfg)
        except Exception as e:  # the source is already saved; say so instead of failing the save
            checked, changed, errors = 0, 0, [f"sync: {e}"]
    return out({"saved": True, "sha": sha(draft.text), "checked": checked, "changed": changed, "errors": errors})


def main():
    stdout_utf8()
    args = sys.argv[1:]
    draft = args[1] if args[:1] == ["save"] and len(args) == 4 else None
    try:
        cfg = config()  # validated before anything is written
        if args[:1] == ["read"]:
            doc = read_source(cfg)
            return out({"text": doc.text, "sha": sha(doc.text), "path": os.path.realpath(source_path(cfg))})
        if draft:
            return save(cfg, draft, args[2], args[3])
        return out({"error": "usage: store.py read | store.py save DRAFT LOADED_PATH SHA"}, 2)
    except Exception as e:
        return out({"error": str(e)}, 1)
    finally:
        if draft and DRAFT_NAME.match(os.path.basename(draft)):
            try:
                os.remove(draft)
            except OSError:
                pass


if __name__ == "__main__":
    sys.exit(main())
