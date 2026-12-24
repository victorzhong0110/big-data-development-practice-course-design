"""Fit once at t60. No request needs either action's outcome to route."""

import numpy as np
from compare import delta
from engine import ROOT
from sklearn.ensemble import RandomForestRegressor


def read(w, key, seed=42):
    with np.load(ROOT / str(w) / f"{key}{seed}.npz") as f:
        return {k: f[k] for k in (["ctx"] if key == "local" else ["n", "r", "top"])}


def freeze(t, j=0):
    if t.children_left[j] < 0:
        return float(t.value[j, 0, 0])
    return (
        int(t.feature[j]),
        float(t.threshold[j]),
        freeze(t, t.children_left[j]),
        freeze(t, t.children_right[j]),
    )


class Gate:
    def __init__(self, key, gain=None):
        self.key = key
        self.size = {
            "history": 5,
            "primary": 14,
            "probe": 24,
            "ndcg": 14,
            "margin": 14,
        }[key]
        x = read(60, "local")["ctx"][:, : self.size]
        a, b = read(60, "DST"), read(60, "full")
        if gain is None:
            gain = b["n"] - a["n"] + (0 if key == "ndcg" else 0.25) * (b["r"] - a["r"])
        if key != "margin":
            m = RandomForestRegressor(
                n_estimators=32,
                max_depth=4,
                min_samples_leaf=80,
                random_state=42,
                n_jobs=1,
            ).fit(x, gain)
            self.trees = [freeze(t.tree_) for t in m.estimators_]
        v = self.batch(x)
        if key != "margin":
            np.testing.assert_allclose(v, m.predict(x))
        self.cut = {p: np.quantile(v, 1 - p / 100) for p in [10, 25, 50, 75]}

    def value(self, x):
        if self.key == "margin":
            return -x[11]
        s = 0.0
        for t in self.trees:
            while isinstance(t, tuple):
                j, b, l, r = t
                t = l if float(x[j]) <= b else r
            s += t
        return s / len(self.trees)

    def batch(self, x):
        return np.array([self.value(z) for z in x])


def audit(w, seed, gates):
    x = read(w, "local", seed)["ctx"]
    a, b = read(w, "DST", seed), read(w, "full", seed)
    dn = b["n"] - a["n"]
    dr = b["r"] - a["r"]
    rng = np.random.default_rng(42)
    perm = rng.permutation(len(x))
    for key, g in gates.items():
        if seed != 42 and key not in ("primary", "probe"):
            continue
        v = g.batch(x)
        for p, c in g.cut.items():
            if seed != 42 and p != 50:
                continue
            take = (v >= c) | (x[:, 5] == 0)
            k = take.sum()
            top = np.where(take[:, None], b["top"], a["top"])
            rand = perm < k

            def show(mask):
                return [
                    round(a[f].mean() + (mask * d).mean(), 7)
                    for f, d in [("n", dn), ("r", dr)]
                ]

            print(
                "ROUTE",
                w,
                seed,
                key,
                p,
                round(take.mean(), 5),
                *show(take),
                len(np.unique(top[top > 0])),
                sum(top[:, 0] < 0),
                *show(rand),
                *show(take.mean()),
                *show((dn + 0.25 * dr).argsort().argsort() >= len(x) - k),
            )
            if p == 50:
                print(
                    "PAIR",
                    w,
                    seed,
                    key,
                    delta((take - 1) * dn),
                    delta((take - 1) * dr),
                    delta((take - take.mean()) * dn),
                    delta((take - take.mean()) * dr),
                )
                if seed == 42:
                    for h in np.unique(np.digitize(x[:, 0], [21, 51])):
                        u = np.digitize(x[:, 0], [21, 51]) == h
                        print(
                            "GROUP",
                            w,
                            key,
                            h,
                            u.sum(),
                            take[u].mean(),
                            delta(((take - 1) * dn)[u]),
                            delta(((take - 1) * dr)[u]),
                        )


if __name__ == "__main__":
    gates = {k: Gate(k) for k in ["history", "margin", "primary", "probe", "ndcg"]}
    for w in (70, 80):
        for s in (42, 17, 73):
            audit(w, s, gates)
