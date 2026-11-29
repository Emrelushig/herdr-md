"""Read/save herdr.md for the Herdr panel, under the same lock as log.py and sync.py.

    python store.py read                              -> {"text", "sha", "path"}  (path = real path)
    python store.py save DRAFT LOADED_PATH SHA        -> {"saved": true, "sha", "path"}
                                                         or {"conflict": true, "sha"} (exit 3) when the
                                                         source is not the file/version the panel loaded;
                                                         nothing is written then.
Save only writes herdr.md; the panel runs sync.py as a separate step afterwards, so a slow sync can't
make a finished save look failed.

The draft is a UTF-8 file the panel writes first (Herdr can't pass large text as an argument). It is
accepted only if it is a regular file (not a link) named herdr-md-draft-<id>.md inside the `data`
folder of a Herdr app home (a folder that has mods/herdr-md). store.py deletes an accepted draft on
every exit path and never touches any other file.

Limits: a missing source is an error, never an empty file; sources and drafts over 2 MiB, results
that would be over 2 MiB after BOM/CRLF, and sources too big to send back to the panel are refused.
The draft text must pass the same checks sync.py applies (no stray marker lines, no open code fence)
BEFORE the source is replaced.
"""
import json
import os
import re
import sys

import sync
from common import (MAX_SOURCE, ChangedError, config, locked, read_doc, read_file, sha, source_real,
                    stdout_utf8, write_doc)

DRAFT_NAME = re.compile(r"^herdr-md-draft-[A-Za-z0-9]+\.md$")
MAX_REPLY = 7 * 1024 * 1024  # Herdr caps exec output at 8 MiB


def out(obj, code=0):
    print(json.dumps(obj, ensure_ascii=False))
    return code


def same_file(a, b):
    return os.path.normcase(os.path.realpath(a)) == os.path.normcase(os.path.realpath(b))


def draft_problem(path):
    """Why `path` can't be accepted as a panel draft, or None."""
    if not DRAFT_NAME.match(os.path.basename(path)):
        return "name must be herdr-md-draft-<id>.md"
    if os.path.islink(path) or not os.path.isfile(path):
        return "not a regular file"
    parent = os.path.realpath(os.path.dirname(os.path.abspath(path)))
    if os.path.basename(parent).lower() != "data" or not os.path.isdir(os.path.join(os.path.dirname(parent), "mods", "herdr-md")):
        return "not inside the data folder of a Herdr app home"
    return None


def read(cfg):
    doc = read_file(source_real(cfg))
    reply = json.dumps({"text": doc.text, "sha": sha(doc.text), "path": doc.path}, ensure_ascii=False)
    if len(reply.encode("utf-8")) >= MAX_REPLY:
        return out({"error": "herdr.md is too large for the panel (its text does not fit the 7 MiB reply limit); shorten it"}, 2)
    print(reply)
    return 0


def save(cfg, draft_path, loaded_path, expected_sha):
    problem = draft_problem(draft_path)
    if not problem and same_file(draft_path, source_real(cfg)):
        problem = "it is the source file itself"
    if problem:  # refused drafts are never deleted
        return out({"error": f"draft refused ({problem}); not saved"}, 2)
    try:  # from here the draft is ours: it is deleted on every exit path
        if os.path.getsize(draft_path) > MAX_SOURCE:
            return out({"error": f"draft is over the {MAX_SOURCE // 1048576} MiB limit; not saved"}, 2)
        draft = read_doc(draft_path)
        try:
            sync.prepare_body(draft.text, cfg)
        except sync.MarkerError as e:
            return out({"error": f"not saved: {e}"}, 2)
        real = source_real(cfg)  # one resolved path for the check, the read and the write
        # Never save what the panel could not read back (read's JSON reply has a size cap).
        probe = json.dumps({"text": draft.text, "sha": "0" * 64, "path": real}, ensure_ascii=False)
        if len(probe.encode("utf-8")) >= MAX_REPLY:
            return out({"error": "not saved: the text is too large for the panel to read back (7 MiB reply limit); shorten it"}, 2)
        with locked():
            if not same_file(loaded_path, real):
                return out({"conflict": True, "reason": "the source file changed (config.json 'source')", "sha": ""}, 3)
            try:
                cur = read_file(real)  # one open: a missing file or an empty stand-in can't pass as the base
            except (FileNotFoundError, ValueError) as e:
                return out({"error": f"not saved: {e}"}, 2)
            if sha(cur.text) != expected_sha:
                return out({"conflict": True, "sha": sha(cur.text)}, 3)
            if source_real(cfg) != real:  # link swapped while we were checking
                return out({"conflict": True, "reason": "the source file changed", "sha": ""}, 3)
            try:
                write_doc(real, draft.text, like=cur, check=True, limit=MAX_SOURCE, source_style=True)
            except ChangedError:
                try:
                    return out({"conflict": True, "sha": sha(read_file(real).text)}, 3)
                except (FileNotFoundError, ValueError):
                    return out({"conflict": True, "sha": ""}, 3)
            except ValueError as e:
                return out({"error": f"not saved: {e}"}, 2)
        return out({"saved": True, "sha": sha(draft.text), "path": real})
    finally:
        try:
            os.remove(draft_path)
        except OSError:
            pass


def main():
    stdout_utf8()
    args = sys.argv[1:]
    try:
        cfg = config()  # validated before anything is read or written
        if args[:1] == ["read"]:
            return read(cfg)
        if args[:1] == ["save"] and len(args) == 4:
            return save(cfg, args[1], args[2], args[3])
        return out({"error": "usage: store.py read | store.py save DRAFT LOADED_PATH SHA"}, 2)
    except Exception as e:
        return out({"error": str(e)}, 1)


if __name__ == "__main__":
    sys.exit(main())
