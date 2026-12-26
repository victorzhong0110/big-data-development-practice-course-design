"""Fit quotas on the previous window. Dispatch from user history and stable ID only."""

import json
import sys
import time
from hashlib import blake2b
from pathlib import Path

import numpy as np
from budget import Budget
from common import Data
from decision import screen
from engine import loc
from evaluate import evaluate
from plans import load, locked, node, utility
from sklearn.tree import DecisionTreeRegressor
from timing import bench


def bucket(uid, salt):
    token = f"{salt}/{int(uid)}".encode()
    return int.from_bytes(blake2b(token, digest_size=8).digest(), "big")


class Fraction(Budget):
    def __init__(self, w):
        super().__init__(w)
        self.keys = ["locked", "free_margin", "budget", "sticky", "target"]
        self.salt = 42
        d = load(w - 10)
        x = d["x"][:, :5]
        start = time.thread_time()
        groups = {}
        for i, row in enumerate(x):
            j, o = node(self.t, row), locked(row)
            a = self.r[j]
            if self.v[j, a] - self.v[j, o] > 0.01:
                groups.setdefault((j, o), []).append(i)
        left = len(x) // 10 - sum(len(groups[g]) for g in self.allow)
        skipped = set(groups) - self.allow
        self.part = None
        if left and skipped:
            j, o = self.part = max(
                sorted(skipped), key=lambda g: self.v[g[0], self.r[g[0]]] - self.v[g]
            )
            ix = np.array(groups[self.part])
            assert 0 < left < len(ix)
            self.rate = left / len(ix)
            a = self.r[j]
            y = utility(d)
            # Within a fixed transition the cost penalty is constant.
            m = DecisionTreeRegressor(max_depth=2, min_samples_leaf=80, random_state=42)
            self.tree = m.fit(x[ix], y[ix, a] - y[ix, o]).tree_
            leaf = m.apply(x[ix])
            self.rates = {}
            for h in sorted(
                np.unique(leaf), key=lambda h: (-self.tree.value[h, 0, 0], h)
            ):
                size = int((leaf == h).sum())
                self.rates[h] = min(left, size) / size
                left -= min(left, size)
            assert left == 0
            print("PART", w, len(ix), self.rate, len(self.rates))
        print("EXTRA_MS", w, 1000 * (time.thread_time() - start))

    def pick_user(self, key, x, uid):
        if key not in ("sticky", "target"):
            return self.pick(key, x)
        o = locked(x)
        j = node(self.t, x)
        if (j, o) in self.allow:
            return int(self.r[j])
        if (j, o) != self.part:
            return o
        rate = self.rate if key == "sticky" else self.rates[node(self.tree, x)]
        return int(self.r[j]) if bucket(uid, self.salt) < int(rate * (1 << 64)) else o


def sensitivity(p, w):
    d = load(w)
    ids = Data(loc(w)).uid
    old = np.array([locked(x) for x in d["x"]])
    i = np.arange(len(ids))
    for k in ["sticky", "target"]:
        rows = []
        for salt in range(42, 106):
            p.salt = salt
            a = np.array(
                [p.pick_user(k, x, u) for x, u in zip(d["x"], ids, strict=True)]
            )
            ch = (d["top"][i, a] != d["top"][i, old]).any(1)
            n, b = d["n"][i, a], d["n"][i, old]
            rows.append(
                [
                    ch.mean(),
                    (n - b).mean(),
                    (d["r"][i, a] - d["r"][i, old]).mean(),
                    ((n == 0) & (b > 0)).sum(),
                ]
            )
        z = np.array(rows)
        print(
            "SALT",
            w,
            k,
            len(z),
            int((z[:, 0] > 0.1).sum()),
            *np.round(np.quantile(z, [0, 0.5, 1], axis=0).T.ravel(), 8),
        )
    p.salt = 42


if __name__ == "__main__":
    rows = []
    for w in (70, 80):
        p = Fraction(w)
        if sys.argv[1] == "time":
            bench(p, w)
        else:
            root = Path(sys.argv[1])
            table = {
                a[2]: list(map(float, a[5:]))
                for a in map(
                    str.split, (root / "fraction-time.log").read_text().splitlines()
                )
                if a and a[0] == "TIME" and int(a[1]) == w
            }
            for k, r in evaluate(w, p).items():
                r.update(cpu=table[k][5:], p95_ratio=table[k][4] / table["locked"][4])
                print("SCREEN", w, k, screen(r), screen(r, True))
                rows.append(r)
            sensitivity(p, w)
    if rows:
        (root / "fraction.json").write_text(
            json.dumps(rows, indent=2, allow_nan=False) + "\n"
        )
