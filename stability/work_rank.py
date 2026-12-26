"""Conditional pre-batch experiment. No evaluation CPU, outcome or candidate counts in selection."""

import sys
import time
from pathlib import Path

import numpy as np
from allocation import Allocation, K, bucket
from sklearn.linear_model import LinearRegression
from timing import bench, ci_ratio


def weights(x, y):
    return LinearRegression(positive=True).fit(x[:, :2], y).coef_


def top(z, tie):
    return np.lexsort((tie, -z))[:K]


class Work(Allocation):
    def __init__(self, root):
        super().__init__(root.parent / "allocation")
        self.keys = ["locked", "sticky", "cost", "likes", "work", "cal"]
        with np.load(root / "probe70.npz") as d:
            x, t = d["x"], d["t"]
            with np.load(root.parent / "allocation/private-70.npz") as old:
                np.testing.assert_array_equal(d["ix"], old["ix"])
        with np.load(root / "probe80.npz") as d:
            np.testing.assert_array_equal(d["ix"], self.ix)
            features = d["x"]
        rng = np.random.default_rng(171)
        self.sample = rng.choice(len(x), 128, replace=False)
        xx = x[self.sample]
        yy = t[self.sample, 1] - t[self.sample, 2]
        start = time.thread_time_ns()
        coef = weights(xx, np.median(yy, axis=1))
        fit = (time.thread_time_ns() - start) / 1e6
        print("FIT_WORK", round(t[self.sample].sum(), 5), round(fit, 5), *coef)
        ids = self.ids[self.ix]
        tie = np.array([bucket(u, 42) for u in ids], dtype=np.uint64)
        self.scores = {"cost": self.pred[:, 1]}
        for k in ["likes", "work", "cal"]:
            start = time.thread_time_ns()
            if k == "likes":
                z = features[:, 2]
            elif k == "work":
                z = features[:, :2].sum(1)
            else:
                z = features[:, :2] @ coef
            self.scores[k] = z
            self.sets[k] = set(map(int, ids[top(z, tie)]))
            print("SORT", k, round((time.thread_time_ns() - start) / 1e6, 6))
        self.by_rep = [features[:, :2] @ weights(xx, yy[:, r]) for r in range(3)]
        assert all(len(self.sets[k]) == K for k in self.keys[1:])


if __name__ == "__main__":
    p = Work(Path(sys.argv[1]))
    stats = bench(p, 80, size=6542, reps=1)
    cpu = stats[:, :, 0, 0]
    for k, x in zip(p.keys, cpu):
        print(
            "RELATIVE",
            k,
            round((cpu[1] - x).mean(), 8),
            *np.round(ci_ratio(x, cpu[1]), 8),
        )
