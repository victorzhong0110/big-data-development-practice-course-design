"""Selection alone on real score vectors, alternating which selector goes first."""

import sys
import time
from collections import defaultdict
from pathlib import Path

import numpy as np
from fraction import Fraction
from live import MASK
from plans import ACTIONS
from selector import Run, best, bind, compact, equal, request
from timing import ci_ratio


def run(w, root):
    p = Fraction(w)
    v = Run(w, root)
    e = v.raw.e
    rng = np.random.default_rng(907)
    rows = defaultdict(list)

    def measure(name, z):
        primary = name == "W"
        fns = (best, v.select.primary) if primary else (compact, v.select.aux)
        costs = np.zeros(2)
        start = int(rng.integers(2))
        for r in range(4):
            a = (start + r) % 2
            out = []
            for k in (a, 1 - a):
                fn = fns[k]
                t = time.thread_time_ns()
                ids = fn(z)
                costs[k] += time.thread_time_ns() - t
                out.append(ids)
            equal(*out)
        rows[name].append(costs / 4e6)
        return out[0]

    prepare = bind(request, best=lambda z: measure("W", z))
    for i in rng.choice(e.d.n, 512, replace=False):
        q = prepare(e, i, v.s)
        arm = ACTIONS[p.pick_user("sticky", q[4], e.d.uid[i])]
        mask = MASK.get(arm, 2 if arm.startswith("ALS") else 0)
        if mask:
            for j, z in enumerate(e.aux(q, mask=mask)):
                if mask & (1 << j):
                    measure("DST"[j], z)
    for name, data in sorted(rows.items()):
        x, y = np.asarray(data).T
        print(
            "SELECT",
            w,
            name,
            len(x),
            *np.round([x.mean(), y.mean(), *ci_ratio(y, x), (x - y).sum() / 512], 8),
            flush=True,
        )


if __name__ == "__main__":
    for w in (70, 80):
        run(w, Path(sys.argv[1]))
