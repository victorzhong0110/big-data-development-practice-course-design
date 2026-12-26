"""Measure both paths on every member of the partially filled group, excluding dispatch."""

import time

import numpy as np
from fraction import Fraction, load, locked, node
from live import ACTIONS, Live
from timing import ci_ratio


def run():
    p = Fraction(80)
    d = load(80)
    live = Live(80)
    j, o = p.part
    a = p.r[j]
    ix = np.array(
        [i for i, x in enumerate(d["x"]) if (node(p.t, x), locked(x)) == p.part]
    )
    rng = np.random.default_rng(239)
    cpu = np.zeros((len(ix), 2, 3))
    wall = np.zeros_like(cpu)

    def one(i, b):
        t = time.thread_time_ns()
        w = time.perf_counter_ns()
        q = live.e.request(i)
        ids = live.e.d.ids[live.act(q, ACTIONS[b])]
        seconds = time.perf_counter_ns() - w
        used = time.thread_time_ns() - t
        np.testing.assert_array_equal(
            np.pad(ids[:10], (0, max(0, 10 - len(ids))), constant_values=-1),
            d["top"][i, b],
        )
        return used / 1e6, seconds / 1e6

    for i in ix[:10]:
        one(i, o)
        one(i, a)
    for rep in range(3):
        for h in rng.permutation(len(ix)):
            for k in rng.permutation(2):
                cpu[h, k, rep], wall[h, k, rep] = one(ix[h], (o, a)[k])
    for key in ["all", "sticky", "target"]:
        take = np.array(
            [
                key == "all" or p.pick_user(key, d["x"][i], live.e.d.uid[i]) == a
                for i in ix
            ]
        )
        x, y = cpu[take].mean(2).T
        print(
            "ROUTE",
            ACTIONS[o],
            ACTIONS[a],
            key,
            len(x),
            *np.round(
                [
                    x.mean(),
                    y.mean(),
                    *ci_ratio(y, x),
                    *np.percentile(wall[take], 95, axis=(0, 2)),
                    (x - y).sum() / len(d["x"]),
                ],
                7,
            ),
        )


if __name__ == "__main__":
    run()
