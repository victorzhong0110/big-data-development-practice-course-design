"""Private, scoped copy of a trusted edition. No model imports or user logging."""
import hashlib
import json
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

PIN = "90267fa28db644b6df2ec56ca125cc69e36703de7d40c901b07de644b0768f9b"
CATALOG = Path(__file__).resolve().parent / "evidence/unified/candidate.json"
OPTION = Path("work/dispatch/select100.so")


def pinned(window):
    raw = CATALOG.read_bytes()
    if hashlib.sha256(raw).hexdigest() != PIN:
        raise ValueError("untrusted manifest")
    return json.loads(raw)[str(window)]


def copy_verified(source, target, expected):
    target.parent.mkdir(parents=True, exist_ok=True)
    h = hashlib.sha256()
    with source.open("rb") as src, target.open("xb") as dst:
        while chunk := src.read(1024 * 1024):
            h.update(chunk)
            dst.write(chunk)
    if h.hexdigest() != expected:
        raise ValueError("artifact mismatch: " + source.name)
    target.chmod(0o400)


@contextmanager
def stage(root, scratch, pin, required):
    root, scratch = Path(root), Path(scratch)
    if not root.is_absolute() or not scratch.is_absolute():
        raise ValueError("absolute installation and private scratch required")
    if set(pin["files"]) != {str(p) for p in required}:
        raise ValueError("manifest file set")
    optional = pin["optional"]["select100.so"]
    with TemporaryDirectory(dir=scratch, prefix="ml32-") as folder:
        local = Path(folder)
        for rel in required:
            if rel.is_absolute() or ".." in rel.parts:
                raise ValueError("relative artifact expected")
            copy_verified(root / rel, local / rel, pin["files"][str(rel)])
        selector = root / OPTION
        try:
            selector.lstat()
        except FileNotFoundError:
            pass
        else:
            copy_verified(selector, local / OPTION, optional)
        yield local


def finite(name, values):
    # Bound the extra boolean array even for the 10000 x 10000 EASE matrix.
    step = 128 if values.ndim > 1 else 1048576
    for start in range(0, len(values), step):
        if not np.isfinite(values[start:start + step]).all():
            raise ValueError("non-finite " + name)


def history(d, itemx):
    if not len(d.uid) or not len(d.ids) or not len(d.m):
        raise ValueError("empty snapshot")
    for a in (d.uid, d.ids, d.m, d.t, d.seen.indptr):
        if a.ndim != 1 or a.dtype.kind != "i":
            raise ValueError("history index type")
    if d.r.ndim != 1 or d.r.dtype.kind not in "fi" or itemx.shape != (len(d.ids), 4):
        raise ValueError("history layout")
    finite("rating", d.r)
    finite("itemx", itemx)
    if (d.r.min() < .5 or d.r.max() > 5 or np.any((2 * d.r) % 1)
            or d.uid.min() <= 0 or d.ids.min() <= 0 or d.t.min() < 0):
        raise ValueError("history range")


def neighbors(near, sim, size):
    finite("similarity", sim)
    if near.min() < -1 or near.max() >= size or sim.min() < 0:
        raise ValueError("neighbor range")
    # score.cpp stops at the first negative entry of each row.
    if np.any((near[:, :-1] == -1) & (near[:, 1:] >= 0)):
        raise ValueError("neighbor after padding")


class Trace:
    """One request, including skipped W. Count only completed selection calls."""
    def __init__(self, mode):
        self.mode = mode
        self.paths = dict.fromkeys("WDST", "skipped")

    def call(self, channel, picker, scores):
        if self.mode == "all" or (self.mode == "w-only" and channel == "W"):
            ids, path = picker(scores, report=True)
        else:
            ids, path = picker(scores), "base" if self.mode == "w-only" else self.mode
        self.paths[channel] = path
        return ids


class CheckedTrace(Trace):
    """At the Worker boundary only, allow -inf masks, reject invalid scores."""
    def call(self, channel, picker, scores):
        if scores.size and scores.dtype.kind == "f":
            peak = scores.max()
            if np.isnan(peak) or peak == np.inf:
                raise ValueError("invalid channel scores")
        return super().call(channel, picker, scores)
