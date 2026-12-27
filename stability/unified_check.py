"""Export private history and exercise the single and batch calls against independent batch ranks."""

import json
import resource
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier

import numpy as np
from display_guard import check, record
from engine import Engine
from unified import EXPECTED, STORE, VERSION, Worker, manifest, open_index

PINS = Path("stability/evidence/unified/candidate.json")


def package(w):
    e = Engine(w)
    d = e.d
    boundaries = d.seen.indptr
    positions = np.concatenate(
        [np.arange(boundaries[u], boundaries[u + 1]) for u in d.eval]
    )
    assert np.array_equal(d.users[d.eval], d.uid)
    with (STORE / f"history{w}.npz").open("xb") as out:
        np.savez(
            out,
            ids=d.ids,
            uid=d.uid,
            m=d.m[positions],
            r=d.r[positions],
            t=d.t[positions],
            indptr=np.r_[0, np.cumsum(d.cnt)],
            itemx=e.itemx,
        )
    return manifest(w)


def export():
    check(record(STORE), json.loads(EXPECTED.read_text()))
    pins = {str(w): package(w) for w in (70, 80)}
    with (STORE / "candidate.json").open("x") as f:
        json.dump(pins, f, indent=2, sort_keys=True)
        f.write("\n")


def same(got, ref, i):
    if got.movies() != got.c:
        raise AssertionError("wrong default")
    for k in "ABC":
        exp = ref[k][i]
        if got.movies(k) != tuple(exp[exp > 0]):
            raise AssertionError("rank mismatch " + k)


def ci(t):
    rng = np.random.default_rng(614)
    boot = []
    for _ in range(40):
        z = t[rng.integers(len(t), size=(50, len(t)))].mean(axis=1)
        boot.extend(z[:, 1] / z[:, 0] - 1)
    return [
        round(v, 6)
        for v in [
            t[:, 1].mean() / t[:, 0].mean() - 1,
            *np.quantile(boot, [0.025, 0.975]),
        ]
    ]


def verify(w):
    t = time.perf_counter()
    e = open_index(w, VERSION)
    pin = json.loads(PINS.read_text())[str(w)]
    workers = [Worker(e, mode) for mode in ("base", "all")]
    print(
        "OPEN",
        w,
        round(time.perf_counter() - t, 3),
        sum(Path(p).stat().st_size for p in pin["files"]),
        len(e.readonly),
        flush=True,
    )
    with np.load(STORE / f"reference{w}.npz") as z:
        np.testing.assert_array_equal(z["uid"], e.d.uid)
        ref = {k: z[k.lower()] for k in "ABC"}
    ids = e.d.uid
    n = len(ids)
    order = np.random.default_rng(130).permutation(n)
    if [wk.mode for wk in workers] != ["base", "all"]:
        raise ValueError("mode mismatch")
    for i in order[:32]:
        for wk in workers:
            same(wk.recommend(ids[i]), ref, i)
    wall = np.zeros((n, 2))
    cpu = np.zeros_like(wall)
    for j, i in enumerate(order):
        for k in (0, 1) if j % 2 == 0 else (1, 0):
            start, thread = time.perf_counter_ns(), time.thread_time_ns()
            out = workers[k].recommend(ids[i])
            cpu[i, k] = (time.thread_time_ns() - thread) * 1e-6
            wall[i, k] = (time.perf_counter_ns() - start) * 1e-6
            same(out, ref, i)
    for col, worker in enumerate(workers):
        print(
            "SERIAL",
            w,
            worker.mode,
            n,
            round(cpu[:, col].mean(), 5),
            *np.round(np.percentile(wall[:, col], [50, 95, 99]), 5),
            flush=True,
        )
    print("DELTA", w, *ci(cpu), flush=True)
    # Batch and an alternating execution mode on independent workers.
    start = Barrier(4)

    def run(slot):
        group = order[slot::4]
        wk = Worker(e, ("base", "all")[slot % 2])
        start.wait(timeout=60)
        for i, got in zip(group, wk.batch(ids[group]), strict=True):
            same(got, ref, i)
        return len(group)

    with ThreadPoolExecutor(4) as pool:
        count = sum(pool.map(run, range(4)))
    if count != n or any(x.flags.writeable for x in e.readonly):
        raise AssertionError("sharing")
    print(
        "BATCH",
        w,
        count,
        "matched",
        "maxrss_kib",
        resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        flush=True,
    )


if __name__ == "__main__":
    if sys.argv[1:] == ["export"]:
        export()
    elif sys.argv[1:] == ["verify"]:
        for w in (70, 80):
            verify(w)
    else:
        raise SystemExit("export | verify")
