"""Fit a single history tree and materialise the winning action per leaf."""

import sys
import time

import numpy as np
from compare import delta
from live import ACTIONS, Live
from policy import OUT, Policy, load, lookup
from sklearn.tree import DecisionTreeRegressor


class Tree:
    def __init__(self):
        train = load(60)
        with np.load(OUT / "cost.npz") as cost:
            self.c = np.array([float(cost[lookup(a)]) for a in ACTIONS])
        y = train["n"] + 0.25 * train["r"]
        self.model = DecisionTreeRegressor(
            max_depth=4, min_samples_leaf=120, random_state=42
        ).fit(train["x"][:, :5], y - y[:, 0, None])
        self.allowed = np.array(
            [
                ACTIONS.index(k)
                for k in ["ST", "ALS5", "ALS15", "ALS25", "ALS40", "DS", "B"]
            ]
        )
        self.routes = {}
        for price in [0, 0.001, 0.003, 0.006]:
            values = self.model.tree_.value[:, :, 0] - price * self.c
            self.routes[price] = self.allowed[values[:, self.allowed].argmax(1)]
        self.t = self.model.tree_

    def leaf(self, x):
        j = 0
        while self.t.children_left[j] >= 0:
            j = (
                self.t.children_left[j]
                if x[self.t.feature[j]] <= self.t.threshold[j]
                else self.t.children_right[j]
            )
        return j

    def pick(self, x, p):
        return ACTIONS[self.routes[p][self.leaf(x)]]

    def audit(self, w, s):
        d = load(w, s)
        u = np.arange(len(d["x"]))
        leaves = self.model.apply(d["x"][:, :5])
        np.testing.assert_array_equal(leaves, [self.leaf(x) for x in d["x"]])
        for price, plans in self.routes.items():
            a = plans[leaves]
            freq = np.bincount(a, minlength=len(ACTIONS))
            parts = []
            for k in ["n", "r"]:
                v = d[k][u, a]
                parts.extend(
                    [
                        round(v.mean(), 7),
                        delta(v - d[k][:, ACTIONS.index("B")]),
                        delta(v - d[k] @ (freq / len(u))),
                    ]
                )
            top = d["top"][u, a]
            print(
                "TREE",
                w,
                s,
                price,
                *parts,
                len(np.unique(top[top > 0])),
                sum(top[:, 0] < 0),
                *[f"{k}={v}" for k, v in zip(ACTIONS, freq) if v],
                flush=True,
            )


def bench(tree, p, w):
    live = Live(w)
    rng = np.random.default_rng(341)
    users = rng.choice(live.e.d.n, 512, replace=False)
    keys = ["B", "joint", "history", 0.001, 0.003, 0.006]
    data = load(w)

    def serve(i, k):
        start = time.thread_time_ns()
        t = time.perf_counter_ns()
        q = live.e.request(i)
        a = time.thread_time_ns()
        if isinstance(k, float):
            action = tree.pick(q[4], k)
            out = live.act(q, action)
        elif k == "B":
            out = live.act(q, "B")
            action = k
        else:
            out, action = p.serve(live, q, k)
        ids = live.e.d.ids[out]
        end = time.thread_time_ns()
        wall = time.perf_counter_ns() - t
        np.testing.assert_array_equal(
            np.pad(ids[:10], (0, max(0, 10 - len(ids))), constant_values=-1),
            data["top"][i, ACTIONS.index(action)],
        )
        return [end - start, end - a, wall]

    for i in users[:8]:
        for k in keys:
            serve(i, k)
    v = np.zeros((len(keys), len(users), 3))
    for j, i in enumerate(users):
        for m in rng.permutation(len(keys)):
            v[m, j] = serve(i, keys[m])
    v /= 1e6
    for k, vals in zip(keys, v):
        print(
            "EXTRA",
            w,
            k,
            len(users),
            *np.round(vals.mean(0), 5),
            round(np.percentile(vals[:, 2], 95), 5),
            delta(vals[:, 0] - v[0, :, 0]),
            delta(vals[:, 1] - v[0, :, 1]),
            flush=True,
        )


if __name__ == "__main__":
    tree = Tree()
    if "time" in sys.argv:
        p = Policy()
        for w in (70, 80):
            bench(tree, p, w)
    else:
        for w in (70, 80):
            for s in [42] if "primary" in sys.argv else [42, 17, 73]:
                tree.audit(w, s)
