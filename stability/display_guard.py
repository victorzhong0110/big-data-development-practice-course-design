"""Local provenance check only. Never promote a rebuilt snapshot implicitly."""

import hashlib
import json
import sys
from pathlib import Path

import numpy as np
from batch_probe import FROZEN, KEYS
from engine import loc


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def record(root):
    paths = [Path("roles/prices.txt"), Path("work/ad/full.txt"), root / "cross.txt"]
    for w in (50, 70, 80):
        paths.extend(loc(w) / (k + ".npy") for k in KEYS)
    res = {
        "schema": 1,
        "seed": 42,
        "files": {str(p): digest(p) for p in paths},
        "windows": {},
    }
    for w in (70, 80):
        with np.load(root / f"reference{w}.npz", allow_pickle=False) as z:
            n = {70: 6299, 80: 6542}[w]
            uid = z["uid"]
            if uid.shape != (n,) or not (np.diff(uid) > 0).all():
                raise ValueError("invalid audience")
            sig = hashlib.sha256()
            for key, width in (("uid", 1), ("a", 100), ("b", 100), ("c", 10)):
                x = z[key]
                if (
                    x.shape != ((n, width) if width > 1 else (n,))
                    or x.dtype.kind != "i"
                ):
                    raise ValueError(key)
                sig.update(x.astype("<i8", copy=False).tobytes())
            res["windows"][str(w)] = sig.hexdigest()
    return res


def frozen_status(path):
    observed = {}
    for line in path.read_text().splitlines():
        if line.startswith("REFERENCE "):
            _, win, key, n, score, *_ = line.split()
            k = (int(win), key)
            if k in observed or int(n) != {70: 6299, 80: 6542}[int(win)]:
                raise ValueError("duplicate or wrong audience")
            observed[k] = float(score)
    expected = {
        (w, m): s for w in FROZEN for m, s in zip("ABC", FROZEN[w], strict=True)
    }
    if observed.keys() != expected.keys():
        raise ValueError("missing or unexpected rows")
    return [
        f"{w}-{key}"
        for (w, key), s in expected.items()
        if not abs(observed[w, key] - s) <= 1e-7
    ]


def check(actual, expected):
    if actual != expected:
        raise ValueError("candidate, model or ordered-list fingerprint mismatch")


if __name__ == "__main__":
    root = Path("work/dispatch")
    if sys.argv[1:] == ["record"]:
        print(json.dumps(record(root), sort_keys=True, indent=2))
    elif sys.argv[1:] == ["check"]:
        expected = json.loads(
            Path("stability/evidence/dispatch/display.json").read_text()
        )
        check(record(root), expected)
        print("CURRENT OK")
        drift = frozen_status(root / "reference.log")
        print("FROZEN", "HOLD" if drift else "NEEDS_ORDERED_REFERENCE", *drift)
    else:
        raise SystemExit("record | check")
