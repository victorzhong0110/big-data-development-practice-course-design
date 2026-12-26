"""Decompose decision overhead and paired path savings using discordant requests."""

import sys
import time
from pathlib import Path

import numpy as np
from evaluate import paired
from fraction import load
from live import ACTIONS, Live
from work_rank import Work


def run(root):
    p = Work(root)
    d = load(80)
    live = Live(80)
    rng = np.random.default_rng(274)
    n = len(p.ids)
    keys = ("sticky", "likes", "cal")
    choices = np.array(
        [
            [p.pick_user(k, x, u) for x, u in zip(d["x"], p.ids, strict=True)]
            for k in keys
        ]
    )
    ix = np.flatnonzero((choices[1:] != choices[0]).any(0))
    j, o = p.part
    a = int(p.r[j])
    assert set(ix) <= set(p.ix)
    print("DISAGREE", len(ix), int((choices[1] != choices[2]).sum()))
    costs = np.zeros((3, n, 6))
    for rep in range(6):
        for i in rng.permutation(n):
            x, u = d["x"][i], p.ids[i]
            for k in rng.permutation(3):
                name = keys[k]
                start = time.thread_time_ns()
                v = p.pick_user(name, x, u)
                costs[k, i, rep] = (time.thread_time_ns() - start) / 1e6
                assert v == choices[k, i]
    delta = np.zeros((n, 6))
    order = rng.integers(2, size=n)

    def arm(q, b):
        start = time.thread_time_ns()
        ids = live.e.d.ids[live.act(q, ACTIONS[b])]
        ms = (time.thread_time_ns() - start) / 1e6
        np.testing.assert_array_equal(
            np.pad(ids[:10], (0, max(0, 10 - len(ids))), constant_values=-1),
            d["top"][q[0], b],
        )
        return ms

    for i in ix[:10]:
        q = live.e.request(i)
        arm(q, a)
        arm(q, o)
    for rep in range(6):
        for i in rng.permutation(ix):
            q = live.e.request(i)
            if (order[i] + rep) % 2:
                delta[i, rep] = arm(q, o) - arm(q, a)
            else:
                delta[i, rep] = -arm(q, a) + arm(q, o)
    for l, k in [(0, 1), (0, 2), (1, 2)]:
        diff = (choices[k] == a).astype(int) - (choices[l] == a).astype(int)
        path = delta * diff[:, None]
        dispatch = costs[l] - costs[k]
        savings = path + dispatch
        quality = [
            d[q][np.arange(n), choices[k]] - d[q][np.arange(n), choices[l]]
            for q in ("n", "r")
        ]
        parts = [path.mean(1), dispatch.mean(1), savings.mean(1), *quality]
        print(
            "CROSS",
            keys[l],
            keys[k],
            *np.round(paired(np.column_stack(parts)).ravel(), 8),
        )
        print("SIX", keys[l], keys[k], *np.round(savings.mean(0), 8))


if __name__ == "__main__":
    run(Path(sys.argv[1]))
