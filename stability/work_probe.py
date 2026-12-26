"""Paired action-only profiling. Save individual records in the private work directory."""

import sys
import time
from pathlib import Path

import numpy as np
from fraction import Fraction, load
from live import ACTIONS, Live
from measure import cohort


def count_work(e, ix):
    # One offset difference per row, and nonnegative entries before the padding.
    start = time.thread_time_ns()
    degree = np.count_nonzero(e.near >= 0, axis=1)
    freq = np.diff(e.post.indptr)
    build = (time.thread_time_ns() - start) / 1e6
    start = time.thread_time_ns()
    rows = []
    for i in ix:
        u = e.d.eval[i]
        sl = slice(*e.d.seen.indptr[u : u + 2])
        liked = e.d.m[sl][e.d.r[sl] >= 4]
        tags = e.prof.indices[slice(*e.prof.indptr[i : i + 2])]
        rows.append([degree[liked].sum(), freq[tags].sum(), len(liked), len(tags)])
    x = np.asarray(rows)
    elapsed = (time.thread_time_ns() - start) / 1e6
    assert not np.any((e.near[:, :-1] < 0) & (e.near[:, 1:] >= 0))
    return x, build, elapsed


def run(w, out):
    p = Fraction(80)
    d = load(w)
    ix = cohort(p, d)
    live = Live(w)
    e = live.e
    x, build, elapsed = count_work(e, ix)
    print(
        "COUNTS",
        w,
        len(ix),
        e.n,
        round(build, 5),
        round(elapsed, 5),
        *np.quantile(x, [0, 0.5, 1], axis=0).T.ravel(),
    )
    j, o = p.part
    a = p.r[j]
    assert (ACTIONS[o], ACTIONS[a]) == ("B", "ST")
    rng = np.random.default_rng(711)
    times = np.zeros((len(ix), 3, 3))
    for rep in (-1, 0, 1, 2):
        for h in range(10) if rep < 0 else rng.permutation(len(ix)):
            i = ix[h]
            start = time.thread_time_ns()
            q = e.request(i)
            times[h, 0, rep] = (time.thread_time_ns() - start) / 1e6
            assert x[h, 2] == len(q[2])
            for k in rng.permutation(2):
                b = (o, a)[k]
                start = time.thread_time_ns()
                ids = e.d.ids[live.act(q, ACTIONS[b])]
                times[h, k + 1, rep] = (time.thread_time_ns() - start) / 1e6
                np.testing.assert_array_equal(
                    np.pad(ids[:10], (0, max(0, 10 - len(ids))), constant_values=-1),
                    d["top"][i, b],
                )
        print("ROUND", w, rep, flush=True)
    print("MS", w, *np.round(times.mean(0).ravel(), 6))
    np.savez(out / f"probe{w}.npz", ix=ix, x=x, t=times)


if __name__ == "__main__":
    for w in (70, 80):
        run(w, Path(sys.argv[1]))
