"""Allocate a 10% switch budget by training-only leaf / incumbent groups."""

import json
import sys
import time
from pathlib import Path

import numpy as np
from decision import screen
from evaluate import evaluate
from plans import Plans, fit, load, locked, node
from timing import bench


class Budget(Plans):
    def __init__(self, w):
        super().__init__()
        self.keys = ["locked", "free_margin", "budget"]
        d = load(w - 10)
        start = time.thread_time()
        m, r, v = fit(d, np.arange(len(d["x"])), self.cost)
        self.t, self.r, self.v = m.tree_, r, v
        left = len(d["x"]) // 10
        self.allow = set()
        groups, counts = np.unique(
            [(node(self.t, x), locked(x)) for x in d["x"]], axis=0, return_counts=True
        )
        for gain, j, o, n in sorted(
            ((v[j, r[j]] - v[j, o], j, o, n) for (j, o), n in zip(groups, counts)),
            reverse=True,
        ):
            if gain > 0.01 and n <= left:
                left -= n
                self.allow.add((int(j), int(o)))
        print(
            "ALLOC",
            w,
            len(d["x"]),
            len(self.allow),
            len(d["x"]) // 10 - left,
            1000 * (time.thread_time() - start),
        )

    def pick(self, key, x):
        o = locked(x)
        if key == "locked":
            return o
        j = node(self.t, x)
        a = int(self.r[j])
        if key == "budget":
            return a if (j, o) in self.allow else o
        return a if self.v[j, a] - self.v[j, o] > 0.01 else o


if __name__ == "__main__":
    rows = []
    for w in (70, 80):
        p = Budget(w)
        if sys.argv[1] == "time":
            bench(p, w)
        else:
            root = Path(sys.argv[1])
            table = {
                a[2]: list(map(float, a[5:]))
                for a in map(
                    str.split, (root / "budget-time.log").read_text().splitlines()
                )
                if a and a[0] == "TIME" and int(a[1]) == w
            }
            for k, r in evaluate(w, p).items():
                r.update(cpu=table[k][5:], p95_ratio=table[k][4] / table["locked"][4])
                print("SCREEN", w, k, screen(r), screen(r, True))
                rows.append(r)
    if rows:
        (root / "budget.json").write_text(
            json.dumps(rows, indent=2, allow_nan=False) + "\n"
        )
