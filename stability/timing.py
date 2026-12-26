"""Paired warm requests including routing, scoring and top-list construction."""

import resource
import time

import numpy as np
from live import Live
from plans import ACTIONS, Plans, load


def ci_ratio(x, y):
    rng = np.random.default_rng(113)
    v = []
    for _ in range(20):
        ix = rng.integers(len(x), size=(100, len(x)))
        v.extend(x[ix].mean(1) / y[ix].mean(1) - 1)
    return [x.mean() / y.mean() - 1, *np.quantile(v, [0.025, 0.975])]


def bench(p, w, size=512, reps=2):
    live = Live(w)
    d = load(w)
    rng = np.random.default_rng(341)
    sample = rng.choice(live.e.d.n, size, replace=False)

    def one(i, key):
        t = time.thread_time_ns()
        start = time.perf_counter_ns()
        q = live.e.request(i)
        t0 = time.thread_time_ns()
        a = (
            p.pick_user(key, q[4], live.e.d.uid[i])
            if hasattr(p, "pick_user")
            else p.pick(key, q[4])
        )
        t1 = time.thread_time_ns()
        ids = live.e.d.ids[live.act(q, ACTIONS[a])]
        end = time.thread_time_ns()
        wall = time.perf_counter_ns() - start
        assert np.array_equal(
            np.pad(ids[:10], (0, max(0, 10 - len(ids))), constant_values=-1),
            d["top"][i, a],
        )
        return end - t, wall, t1 - t0, end - t0

    for i in sample[:10]:
        for k in p.keys:
            one(i, k)
    stats = np.zeros((len(p.keys), size, reps, 4))
    for r in range(reps):
        for j in rng.permutation(size):
            for h in rng.permutation(len(p.keys)):
                stats[h, j, r] = one(sample[j], p.keys[h])
        print("ROUND", w, r, size, flush=True)
    stats /= 1e6
    for k, t in zip(p.keys, stats):
        mean = t.mean(axis=(0, 1))
        print(
            "TIME",
            w,
            k,
            size,
            reps,
            *np.round(
                [
                    *mean,
                    np.percentile(t[:, :, 1], 95),
                    *ci_ratio(t[:, :, 0].mean(1), stats[0, :, :, 0].mean(1)),
                ],
                7,
            ),
            flush=True,
        )
    print("RSS", w, resource.getrusage(resource.RUSAGE_SELF).ru_maxrss, flush=True)
    return stats


if __name__ == "__main__":
    p = Plans()
    bench(p, 70)
    p.forward()
    bench(p, 80)
