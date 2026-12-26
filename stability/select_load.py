"""Closed-loop replay with shared read-only index, per-worker LightGBM model handles."""

import copy
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier

import lightgbm as lgb
import numpy as np
from fraction import Fraction
from plans import ACTIONS
from selector import Run, equal, request


def run(root):
    v = Run(80, root)
    p = Fraction(80)
    d = v.raw.e.d
    rng = np.random.default_rng(432)
    sample = rng.choice(d.n, 512, replace=False)
    handles = []
    for _ in range(4):
        models = {
            k: lgb.Booster(model_str=m.model_to_string())
            for k, m in v.raw.models.items()
        }
        # Rebind both instance methods for each worker, retaining isolated globals.
        a, b = copy.copy(v.raw), copy.copy(v.fast)
        a.models = b.models = models
        for name in ("act", "expand"):
            setattr(b, name, getattr(v.fast, name).__func__.__get__(b))
        handles.append((a, b))

    def one(engine, prepare, i):
        q = prepare(engine.e, i, v.s)
        arm = p.pick_user("sticky", q[4], d.uid[i])
        return d.ids[engine.act(q, ACTIONS[arm])]

    expected = {i: one(v.raw, request, i) for i in sample}

    def trial(ex, width, mode, order):
        prepare = v.prepare if mode else request
        gate = Barrier(width)

        def worker(h):
            engine = handles[h][mode]
            for idx in order[h::width][:5]:
                equal(one(engine, prepare, idx), expected[idx])
            gate.wait(timeout=60)
            start = time.perf_counter_ns()
            records = []
            for i in order[h::width]:
                before = time.perf_counter_ns()
                ids = one(engine, prepare, i)
                records.append((i, ids, time.perf_counter_ns() - before))
            return start, time.perf_counter_ns(), records

        results = [f.result() for f in [ex.submit(worker, h) for h in range(width)]]
        elapsed = (max(x[1] for x in results) - min(x[0] for x in results)) * 1e-9
        times = []
        for _, _, records in results:
            for i, ids, ns in records:
                equal(ids, expected[i])
                times.append(ns * 1e-6)
        assert len(times) == len(sample)
        return len(times) / elapsed, *np.percentile(times, [50, 95, 99])

    with ThreadPoolExecutor(max_workers=4) as ex:
        for rep in range(4):
            order = rng.permutation(sample)
            for width in [1, 4] if rep % 2 == 0 else [4, 1]:
                for mode in [0, 1] if rep in (0, 3) else [1, 0]:
                    print(
                        "LOAD",
                        rep,
                        width,
                        mode,
                        len(order),
                        *np.round(trial(ex, width, mode, order), 5),
                        flush=True,
                    )


if __name__ == "__main__":
    run(Path(sys.argv[1]))
