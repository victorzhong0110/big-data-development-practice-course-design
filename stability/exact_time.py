"""Time full Sticky, independently preparing every request in randomized order."""

import sys
import time
from pathlib import Path

import numpy as np
from exact import Lean, Live, Stream, equal, request
from fraction import Fraction
from plans import ACTIONS
from timing import ci_ratio


def run(w, root):
    p = Fraction(w)
    s = Stream(root)
    raw = Live(w)
    opt = object.__new__(Lean)
    opt.__dict__ = raw.__dict__.copy()
    d = raw.e.d
    n = d.n
    rng = np.random.default_rng(725)
    sample = rng.choice(n, 512, replace=False)
    extra = set(sample)
    stats = np.zeros((4, n, 3))
    output = np.full((n, 100), -1, "i4")

    def one(i, k):
        engine = opt if k & 2 else raw
        start = time.thread_time_ns()
        wall = time.perf_counter_ns()
        q = request(engine.e, i, s) if k & 1 else engine.e.request(i)
        prepared = time.thread_time_ns()
        a = p.pick_user("sticky", q[4], d.uid[i])
        ids = d.ids[engine.act(q, ACTIONS[a])]
        end = time.thread_time_ns()
        elapsed = time.perf_counter_ns() - wall
        stats[k, i] = (end - start, elapsed, prepared - start)
        return ids

    for i in sample[:10]:
        for k in range(4):
            one(i, k)
    for i in rng.permutation(n):
        ref = None
        for k in rng.permutation(4 if i in extra else [0, 3]):
            v = one(i, int(k))
            if ref is None:
                ref = v
            else:
                equal(ref, v)
        output[i, : len(ref)] = ref
    stats /= 1e6
    ndcg, recall, _ = d.metrics(output)
    head = output[:, :10]
    print(
        "QUALITY",
        w,
        n,
        round(ndcg.mean(), 8),
        round(recall.mean(), 8),
        len(np.unique(head[head >= 0])),
        int((head[:, 0] < 0).sum()),
        flush=True,
    )
    for part, ks, ix in [("all", [0, 3], np.arange(n)), ("subset", range(4), sample)]:
        for k in ks:
            a = stats[k, ix]
            print(
                "TIME",
                w,
                part,
                k,
                len(ix),
                *np.round(
                    [
                        *a.mean(0),
                        np.percentile(a[:, 1], 95),
                        *ci_ratio(a[:, 0], stats[0, ix, 0]),
                    ],
                    7,
                ),
                flush=True,
            )
    cuts = np.digitize(np.array([raw.e.d.cnt[i] for i in range(n)]), [21, 51, 201, 501])
    for b in range(5):
        ix = np.flatnonzero(cuts == b)
        if len(ix):
            print(
                "HISTORY",
                w,
                b,
                len(ix),
                *np.round(
                    [
                        stats[0, ix, 0].mean(),
                        stats[3, ix, 0].mean(),
                        *ci_ratio(stats[3, ix, 0], stats[0, ix, 0]),
                    ],
                    7,
                ),
                flush=True,
            )


if __name__ == "__main__":
    root = Path(sys.argv[1])
    for w in (70, 80):
        if not any(
            line.startswith(f"PASS {w} ")
            for line in (root / "verify.log").read_text().splitlines()
        ):
            raise ValueError("verify first")
        run(w, root)
