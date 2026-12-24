"""Select on t60 only. Compare global, routed, and permuted assignments."""

import os
import sys
from pathlib import Path

import numpy as np
from common import Data
from compare import delta
from sklearn.ensemble import RandomForestRegressor


def actions(d, seed, plus, weighted=False):
    cutoff = {"50": 1272560297, "60": 1422823574, "70": 1476381981, "80": 1538547585}[
        d.d.name
    ]

    def load(k):
        return np.load(d.d / (k + ".npy"))

    lists = [load(k) for k in ["I", "D90", "D365", "Signed" + str(seed), "Tags"]]
    # Rows are I, D90, D365, Signed, Tags. K=10 stresses the first positions.
    names = [
        "I",
        "D90",
        "D365",
        "Signed",
        "Tags",
        "D75",
        "D50",
        "D25",
        "Tri",
        "D365Mix",
        "IS",
    ]
    weights = np.vstack(
        [
            np.eye(5),
            [
                [0, 3, 0, 1, 0],
                [0, 1, 0, 1, 0],
                [0, 1, 0, 3, 0],
                [0, 2, 0, 1, 1],
                [0, 0, 1, 1, 0],
                [1, 0, 0, 1, 0],
            ],
        ]
    )
    if plus:
        lists.append(load("EASE"))
        names += ["EASE", "ED", "EST", "EDST", "E2DST", "E4DST"]
        weights = np.vstack(
            [
                np.pad(weights, ((0, 0), (0, 1))),
                [
                    [0, 0, 0, 0, 0, 1],
                    [0, 1, 0, 0, 0, 1],
                    [0, 0, 0, 1, 1, 2],
                    [0, 1, 0, 1, 1, 1],
                    [0, 1, 0, 1, 1, 2],
                    [0, 1, 0, 1, 1, 4],
                ],
            ]
        )
    if weighted:
        assert plus
        lists.extend(load(k) for k in ("Half365", "Uniform", "Half90"))
        names += ["W", "U", "H90", "WD", "W4DST"]
        weights = np.vstack(
            [
                np.pad(weights, ((0, 0), (0, 3))),
                np.eye(9)[6:],
                [0, 1, 0, 0, 0, 0, 1, 0, 0],
                [0, 1, 0, 1, 1, 0, 4, 0, 0],
            ]
        )
    # Fixed date gates do not use future activity. Only compare the top 100.
    union = np.concatenate([a[:, :100] for a in lists], axis=1)
    order = np.argsort(union, axis=1, kind="stable")
    sorted_ids = np.take_along_axis(union, order, axis=1)
    begin = np.ones_like(sorted_ids, bool)
    begin[:, 1:] = np.diff(sorted_ids, axis=1) != 0
    labels = (begin.cumsum(1) - 1).astype("i4")
    rows = np.arange(d.n)[:, None]
    where = np.empty_like(order)
    np.put_along_axis(where, order, labels, axis=1)
    items = np.full_like(sorted_ids, -1)
    items[rows, labels] = sorted_ids
    ctx = []
    for u in d.eval:
        sl = slice(d.seen.indptr[u], d.seen.indptr[u + 1])
        t = d.t[sl]
        r = d.r[sl]
        ctx.append(
            [
                len(t),
                len(np.unique(t // 86400)),
                r.mean(),
                r.std(),
                (r >= 4).mean(),
                (r <= 2.5).mean(),
                (cutoff - t.max()) / 86400.0,
                np.ptp(t) / 86400.0,
                (t >= cutoff - 90 * 86400).mean(),
            ]
        )
    n, r = [], []
    outputs = []
    for j, (name, w) in enumerate(zip(names, weights)):
        if j < 5:
            top = lists[j][:, :100]
        else:
            scores = np.zeros_like(union, dtype="f8")
            for k in np.flatnonzero(w):
                scores[rows, where[:, 100 * k : 100 * (k + 1)]] += w[k] / (
                    10 + np.arange(1, 101)
                )
            scores[(items < 0) | (scores == 0)] = -np.inf
            order = np.argsort(-scores, axis=1, kind="stable")[:, :100]
            top = np.where(
                np.take_along_axis(scores, order, axis=1) > 0,
                np.take_along_axis(items, order, axis=1),
                -1,
            )
        ordered = np.sort(top, axis=1)
        assert not np.any((ordered[:, 1:] == ordered[:, :-1]) & (ordered[:, 1:] >= 0))
        a, b, _ = d.metrics(top)
        n.append(a)
        r.append(b)
        outputs.append(top[:, :10])
    n = np.stack(n, 1)
    r = np.stack(r, 1)
    x = np.array(ctx)
    return names, n, r, x, outputs


def replay(d, seed, paths=None):
    names, n, r, x, outputs = actions(d, seed, bool(os.getenv("PLUS_EASE")))
    if paths is None:
        global_idx = n.mean(0).argmax()
        model = RandomForestRegressor(
            n_estimators=100,
            max_depth=5,
            min_samples_leaf=100,
            random_state=42,
            n_jobs=2,
        ).fit(x, n - n[:, 1:2])
        print("TRAIN", seed, names[global_idx], np.round(n.mean(0), 6), flush=True)
        return model, global_idx
    model, gi = paths
    choice = model.predict(x).argmax(1)
    rng = np.random.default_rng(42)
    uid = np.arange(d.n)
    print(
        "FUSION",
        seed,
        d.d.name,
        "global",
        names[gi],
        "counts",
        np.bincount(choice, minlength=len(names)),
    )
    rates = np.bincount(choice, minlength=len(names)) / d.n
    for j, name in enumerate(names):
        print("ARM", name, round(n[:, j].mean(), 7), round(r[:, j].mean(), 7))
    for key, j in [
        ("fixed", gi),
        ("dynamic", choice),
        ("shuffle", rng.permutation(choice)),
    ]:
        a = n[uid, j]
        b = r[uid, j]
        print(
            "SELECT",
            key,
            round(a.mean(), 7),
            round(b.mean(), 7),
            "vsD90",
            delta(a - n[:, 1]),
            "vsGlobal",
            delta(a - n[:, gi]),
            "vsMix",
            delta(a - n @ rates),
        )
    for lo, hi in [(1, 20), (21, 50), (51, 10**7)]:
        sel = (d.cnt >= lo) & (d.cnt <= hi)
        print(
            "SEG",
            lo,
            sel.sum(),
            *(
                round(v[sel].mean(), 6)
                for v in (n[:, 0], n[:, 1], n[:, 3], n[:, gi], n[uid, choice])
            ),
        )
    for ref in ["I", "D90", "Tri", "EASE"]:
        if ref in names:
            print(
                "CONTRAST",
                names[gi],
                ref,
                delta(n[:, gi] - n[:, names.index(ref)]),
                delta(r[:, gi] - r[:, names.index(ref)]),
            )
    suffix = "plus" if os.getenv("PLUS_EASE") else "base"
    np.savez_compressed(
        d.d / f"fusion-{suffix}-{seed}.npz",
        uid=d.uid,
        actions=choice,
        n=n,
        r=r,
        top=np.stack(outputs, 1),
    )


if __name__ == "__main__":
    root = Path(sys.argv[1])
    fit = replay(Data(root / "60"), 42)
    for seed in map(int, sys.argv[2:]):
        for k in ("70", "80"):
            replay(Data(root / k), seed, fit)
