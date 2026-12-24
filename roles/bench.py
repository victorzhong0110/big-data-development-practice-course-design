"""Time end-to-end, including conditional scoring. Check decisions and returned positions."""

import resource
import sys
import time

import numpy as np
from engine import best
from gate import read
from live import Live, compact
from policy import ACTIONS, Policy, load

ARMS = "old B ST ALS25 S DS PS PB oldGate mix quota lateOnly split guard split75 guard75 history joint late cheap".split()


def bench(w, count, reps, policy):
    live = Live(w)
    data = load(w)
    dst = read(w, "DST")["top"]
    rng = np.random.default_rng(341)
    sample = rng.choice(live.e.d.n, count, replace=False)

    def request(i, key):
        start = time.thread_time_ns()
        tick = time.perf_counter_ns()
        q = live.e.request(i)
        mid = time.perf_counter_ns()
        if key in ACTIONS or key == "old":
            out = live.act(q, key)
            a = "B" if key == "old" else key
        else:
            out, a = policy.serve(live, q, key)
        out = live.e.d.ids[out]
        end = time.perf_counter_ns()
        return (
            out,
            a,
            [time.thread_time_ns() - start, end - tick, mid - tick, end - mid],
        )

    for i in sample[:8]:
        for key in ARMS:
            request(i, key)
    for rep in range(reps):
        stats = {k: [] for k in ARMS}
        for i in rng.permutation(sample):
            ref = None
            for key in rng.permutation(ARMS).tolist():
                out, a, t = request(i, key)
                if key in ("old", "B"):
                    if ref is not None:
                        np.testing.assert_array_equal(out, ref)
                    ref = out
                if key not in ACTIONS and key != "old":
                    assert policy.choose(key, data["x"][i], data["ov"][i]) == a
                true = dst[i] if a == "DST" else data["top"][i, ACTIONS.index(a)]
                mis = np.sum(
                    np.pad(out[:10], (0, max(0, 10 - len(out))), constant_values=-1)
                    != true
                )
                assert len(out) == len(set(out)) <= 100
                stats[key].append([*t, mis])
        for k, v in stats.items():
            x = np.array(v)
            us = x[:, :4] / 1e3
            print(
                "TIME",
                w,
                rep,
                k,
                len(x),
                *np.round([*us.mean(0), *np.percentile(us[:, 1], [50, 95])], 2),
                x[:, 4].sum(),
                flush=True,
            )
    print("RSS", w, resource.getrusage(resource.RUSAGE_SELF).ru_maxrss, flush=True)
    # Isolate top-k algorithm, outside the end-to-end benchmark.
    timing = []
    for i in sample:
        z = live.e.aux(live.e.request(i), mask=1)[0]
        times = {}
        for k in rng.permutation(2):
            t = time.thread_time_ns()
            ids = (best if k == 0 else compact)(z)
            times[k] = (time.thread_time_ns() - t, ids)
        np.testing.assert_array_equal(times[0][1], times[1][1])
        timing.append([times[j][0] / 1000 for j in range(2)])
    print("SELECT", w, count, *np.round(np.mean(timing, axis=0), 2), flush=True)


if __name__ == "__main__":
    p = Policy()
    for w in sys.argv[3:]:
        bench(int(w), int(sys.argv[1]), int(sys.argv[2]), p)
