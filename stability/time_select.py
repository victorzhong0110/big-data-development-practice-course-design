"""Direct paired timing. Same Sticky router, no lean feature variant."""

import sys
import time
from pathlib import Path

import numpy as np
from fraction import Fraction
from plans import ACTIONS
from selector import Run, equal, request
from timing import ci_ratio


def run(w, root):
    p = Fraction(w)
    v = Run(w, root)
    d = v.raw.e.d
    rng = np.random.default_rng(614)
    sub = rng.choice(d.n, 512, replace=False)
    extra = set(sub)
    stats = np.zeros((5, d.n, 3))
    output = np.full((d.n, 100), -1, "i4")
    routes = np.empty(d.n, int)

    def one(i, k):
        engine = v.fast if k in (2, 3) else v.raw
        start = time.thread_time_ns()
        wall = time.perf_counter_ns()
        if k == 4:
            q = engine.e.request(i)
        else:
            q = (v.prepare if k & 1 else request)(engine.e, i, v.s)
        mid = time.thread_time_ns()
        a = p.pick_user("sticky", q[4], d.uid[i])
        ids = d.ids[engine.act(q, ACTIONS[a])]
        end = time.thread_time_ns()
        stats[k, i] = [end - start, time.perf_counter_ns() - wall, mid - start]
        return a, ids

    for i in sub[:10]:
        for k in range(5):
            one(i, k)
    for i in rng.permutation(d.n):
        ref = None
        for k in rng.permutation(5 if i in extra else [0, 3]):
            a, z = one(i, int(k))
            if ref is None:
                ref = z
                routes[i] = a
            else:
                equal(z, ref)
                assert a == routes[i]
        output[i, : len(ref)] = ref
    stats /= 1e6
    n, r, _ = d.metrics(output)
    head = output[:, :10]
    print(
        "QUALITY",
        w,
        d.n,
        round(n.mean(), 8),
        round(r.mean(), 8),
        len(np.unique(head[head >= 0])),
        int((head[:, 0] < 0).sum()),
        flush=True,
    )
    for part, idx, versions in [
        ("all", np.arange(d.n), [0, 3]),
        ("subset", sub, range(5)),
    ]:
        for k in versions:
            x = stats[k, idx]
            print(
                "TIME",
                w,
                part,
                k,
                len(idx),
                *np.round(
                    [
                        *x.mean(0),
                        np.percentile(x[:, 1], 95),
                        *ci_ratio(x[:, 0], stats[0, idx, 0]),
                    ],
                    7,
                ),
                flush=True,
            )
    print("ORIGINAL", w, *np.round(ci_ratio(stats[3, sub, 0], stats[4, sub, 0]), 7))
    for a in np.unique(routes):
        x, y = stats[[0, 3]][:, routes == a, 0]
        print(
            "ARM",
            w,
            ACTIONS[a],
            len(x),
            *np.round([x.mean(), y.mean(), *ci_ratio(y, x)], 7),
            flush=True,
        )


if __name__ == "__main__":
    root = Path(sys.argv[1])
    for w in (70, 80):
        if not any(
            s.startswith(f"PASS {w} ")
            for s in (root / "verify.log").read_text().splitlines()
        ):
            raise ValueError("run verification")
        run(w, root)
