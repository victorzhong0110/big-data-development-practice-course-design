"""Post-hoc repeat of the two changed stages on the short-history cohort."""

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
    raw = Live(w)
    lean = object.__new__(Lean)
    lean.__dict__ = raw.__dict__.copy()
    s = Stream(root)
    d = raw.e.d
    sample = np.flatnonzero(d.cnt <= 50)
    rng = np.random.default_rng(287)
    times = np.empty((len(sample), 2, 4, 2))
    first = rng.integers(2, size=len(sample))
    for r in range(-1, 4):
        for j in range(10) if r < 0 else rng.permutation(len(sample)):
            i = sample[j]
            result = []
            for k in ((first[j] + r) % 2, 1 - (first[j] + r) % 2):
                engine = lean if k else raw
                start = time.thread_time_ns()
                q = request(engine.e, i, s) if k else engine.e.request(i)
                prepared = time.thread_time_ns()
                a = p.pick_user("sticky", q[4], d.uid[i])
                ids = d.ids[engine.act(q, ACTIONS[a])]
                end = time.thread_time_ns()
                times[j, k, r] = [prepared - start, end - start]
                result.append(ids)
            equal(*result)
    times /= 1e6
    for key, mask in [("short", d.cnt[sample] <= 20), ("mid", d.cnt[sample] > 20)]:
        for j in (0, 1):
            v = times[mask, :, :, j]
            x, y = v.mean(2).T
            print(
                "SHORT",
                w,
                key,
                j,
                len(x),
                *np.round(
                    [
                        x.mean(),
                        y.mean(),
                        *ci_ratio(y, x),
                        *(v[:, 1].mean(0) / v[:, 0].mean(0) - 1),
                    ],
                    7,
                ),
                flush=True,
            )


if __name__ == "__main__":
    for w in (70, 80):
        run(w, Path(sys.argv[1]))
