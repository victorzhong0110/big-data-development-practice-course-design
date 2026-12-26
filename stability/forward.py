"""Post-hoc t70 -> t80 trial with the archived locked router's first split."""

import json
import sys
import time
from pathlib import Path

import numpy as np
from decision import screen
from evaluate import evaluate
from plans import OPTIONS, Plans, fit, load, locked, node, utility
from sklearn.tree import DecisionTreeRegressor
from timing import bench


class Forward(Plans):
    def __init__(self):
        super().__init__()
        self.keys = ["locked", "rolling", "rolling_margin", "fixed", "fixed_margin"]
        d = load(70)
        start = time.thread_time()
        m, r, v = fit(d, np.arange(len(d["x"])), self.cost)
        self.free = m.tree_, r, v
        print("FREE_MS", 1000 * (time.thread_time() - start))
        start = time.thread_time()
        self.parts = {}
        y = utility(d)
        for left in [False, True]:
            g = (d["x"][:, 2] <= 136.106) == left
            m = DecisionTreeRegressor(
                random_state=42, max_depth=3, min_samples_leaf=120
            ).fit(d["x"][g, :5], (y - y[:, 0, None])[g])
            v = m.tree_.value[:, :, 0] - 0.003 * self.cost
            self.parts[left] = m.tree_, OPTIONS[v[:, OPTIONS].argmax(1)], v
        print("FIXED_MS", 1000 * (time.thread_time() - start))

    def pick(self, key, x):
        if key == "locked":
            return locked(x)
        t, r, v = self.parts[x[2] <= 136.106] if key.startswith("fixed") else self.free
        j = node(t, x)
        a = int(r[j])
        if key.endswith("margin"):
            o = locked(x)
            if v[j, a] - v[j, o] <= 0.01:
                return o
        return a


if __name__ == "__main__":
    p = Forward()
    if sys.argv[1] == "time":
        bench(p, 80)
    else:
        root = Path(sys.argv[1])
        table = {
            a[2]: list(map(float, a[5:]))
            for a in map(
                str.split, (root / "forward-time.log").read_text().splitlines()
            )
            if a and a[0] == "TIME"
        }
        rows = evaluate(80, p)
        for k, r in rows.items():
            r.update(cpu=table[k][5:], p95_ratio=table[k][4] / table["locked"][4])
            print("SCREEN", k, screen(r), screen(r, True))
        (root / "forward.json").write_text(
            json.dumps(list(rows.values()), indent=2, allow_nan=False) + "\n"
        )
