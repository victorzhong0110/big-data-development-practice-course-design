"""Test risk specificity and training-time measurement noise at fixed quota."""

import sys
from itertools import combinations
from pathlib import Path

import numpy as np
from allocation import Allocation, K, bucket, load
from scipy.stats import rankdata, spearmanr
from sklearn.ensemble import RandomForestRegressor
from sklearn.metrics import roc_auc_score


def main(root):
    p = Allocation(root)
    j, o = p.part
    a = p.r[j]
    d = load(80)
    ix = p.ix
    left = d["n"][ix, o] > 0
    right = d["n"][ix, a] > 0
    risk = p.pred[:, 0]
    for name, truth in [
        ("loss", left & ~right),
        ("gain", right & ~left),
        ("flip", left != right),
        ("old_hit", left),
    ]:
        print("AUC", name, int(truth.sum()), round(roc_auc_score(truth, risk), 6))
    print("CONDITIONAL", left.sum(), round(roc_auc_score(~right[left], risk[left]), 6))
    with np.load(root / "private-70.npz") as z:
        train = load(70)["x"][z["ix"], :5]
        values = z["t"][:, 0] - z["t"][:, 1]
    with np.load(root / "private-80.npz") as z:
        actual = z["t"][:, 0] - z["t"][:, 1]
    tie = np.array([bucket(u, 42) for u in p.ids[ix]], dtype=np.uint64)
    sets = {}
    for k, v in [
        ("rep1", values[:, 0]),
        ("rep2", values[:, 1]),
        ("rep3", values[:, 2]),
        ("median", np.median(values, axis=1)),
    ]:
        m = RandomForestRegressor(
            n_estimators=64, max_depth=3, min_samples_leaf=60, random_state=42, n_jobs=1
        )
        pred = m.fit(train, v).predict(d["x"][ix, :5])
        for rule, score in [("cost", pred), ("joint", rankdata(pred) - rankdata(risk))]:
            order = np.lexsort((tie, -score))[:K]
            sets[rule, k] = set(order)
            if k == "median":
                assert set(p.ids[ix[order]]) == p.sets[rule]
            print(
                "FIT",
                rule,
                k,
                round(spearmanr(score, np.median(actual, axis=1)).statistic, 6),
                round(actual[order].mean(1).sum() / len(p.ids), 8),
                int((left & ~right)[order].sum()),
                int((~left & right)[order].sum()),
            )
    for rule in ("cost", "joint"):
        for a, b in combinations(["rep1", "rep2", "rep3", "median"], 2):
            print("REPLACE", rule, a, b, len(sets[rule, a] - sets[rule, b]))
    for a, b in combinations(range(3), 2):
        print(
            "CORR",
            a + 1,
            b + 1,
            *[
                round(spearmanr(y[:, a], y[:, b]).statistic, 6)
                for y in (values, actual)
            ],
        )


if __name__ == "__main__":
    main(Path(sys.argv[1]))
