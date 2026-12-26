"""Fail closed on mismatched P4 ordered ID lists. Never embeds private lists."""

import hashlib
import json
import sys
from pathlib import Path

import numpy as np
from archive_check import archive


def signature(uid, lists):
    n = 6542
    if uid.shape != (n,) or uid.dtype.kind != "i" or not np.all(np.diff(uid) > 0):
        raise ValueError("unexpected audience")
    result = {}
    for name, x, k in zip("ABC", lists, (30, 30, 10), strict=True):
        if x.ndim != 2 or x.shape[0] != n or x.shape[1] < k or x.dtype.kind != "i":
            raise ValueError("unsupported display output")
        h = hashlib.sha256(uid.astype("<i8", copy=False).tobytes())
        h.update(x[:, :k].astype("<i8", copy=False).tobytes())
        result[name] = h.hexdigest()
    return result


def require_match(uid, lists, expected):
    actual = signature(uid, lists)
    changed = [key for key in actual if actual[key] != expected.get(key)]
    if changed:
        raise ValueError("ordered list mismatch " + " ".join(changed))


if __name__ == "__main__":
    with np.load("work/dispatch/reference80.npz") as refs:
        uid = refs["uid"]
        if len(sys.argv) == 3 and sys.argv[1] == "record":
            print(
                json.dumps(signature(uid, archive(Path(sys.argv[2]), refs)), indent=2)
            )
        elif sys.argv[1:] == ["check"]:
            expected = json.loads(
                Path("stability/evidence/dispatch/archive.json").read_text()
            )
            require_match(uid, [refs[k] for k in "abc"], expected)
            print("ARCHIVED LISTS MATCH")
        else:
            raise SystemExit("record path-to-original-html | check")
