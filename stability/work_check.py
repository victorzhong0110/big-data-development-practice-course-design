"""Evaluate fixed selections. Bootstrap repeated timing associations with paired users."""

import json
import sys
from itertools import combinations
from pathlib import Path

import numpy as np
from decision import screen
from evaluate import evaluate
from scipy.stats import rankdata
from work_rank import Work, bucket, top


def rho(x, y):
    a = rankdata(x, axis=-1)
    b = rankdata(y, axis=-1)
    a -= a.mean(axis=-1, keepdims=True)
    b -= b.mean(axis=-1, keepdims=True)
    denom = np.linalg.norm(a, axis=-1) * np.linalg.norm(b, axis=-1)
    return np.divide(
        (a * b).sum(-1), denom, out=np.full_like(denom, np.nan), where=denom > 0
    )


def interval(x, y, old=None):
    def stat(i):
        r = rho(x[i], y[i])
        if old is not None:
            r -= rho(old[0][i], old[1][i])
        return r

    rng = np.random.default_rng(83)
    runs = np.concatenate(
        [stat(rng.integers(len(x), size=(100, len(x)))) for _ in range(20)]
    )
    return np.round(
        [stat(np.arange(len(x))).item(), *np.nanquantile(runs, [0.025, 0.975])], 6
    )


def check(p, root):
    for w in (70, 80):
        with (
            np.load(root / f"probe{w}.npz") as d,
            np.load(root.parent / f"allocation/private-{w}.npz") as prev,
        ):
            np.testing.assert_array_equal(d["ix"], prev["ix"])
            x = d["x"]
            new = d["t"][:, 1] - d["t"][:, 2]
            old = prev["t"][:, 0] - prev["t"][:, 1]
        print("DEGREE", w, int((x[:, 0] != x[:, 2] * 100).sum()))
        for i, j in combinations(range(3), 2):
            print(
                "REPEAT",
                w,
                i,
                j,
                *interval(old[:, i], old[:, j]),
                *interval(new[:, i], new[:, j]),
                *interval(new[:, i], new[:, j], (old[:, i], old[:, j])),
            )
        if w == 70:
            for k, v in [("likes", x[:, 2]), ("work", x[:, :2].sum(1))]:
                print("TRAIN_ASSOC", w, k, *interval(v, np.median(new, axis=1)))
    users = p.ids[p.ix]
    tie = np.array([bucket(u, 42) for u in users], dtype=np.uint64)
    for k, v in p.scores.items():
        mask = np.array([int(u) in p.sets[k] for u in users])
        s = p.sets[k]
        print(
            "PRED",
            k,
            *interval(v, np.median(new, axis=1)),
            *interval(v, np.median(old, axis=1)),
            len(s - p.sets["sticky"]),
            len(s - p.sets["cost"]),
            len(s - p.sets["likes"]),
            *np.round(new[mask].sum(0) / len(p.ids), 7),
        )
    for i, j in combinations(range(3), 2):
        a, b = (set(top(p.by_rep[r], tie)) for r in (i, j))
        print("CAL_REPLACE", i, j, len(a - b))
    print("EQUAL", p.sets["likes"] == p.sets["cal"])


def run(root):
    p = Work(root)
    check(p, root)
    times = {}
    for line in (root / "bench.log").read_text().splitlines():
        s = line.split()
        if s and s[0] == "TIME":
            assert s[1] == "80" and s[3:5] == ["6542", "1"]
            times[s[2]] = list(map(float, s[5:]))
    rows = evaluate(80, p)
    for k, r in rows.items():
        t = times[k]
        if k != "locked":
            assert r["switch"] == 524 and r["changed10"] == 523
        r.update(cpu=t[5:], p95_ratio=t[4] / times["locked"][4])
        print("SCREEN", 80, k, screen(r), screen(r, True))
    (root / "work.json").write_text(
        json.dumps(list(rows.values()), indent=2, allow_nan=False) + "\n"
    )


if __name__ == "__main__":
    run(Path(sys.argv[1]))
