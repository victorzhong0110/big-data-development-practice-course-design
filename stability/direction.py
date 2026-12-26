"""Post-hoc direction probe. Quality and path contrasts only, never a release input."""

import sys
from pathlib import Path

import numpy as np
from allocation import Allocation, K, bucket, load
from evaluate import paired
from measure import cohort
from sklearn.ensemble import RandomForestRegressor
from sklearn.metrics import roc_auc_score


def run(root):
    p = Allocation(root)
    j, o = p.part
    a = p.r[j]
    t = load(70)
    ids = cohort(p, t)
    y = (t["n"][ids, a] > 0).astype(int) - (t["n"][ids, o] > 0).astype(int)
    print("SUPPORT", int((y < 0).sum()), int((y > 0).sum()))
    m = RandomForestRegressor(
        n_estimators=64, max_depth=3, min_samples_leaf=60, random_state=42, n_jobs=1
    ).fit(t["x"][ids, :5], y)
    d = load(80)
    ix = p.ix
    tie = np.array([bucket(u, 42) for u in p.ids[ix]], dtype=np.uint64)
    pred = m.predict(d["x"][ix, :5])
    order = np.lexsort((tie, -pred))
    before = d["n"][ix, o] > 0
    after = d["n"][ix, a] > 0
    flag = before != after
    print(
        "FLIP_DIRECTION_AUC",
        round(roc_auc_score(after[flag], pred[flag]), 6),
        round(roc_auc_score(after[flag], -p.pred[flag, 0]), 6),
    )
    size = len(p.ids)
    data = np.column_stack(
        [
            before & ~after,
            ~before & after,
            (d["n"][ix, a] - d["n"][ix, o]) / size,
            (d["r"][ix, a] - d["r"][ix, o]) / size,
        ]
    )
    for n in (182, 364, K, 545, 727):
        mask = np.zeros(len(ix), int)
        mask[order[:n]] = 1
        print("DIR", n, *np.round(data[order[:n]].sum(0), 8))
        if n == K:
            base = np.array([int(u) in p.sets["sticky"] for u in p.ids[ix]])
            print("OVERLAP",int((mask.astype(bool) & base).sum()))
            print(
                "DIFF",
                *np.round(paired(data * (mask - base)[:, None] * len(ix)).ravel(), 8),
            )


if __name__ == "__main__":
    run(Path(sys.argv[1]))
