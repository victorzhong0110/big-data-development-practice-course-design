"""One multi-output forest per quality weight. Route before retrieval, trim after ALS."""

import numpy as np
from gate import Gate
from live import ACTIONS, OUT, SLOTS, source
from replay import overlap
from sklearn.ensemble import RandomForestRegressor


def load(w, s=42):
    with np.load(OUT / f"arms{w}-{s}.npz") as z:
        return dict(z)


def lookup(a):
    k, n = source(a)
    return k + ("_" if k == "D90" else "") + "25" if n else a


class Forest:
    def __init__(self, x, y):
        self.model = RandomForestRegressor(
            n_estimators=32, max_depth=4, min_samples_leaf=80, random_state=42, n_jobs=1
        ).fit(x, y)

        def freeze(t, j=0):
            if t.children_left[j] < 0:
                return t.value[j, :, 0].copy()
            return (
                int(t.feature[j]),
                float(t.threshold[j]),
                freeze(t, t.children_left[j]),
                freeze(t, t.children_right[j]),
            )

        self.trees = [freeze(e.tree_) for e in self.model.estimators_]
        np.testing.assert_allclose(
            [self.value(z) for z in x[:100]], self.model.predict(x[:100])
        )

    def value(self, x):
        total = 0.0
        for t in self.trees:
            while isinstance(t, tuple):
                j, b, l, r = t
                t = l if float(x[j]) <= b else r
            total = total + t
        return total / len(self.trees)


class Policy:
    def __init__(self):
        train = load(60)
        x, n, r, ov = [train[k] for k in ("x", "n", "r", "ov")]
        self.g = Gate("primary")
        with np.load(OUT / "cost.npz") as cost:
            self.cost = np.array([cost[lookup(a)] for a in ACTIONS])
        self.models = {}
        for key, b in [("joint", 0.25), ("recall", 1.0), ("history", 0.25)]:
            y = n + b * r
            self.models[key] = Forest(
                x[:, :5] if key == "history" else x, y - y[:, 0, None]
            )
        self.als = np.array([ACTIONS.index("ALS" + str(k)) for k in SLOTS])
        self.late = Forest(np.column_stack([x, ov]), r[:, self.als] - r[:, 0, None])
        self.binary = Forest(
            x,
            np.column_stack(
                [
                    n[:, ACTIONS.index("B")]
                    - n[:, ACTIONS.index("ALS25")]
                    + 0.25 * (r[:, ACTIONS.index("B")] - r[:, ACTIONS.index("ALS25")]),
                    np.zeros(len(x)),
                ]
            ),
        )

    def pick(self, key, x):
        if key in ("split", "guard", "split75", "guard75"):
            if (
                not x[5]
                or self.g.value(x) >= self.g.cut[75 if key.endswith("75") else 50]
            ):
                return "PB" if key.startswith("guard") else "B"
            return ACTIONS[self.als[self.models["joint"].value(x)[self.als].argmax()]]
        if key in ("oldGate", "mix"):
            return (
                "B"
                if not x[5] or self.g.value(x) >= self.g.cut[50]
                else ("DST" if key == "oldGate" else "ALS25")
            )
        if key == "binary":
            return "B" if self.binary.value(x)[0] > 0 else "ALS25"
        if key in ("quota", "lateOnly"):
            return "ALS25"
        mode = key if key in self.models else "joint"
        price = {"free": 0, "cheap": 0.003, "mid": 0.001}.get(key, 0.0005)
        value = self.models[mode].value(x) - price * self.cost
        if key == "restricted":
            keep = [ACTIONS.index(k) for k in ["ST", "ALS10", "ALS25", "B"]]
            return ACTIONS[keep[np.argmax(value[keep])]]
        return ACTIONS[value.argmax()]

    def choose(self, key, x, ov):
        a = self.pick(key, x)
        if key in ("late", "lateOnly") and a.startswith("ALS"):
            return "ALS" + str(self.slots(x, ov))
        if key == "quota":
            return ACTIONS[self.als[self.models["joint"].value(x)[self.als].argmax()]]
        return a

    def slots(self, x, ov):
        return SLOTS[self.late.value(np.r_[x, ov]).argmax()]

    def serve(self, live, q, key):
        x = q[4] if key == "history" else live.e.context(q)
        a = self.pick(key, x)
        if key == "quota":
            a = self.choose(key, x, None)
        if key in ("late", "lateOnly") and a.startswith("ALS"):

            def decide(h, extra):
                nonlocal a
                k = self.slots(x, overlap(h, extra))
                a = "ALS" + str(k)
                return k

            ids = live.act(q, a, decide)
        else:
            ids = live.act(q, a)
        return ids, a
