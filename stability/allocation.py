"""Conditional batch experiment. Only previous-window outcomes fit the two predictors."""

import sys
import time
from pathlib import Path

import numpy as np
from fraction import Data, Fraction, bucket, load, loc
from measure import cohort
from plans import locked, node
from scipy.stats import rankdata
from sklearn.ensemble import RandomForestRegressor
from timing import bench

K = 382


def score_order(pred, tie, n):
    if not 0 <= n <= len(tie):
        raise ValueError("invalid allocation")
    risk, cost = pred.T
    scores = {"risk": -risk, "cost": cost, "joint": rankdata(cost) - rankdata(risk)}
    return {k: np.lexsort((tie, -s))[:n] for k, s in scores.items()}


class Allocation(Fraction):
    def __init__(self, root):
        super().__init__(80)
        self.keys = ["locked", "sticky", "risk", "cost", "joint"]
        t = load(70)
        j, o = self.part
        a = self.r[j]
        with np.load(root / "private-70.npz") as z:
            i = z["ix"]
            np.testing.assert_array_equal(i, cohort(self, t))
            times = z["t"]
        start = time.thread_time()
        y = ((t["n"][i, o] > 0) & (t["n"][i, a] == 0)).astype(float)
        savings = np.median(times[:, 0] - times[:, 1], axis=1)

        def forest():
            return RandomForestRegressor(
                n_estimators=64,
                max_depth=3,
                min_samples_leaf=60,
                random_state=42,
                n_jobs=1,
            )

        models = [forest().fit(t["x"][i, :5], v) for v in (y, savings)]
        print(
            "TRAIN", len(i), int(y.sum()), round(1000 * (time.thread_time() - start), 4)
        )
        d = load(80)
        self.ids = Data(loc(80)).uid
        start = time.thread_time()
        self.ix = cohort(self, d)
        users = self.ids[self.ix]
        tie = np.array([bucket(u, 42) for u in users], dtype=np.uint64)
        self.pred = np.column_stack([m.predict(d["x"][self.ix, :5]) for m in models])
        selected = score_order(self.pred, tie, K)
        self.sets = {k: set(map(int, users[ix])) for k, ix in selected.items()}
        print("BATCH_MS", round(1000 * (time.thread_time() - start), 4))
        self.sets["sticky"] = set(map(int, users[tie < int(self.rate * (1 << 64))]))
        assert len(self.ix) == 727 and all(len(s) == K for s in self.sets.values())
        self.next_action = int(a)

    def pick_user(self, key, x, uid):
        if key in ("locked", "sticky"):
            return super().pick_user(key, x, uid)
        if int(uid) in self.sets[key] and (node(self.t, x), locked(x)) == self.part:
            return self.next_action
        return self.pick("budget", x)


if __name__ == "__main__":
    p = Allocation(Path(sys.argv[1]))
    bench(p, 80, size=6542, reps=1)
