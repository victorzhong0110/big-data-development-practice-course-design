"""Interleaved in-process scoring. Include model calls, dispatch, sorting and ID mapping."""

import resource
import sys
import time

import lightgbm as lgb
import numpy as np
from engine import ROOT, Engine
from gate import Gate, read
from ranking import columns

clock = time.perf_counter_ns
cpu = time.thread_time_ns


def run(w, size, reps, budget=50):
    e = Engine(w)
    gates = {k: Gate(k) for k in ["history", "primary", "probe"]}
    models = {
        k: lgb.Booster(model_file=str(ROOT / (k + ".txt")))
        for k in ["base", "ST", "DST", "s128", "s1024", "full"]
    }
    cols = {k: columns(k) for k in models}
    rng = np.random.default_rng(341)
    users = rng.choice(e.d.n, size, replace=False)
    arms = ["W", *models, "globalW", *gates, "random"]
    if budget != 50:
        arms = ["full", "primary", "history", "probe"]
    ctx = read(w, "local")["ctx"]
    expand = {
        k: (g.batch(ctx) >= g.cut[budget]) | (ctx[:, 5] == 0) for k, g in gates.items()
    }
    rand = np.zeros(e.d.n, bool)
    rand[users] = rng.permutation(expand["primary"][users])
    refs = {k: read(w, k)["top"] for k in [*models, "globalW"]}

    def serve(i, k):
        start = cpu()
        t = clock()
        q = e.request(i)
        a = clock()
        cached = None
        if k in gates:
            g = gates[k]
            z = q[4] if k == "history" else e.context(q)
            if k == "probe":
                cached = e.local(q)
                z = np.r_[z, cached[2]]
            k = "full" if not len(q[5]) or g.value(z) >= g.cut[budget] else "DST"
        elif k == "random":
            k = "full" if rand[i] else "DST"
        b = clock()
        if k in ["full", "globalW"]:
            ids, x = e.full(q, restrict=k == "globalW")
            k = "full"
        elif k in ("base", "W"):
            ids = q[5]
            if k == "base":
                x = e.common(q, ids, np.arange(1, len(ids) + 1))
        else:
            ids, x, _ = cached or e.local(
                q, {"s128": 128, "s1024": 1024}.get(k, 0), 6 if k == "ST" else 7
            )
            x = np.ascontiguousarray(x[:, cols[k]])
        c = clock()
        if k != "W" and len(ids):
            scores = models[k].predict(x, num_threads=1)
            ids = ids[np.lexsort((ids, -scores))[:100]]
        out = e.d.ids[ids]
        end = clock()
        return out, [cpu() - start, end - t, a - t, b - a, c - b, end - c], k

    for i in users[:10]:
        for arm in arms:
            serve(i, arm)
    for rep in range(reps):
        results = {k: [] for k in arms}
        for i in rng.permutation(users):
            for arm in rng.permutation(arms).tolist():
                out, t, k = serve(i, arm)
                if arm in gates:
                    assert expand[arm][i] == (k == "full")
                ref = (
                    refs[arm if arm == "globalW" else k][i]
                    if k != "W"
                    else e.d.ids[e.request(i)[5]][:10]
                )
                mismatch = (
                    (
                        np.pad(out[:10], (0, max(0, 10 - len(out))), constant_values=-1)
                        != ref
                    ).sum()
                    if len(ref) == 10
                    else int(len(out) != len(ref))
                )
                results[arm].append([*t, int(k == "full"), mismatch])
        for arm, rows in results.items():
            v = np.array(rows)
            us = v[:, :6] / 1000
            print(
                "TIME" if budget == 50 else f"TIME{budget}",
                w,
                rep,
                arm,
                len(v),
                *np.round(
                    [
                        *us.mean(0),
                        *np.percentile(us[:, 1], [50, 95]),
                        np.percentile(us[:, 0], 95),
                    ],
                    2,
                ),
                *v[:, 6:].sum(0),
                flush=True,
            )
    print("RSS_KiB", w, resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)


if __name__ == "__main__":
    run(*map(int, sys.argv[1:]))
