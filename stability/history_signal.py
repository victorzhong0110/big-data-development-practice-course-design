"""Does placing actual rating dates on their movies help on a fixed W catalogue?"""

import time

import numpy as np
from engine import Engine, best, loc
from exact import Stream
from mechanism import ROOT, report


def bounds(values):
    rng = np.random.default_rng(20261227)
    samples = np.concatenate(
        [
            values[rng.integers(len(values), size=(50, len(values)))].mean(axis=1)
            for _ in range(40)
        ]
    )
    return np.round([values.mean(), *np.quantile(samples, [0.025, 0.975])], 8).tolist()


def order(e, seen, idx, w, stream):
    if not len(idx):
        return np.empty(0, "i4")
    z = stream(e.ease, idx, w)
    viewed = e.inv[seen]
    z[viewed[viewed >= 0]] = 0
    z[z <= 0] = -np.inf
    return e.d.ids[e.pick[best(z)]]


def run(w):
    e = Engine(w)
    d = e.d
    stream = Stream(ROOT)
    base = np.load(loc(w) / "Half365.npy")[:, :100]
    keys = ["true", "flat", "s7", "s23", "s79", "s191", "s503"]
    tables = {k: np.full_like(base, -1) for k in keys}
    rng = {k: np.random.default_rng(int(k[1:])) for k in keys[2:]}
    span = np.zeros(d.n)
    cpu, wall = time.process_time(), time.perf_counter()
    for i, u in enumerate(d.eval):
        sl = slice(*d.seen.indptr[u : u + 2])
        seen = d.m[sl]
        ok = (d.r[sl] >= 4) & (e.inv[seen] >= 0)
        idx = e.inv[seen[ok]]
        ts = d.t[sl][ok].astype(float)
        if len(ts):
            span[i] = np.ptp(ts) / 86400
            weights = np.exp2((ts - ts.max()) / (365 * 86400)).astype("f4")
        else:
            weights = np.empty(0, "f4")
        for key in keys:
            if key == "true":
                wt = weights
            elif key == "flat":
                wt = np.ones_like(weights)
            else:
                wt = rng[key].permutation(weights)
            pred = order(e, seen, idx, wt, stream)
            tables[key][i, : len(pred)] = pred
    print(
        "TIMING",
        w,
        d.n * len(keys),
        round(time.process_time() - cpu, 3),
        round(time.perf_counter() - wall, 3),
    )
    np.testing.assert_array_equal(base, tables["true"])
    metrics = {}
    for key, ids in tables.items():
        np.testing.assert_array_equal(ids[span == 0], base[span == 0])
        metrics[key] = np.column_stack(d.metrics(ids)[:2])
        print(
            "ACTIVITY",
            w,
            key,
            *report(d, base[:, :10], ids[:, :10]),
            round(metrics[key][:, 1].mean(), 8),
        )
    shuf = np.mean([metrics[k] for k in keys[2:]], axis=0)
    for label, mask in [
        ("all", span >= 0),
        ("zero", span == 0),
        ("short", (span > 0) & (span <= 365)),
        ("long", span > 365),
    ]:
        for name, ref in [("flat", metrics["flat"]), ("perm", shuf)]:
            gap = (metrics["true"] - ref)[mask]
            print(
                "PAIRED",
                w,
                label,
                name,
                len(gap),
                *bounds(gap[:, 0]),
                *bounds(gap[:, 1]),
                flush=True,
            )


if __name__ == "__main__":
    for win in (70, 80):
        run(win)
