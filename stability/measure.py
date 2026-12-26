"""Collect private paired route labels for a transfer, excluding dispatch."""

import sys
import time
from pathlib import Path

import numpy as np
from fraction import Fraction, load, locked, node
from live import ACTIONS, Live


def cohort(p, d):
    return np.array(
        [i for i, x in enumerate(d["x"]) if (node(p.t, x), locked(x)) == p.part]
    )


def measure(w, out):
    p = Fraction(80)
    d = load(w)
    live = Live(w)
    j, o = p.part
    a = p.r[j]
    assert (ACTIONS[o], ACTIONS[a]) == ("B", "ST")
    ix = cohort(p, d)
    rng = np.random.default_rng(917)
    t = np.empty((len(ix), 2, 3))

    def one(i, b):
        start = time.thread_time_ns()
        q = live.e.request(i)
        ids = live.e.d.ids[live.act(q, ACTIONS[b])]
        cost = (time.thread_time_ns() - start) / 1e6
        np.testing.assert_array_equal(
            np.pad(ids[:10], (0, max(0, 10 - len(ids))), constant_values=-1),
            d["top"][i, b],
        )
        return cost

    for i in ix[:10]:
        one(i, o)
        one(i, a)
    for rep in range(3):
        for h in rng.permutation(len(ix)):
            for k in rng.permutation(2):
                t[h, k, rep] = one(ix[h], (o, a)[k])
    np.savez(out / f"private-{w}.npz", ix=ix, t=t)
    print("MEASURE", w, len(ix), *np.round(t.mean(0).ravel(), 6), flush=True)


if __name__ == "__main__":
    for w in (70, 80):
        measure(w, Path(sys.argv[1]))
