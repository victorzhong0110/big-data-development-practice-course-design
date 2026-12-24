"""Diagnostics on ten displayed items. Genres are descriptive only."""

import csv
import sys
from pathlib import Path

import numpy as np
from common import Data
from compare import delta

with (Path(sys.argv[1]) / "movies.csv").open(encoding="utf8") as f:
    genres = {
        int(r["movieId"]): set(r["genres"].split("|")) - {"(no genres listed)"}
        for r in csv.DictReader(f)
    }
vocab = sorted(set.union(*genres.values()))
bits = np.zeros(max(genres) + 1, dtype="u4")
for mid, tags in genres.items():
    bits[mid] = sum(1 << vocab.index(t) for t in tags)
left, right = np.triu_indices(10, 1)


def report(d, name, top):
    h = d.hits(top).sum(1)
    a = bits[top.clip(0)]
    b, c = a[:, left], a[:, right]
    count = np.bitwise_count(b | c)
    valid = (top[:, right] > 0) & (top[:, left] > 0)
    dist = 1 - np.bitwise_count(b & c) / count.clip(1)
    ild = (dist * valid).sum(1) / valid.sum(1).clip(1)
    n = d.metrics(top)[0]
    print(
        "LIST",
        name,
        *(round(v.mean(), 7) for v in (n, h / d.truth, ild)),
        len(np.unique(top[top > 0])),
        (top[:, 0] < 0).sum(),
        (top[:, 9] < 0).sum(),
        *(
            round(n[m].mean(), 7)
            for m in (d.cnt <= 20, (d.cnt > 20) & (d.cnt <= 50), d.cnt > 50)
        ),
    )
    return n


for path in sys.argv[2:]:
    d = Data(Path(path))
    print("WINDOW", path)
    for key in ["I", "D90", "Signed42", "EASE10k", "EASE", "Half365"]:
        if (d.d / (key + ".npy")).exists():
            report(d, key, np.load(d.d / (key + ".npy"))[:, :10])
    for mode in ["base", "plus"]:
        src = d.d / f"fusion-{mode}-42.npz"
        if not src.exists():
            continue
        x = np.load(src)
        assert np.array_equal(x["uid"], d.uid)
        ix = np.arange(d.n)
        act = x["actions"]
        perm = np.random.default_rng(42).permutation(act)
        a = report(d, mode + "-router", x["top"][ix, act])
        np.testing.assert_allclose(a, x["n"][ix, act])
        print("ROUTE_MINUS_SHUFFLE", mode, delta(a - x["n"][ix, perm]))
        for j, name in (
            [(8, "Tri")]
            if mode == "base"
            else [(12, "ED"), (13, "EST"), (14, "EDST"), (15, "E2DST"), (16, "E4DST")]
        ):
            report(d, name, x["top"][:, j])
        if mode == "plus":
            for j in [8, 12, 13, 14, 15, 16]:
                print("MINUS_EASE", j, delta(x["n"][:, j] - x["n"][:, 11]))
