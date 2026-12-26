"""Four-way paired replay. No shared candidate lists, no t90."""

import sys
import time
from pathlib import Path

import numpy as np
from dispatch import MODES, Dispatch, freeze
from fraction import Fraction
from plans import ACTIONS, load
from selector import Run, equal, request
from timing import ci_ratio


def run(w, root):
    p = Fraction(w)
    v = Run(w, root)
    e = v.raw.e
    d = e.d
    arrays = freeze(e)
    arms = load(w)
    engines = [Dispatch(v, m) for m in MODES]
    audit = Dispatch(v, "dynamic", True)
    rng = np.random.default_rng(920)
    sample = rng.choice(d.n, 512, replace=False)
    extras = set(sample)
    stats = np.zeros((4, d.n, 2))
    results = np.full((d.n, 100), -1, "i4")
    routes = np.empty(d.n, dtype="U10")

    def router(x, uid):
        return ACTIONS[p.pick_user("sticky", x, uid)]

    def check(i):
        q = request(e, i, v.s)
        a = router(q[4], d.uid[i])
        ref = d.ids[v.raw.act(q, a)]
        b, z = audit.serve(router, i)
        equal(z, ref)
        assert a == b
        for eng in engines:
            b, z = eng.serve(router, i)
            equal(z, ref)
            assert a == b

    for i in sample[:32]:
        check(i)
    audit.counts.clear()
    # Balanced Latin square within blocks of four users.
    orders = np.array([[0, 1, 3, 2], [1, 2, 0, 3], [2, 3, 1, 0], [3, 0, 2, 1]])
    for j, i in enumerate(rng.permutation(d.n)):
        if j % 4 == 0:
            block = rng.permutation(4)[orders]
        rows = [None] * 4
        for k in block[j % 4]:
            engine = engines[k]
            t = time.thread_time_ns()
            u = time.perf_counter_ns()
            a, z = engine.serve(router, i)
            end = time.perf_counter_ns()
            cpu = time.thread_time_ns() - t
            stats[k, i] = [cpu, end - u]
            rows[k] = (a, z)
        a, ref = rows[0]
        routes[i] = a
        for b, z in rows[1:]:
            equal(z, ref)
            assert b == a
        results[i, : len(ref)] = ref
        np.testing.assert_array_equal(results[i, :10], arms["top"][i, ACTIONS.index(a)])
        if i in extras:
            check(i)
        if (j + 1) % 1000 == 0:
            print("CHECK", w, j + 1, flush=True)
    assert all(not x.flags.writeable for x in arrays)
    print("FROZEN", w, len(arrays))
    for (channel, heap), n in sorted(audit.counts.items()):
        print("SAMPLE", w, channel, heap, n)
    stats /= 1e6
    n, r, _ = d.metrics(results)
    head = results[:, :10]
    print(
        "QUALITY",
        w,
        d.n,
        round(n.mean(), 8),
        round(r.mean(), 8),
        len(np.unique(head[head >= 0])),
        int((head[:, 0] < 0).sum()),
    )
    for label, ids in [
        ("full", np.arange(d.n)),
        ("sample", sample),
        ("withS", np.flatnonzero(routes != "ST")),
    ] + [(a, np.flatnonzero(routes == a)) for a in np.unique(routes)]:
        x = stats[:, ids, 0]
        y = stats[:, ids, 1]
        for k, mode in enumerate(MODES):
            print(
                "OBS",
                w,
                label,
                len(ids),
                mode,
                *np.round([x[k].mean(), y[k].mean(), np.percentile(y[k], 95)], 7),
            )
        if len(ids) < 30:
            continue
        for k, l in [(1, 0), (2, 0), (3, 0), (2, 1), (3, 1), (3, 2)]:
            print(
                "PAIR",
                w,
                label,
                MODES[k],
                MODES[l],
                *np.round(ci_ratio(x[k], x[l]), 7),
                flush=True,
            )


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("assertions required")
    for win in (70, 80):
        run(win, Path(sys.argv[1]))
