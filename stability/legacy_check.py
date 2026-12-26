"""Verify original batch pipeline against the old t80 aggregate ordered-list fingerprints."""

import json
import sys
from pathlib import Path

import numpy as np
from archive_check import predict
from archive_guard import signature
from batch_probe import KEYS
from engine import loc
from rank_control import Window


def compare(root):
    for w in (50, 80):
        for k in KEYS:
            filename = k + ".npy"
            a = np.load(loc(w) / filename)[:, :100]
            b = np.load(root / str(w) / filename)[:, :100]
            print(
                "LEGACY",
                w,
                k,
                int((a != b).sum()),
                int((a != b).any(1).sum()),
                int((np.sort(a) != np.sort(b)).any(1).sum()),
                flush=True,
            )
    m = Window(root / "50", 42).fit("cross")
    v = Window(root / "80", 42)
    lists = predict(v, m)
    expected = json.loads(Path("stability/evidence/dispatch/archive.json").read_text())
    actual = signature(v.d.uid, lists)
    print("MATCH", *[k for k in "ABC" if actual[k] == expected[k]], flush=True)
    for name, x in zip("ABC", lists, strict=True):
        print("METRIC", name, round(v.d.metrics(x)[0].mean(), 7))
    if actual != expected:
        raise ValueError("archived visible lists differ")


if __name__ == "__main__":
    compare(Path(sys.argv[1]))
