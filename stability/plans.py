"""Update policies. All online choices depend only on pre-request history."""

import time

import numpy as np
from policy import OUT, lookup
from sklearn.tree import DecisionTreeRegressor
from tiny import ACTIONS, load

from stability import first

ID = {k: i for i, k in enumerate(ACTIONS)}
OPTIONS = np.array(
    [ID[k] for k in ("ST", "ALS5", "ALS15", "ALS25", "ALS40", "DS", "B")]
)


def locked(x):
    return ID[first(x)]


def utility(d):
    return d["n"] + 0.25 * d["r"]


def fit(d, idx, cost):
    y = utility(d)
    m = DecisionTreeRegressor(max_depth=4, min_samples_leaf=120, random_state=42).fit(
        d["x"][idx, :5], (y - y[:, 0, None])[idx]
    )
    value = m.tree_.value[:, :, 0] - 0.003 * cost
    return m, OPTIONS[value[:, OPTIONS].argmax(1)], value


def node(t, x):
    j = 0
    while t.children_left[j] >= 0:
        j = int(
            t.children_left[j]
            if float(x[t.feature[j]]) <= t.threshold[j]
            else t.children_right[j]
        )
    return j


def rbo(a, b, p=0.9):
    """Equal length extrapolated RBO, normalize shorter prefixes by longer valid count."""
    hit = (a[:, :, None] == b[:, None, :]) & (a[:, :, None] >= 0)
    counts = hit.cumsum(1).cumsum(2).diagonal(axis1=1, axis2=2)
    length = np.maximum((a >= 0).cumsum(1), (b >= 0).cumsum(1))
    agreement = np.divide(
        counts, length, out=np.ones_like(length, dtype=float), where=length > 0
    )
    weights = (1 - p) * p ** np.arange(a.shape[1])
    weights[-1] += p ** a.shape[1]
    return agreement @ weights


def batch(m, r, d):
    return r[m.apply(d["x"][:, :5])]


def train_transition(d, old, new, cost, log):
    allow = set()
    for o, j in sorted(set(zip(old.tolist(), new.tolist()))):
        if o == j:
            continue
        ix = (old == o) & (new == j)
        v = utility(d)[ix]
        delta = v[:, j] - v[:, o] - 0.003 * (cost[j] - cost[o])
        lower = (
            delta.mean() - 1.96 * delta.std(ddof=1) / np.sqrt(len(delta))
            if len(delta) > 1
            else -np.inf
        )
        if ix.sum() >= 80 and lower > 0:
            allow.add((o, j))
        if log:
            print(
                "EDGE",
                ACTIONS[o],
                ACTIONS[j],
                ix.sum(),
                round(delta.mean(), 7),
                round(lower, 7),
                int((o, j) in allow),
            )
    return allow


class Plans:
    def __init__(self, log=False):
        self.keys = ["locked", "refit", "fee", "head", "vote", "margin"]
        with np.load(OUT / "cost.npz") as c:
            self.cost = np.array([float(c[lookup(a)]) for a in ACTIONS])
        d = load(60)
        start = time.thread_time()
        self.m, self.r, v = fit(d, np.arange(len(d["x"])), self.cost)
        self.t = self.m.tree_
        if log:
            print("TRAIN_CPU_MS", "refit", 1000 * (time.thread_time() - start))
        start = time.thread_time()
        self.maps = {}
        old = np.array(list(map(locked, d["x"])))
        leaf = self.m.apply(d["x"][:, :5])
        for k in ("fee", "head", "margin"):
            self.maps[k] = np.tile(self.r[:, None], (1, len(ACTIONS)))
        for j in np.unique(leaf):
            for o in np.unique(old):
                i = (leaf == j) & (old == o)
                self.maps["fee"][j, o] = (
                    o if v[j, self.r[j]] - v[j, o] <= 0.003 else self.r[j]
                )
                self.maps["margin"][j, o] = (
                    o if v[j, self.r[j]] - v[j, o] <= 0.01 else self.r[j]
                )
                self.maps["head"][j, o] = o
                if i.sum() >= 30:
                    loss = np.array(
                        [
                            1 - rbo(d["top"][i, o], d["top"][i, a]).mean()
                            for a in OPTIONS
                        ]
                    )
                    score = v[j, OPTIONS] - 0.01 * loss - 0.001 * (OPTIONS != o)
                    self.maps["head"][j, o] = OPTIONS[score.argmax()]
        if log:
            print("TRAIN_CPU_MS", "policy_tables", 1000 * (time.thread_time() - start))
        start = time.thread_time()
        rng = np.random.default_rng(960)
        self.bag = []
        for _ in range(32):
            m, r, _ = fit(d, rng.integers(len(old), size=len(old)), self.cost)
            self.bag.append((m.tree_, r))
        if log:
            print("TRAIN_CPU_MS", "bag", 1000 * (time.thread_time() - start))

    def forward(self, log=False):
        d = load(70)
        old = np.array(list(map(locked, d["x"])))
        new = batch(self.m, self.r, d)
        start = time.thread_time()
        self.allow = train_transition(d, old, new, self.cost, log)
        m, self.rr, _ = fit(d, np.arange(len(old)), self.cost)
        self.rolling = m.tree_
        if log:
            print(
                "TRAIN_CPU_MS",
                "transition_and_rolling",
                1000 * (time.thread_time() - start),
            )
        self.keys.extend(["evidence", "rolling"])

    def pick(self, key, x):
        if key == "locked":
            return locked(x)
        if key == "rolling":
            return int(self.rr[node(self.rolling, x)])
        j = node(self.t, x)
        a = int(self.r[j])
        if key == "refit":
            return a
        o = locked(x)
        if a == o and key != "head":
            return a
        if key in self.maps:
            return int(self.maps[key][j, o])
        if key == "vote":
            return a if sum(r[node(t, x)] == a for t, r in self.bag) >= 24 else o
        if key == "evidence":
            return a if (o, a) in self.allow else o
        raise ValueError(key)
