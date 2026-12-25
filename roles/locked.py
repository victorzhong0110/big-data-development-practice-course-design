"""Same runtime, current scores, compare locked and refitted routing on identical requests."""

import time

import numpy as np
from compare import delta
from live import Live
from stability import first
from tiny import ACTIONS, Tree, load


def run(w):
    tree = Tree()
    live = Live(w)
    d = load(w)
    rng = np.random.default_rng(341)
    sample = rng.choice(live.e.d.n, 512, replace=False)

    def one(i, k):
        t = time.thread_time_ns()
        start = time.perf_counter_ns()
        q = live.e.request(i)
        stage = time.thread_time_ns()
        a = "B" if k == 0 else first(q[4]) if k == 1 else tree.pick(q[4], 0.003)
        out = live.e.d.ids[live.act(q, a)]
        end = time.thread_time_ns()
        wall = time.perf_counter_ns() - start
        np.testing.assert_array_equal(
            np.pad(out[:10], (0, max(0, 10 - len(out))), constant_values=-1),
            d["top"][i, ACTIONS.index(a)],
        )
        return end - t, end - stage, wall

    for i in sample[:8]:
        for k in range(3):
            one(i, k)
    v = np.zeros((3, len(sample), 3))
    for j, i in enumerate(sample):
        for k in rng.permutation(3).tolist():
            v[k, j] = one(i, k)
    v /= 1e6
    for name, z in zip(["B", "locked", "refit"], v):
        print(
            "LOCK",
            w,
            name,
            len(sample),
            *np.round(z.mean(0), 5),
            round(np.percentile(z[:, 2], 95), 5),
            delta(z[:, 0] - v[0, :, 0]),
            delta(z[:, 1] - v[0, :, 1]),
            flush=True,
        )


if __name__ == "__main__":
    for w in (70, 80):
        run(w)
