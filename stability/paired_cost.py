"""Serial, balanced development replay. Only aggregate results leave this process."""
import argparse
import json
from pathlib import Path
import resource
import sys
import time

import numpy as np

import checked_replay as replay


def resources():
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    if sys.platform == "darwin":
        return int(rss)
    if sys.platform.startswith("linux"):
        return int(rss) * 1024
    return None


def footprint(index):
    # Only the private stage, never the installation or other scratch contents.
    folder = index.store.parents[1]
    return sum(p.stat().st_size for p in folder.rglob("*") if p.is_file())


class Meter:
    def __init__(self, worker, count, sequence, calls):
        self.worker = worker
        self.mode = worker.mode
        self.before = worker.route_counts.copy()
        self.sequence = sequence
        self.calls = calls
        self.samples = np.zeros((count, 2), dtype=np.int64)
        self.cursor = 0

    @property
    def route_counts(self):
        delta = self.worker.route_counts.copy()
        delta.subtract(self.before)
        if any(x < 0 for x in delta.values()):
            raise ValueError("counter reset")
        return +delta

    def recommend(self, uid):
        if self.sequence[self.cursor] != uid:
            raise ValueError("unpaired request")
        self.calls.append(self.mode)
        t0 = time.perf_counter_ns()
        c0 = time.process_time_ns()
        result = self.worker.recommend(uid)
        cpu = time.process_time_ns() - c0
        elapsed = time.perf_counter_ns() - t0
        self.samples[self.cursor] = cpu, elapsed
        self.cursor += 1
        return result


def metrics(samples):
    cpu, wall = samples.T / 1e6
    return dict(process_cpu_mean_ms=float(cpu.mean()),
                wall_p95_ms=float(np.percentile(wall, 95)),
                wall_p99_ms=float(np.percentile(wall, 99)))


def savings(base, fast):
    a = float(base[:, 0].sum())
    if a <= 0:
        raise ValueError("insufficient clock resolution")
    return 100 * (1 - float(fast[:, 0].sum()) / a)


def measure(index, factory, ref, window, version, pairs, candidate="all"):
    n = len(ref["uid"])
    sequence = ref["uid"][np.random.default_rng(130).permutation(n)]
    if candidate not in ("all", "w-only"):
        raise ValueError("candidate")
    modes = ("base", candidate)
    workers = {k: factory(index, k) for k in modes}
    rounds = []
    groups = {k: [] for k in modes}
    by_order = {k: [] for k in modes}
    # A full pass in both modes warms the models and also checks correctness.
    for r in range(-1, pairs * 2):
        order = modes if r < 0 or r % 2 == 0 else modes[::-1]
        calls = []
        meters = {k: Meter(workers[k], n, sequence, calls) for k in modes}
        rows = replay.compare(index, lambda _, k: meters[k], ref, order, window, version)
        if any(any(row["mismatches"].values()) for row in rows):
            raise ValueError("ranking drift")
        if any(m.cursor != n for m in meters.values()):
            raise ValueError("incomplete pass")
        if calls != [mode for i in range(n) for mode in (order if i % 2 == 0 else order[::-1])]:
            raise ValueError("unexpected execution order")
        if r < 0:
            continue
        sample = {k: meters[k].samples for k in modes}
        for k in modes:
            groups[k].append(sample[k])
        for i, first in enumerate(order):
            by_order[first].append(np.stack([sample[k][i::2] for k in modes]))
        rounds.append(dict(first=order[0], cpu_saved_pct=savings(sample["base"], sample[candidate]),
                           routes={row["mode"]:row["routes"] for row in rows}))
    total = {k: np.concatenate(groups[k]) for k in modes}
    return dict(window=window, requests_per_mode=len(total["base"]),
                warmup_per_mode=n, rounds=rounds,
                cpu_saved_pct=savings(total["base"], total[candidate]),
                cpu_saved_pct_by_first={k:savings(*np.concatenate(v, axis=1))
                                        for k,v in by_order.items()},
                modes={k:metrics(v) for k,v in total.items()})


def run(root, scratch, pairs=3, candidate="all"):
    stage = "inputs"
    try:
        if candidate not in ("all", "w-only") or type(pairs) is not int or not 1 <= pairs <= 20:
            raise ValueError("pairs")
        if not all(p.is_absolute() and p.is_dir() for p in (root, scratch)):
            raise ValueError("directories")
        pf = replay.pf
        pins = {w:pf.guard.pinned(w) for w in pf.AUDIENCE}
        inputs = [pf.scan(root,w,n,pins[w]) for w,n in pf.AUDIENCE.items()]
        if any(row["status"] != "matched" for row in inputs):
            return 2, dict(status="blocked", stage=stage, inputs=inputs)
        stage = "imports"
        from unified import VERSION, Worker, checked_index
        windows = []
        for w,n in pf.AUDIENCE.items():
            stage = "reference"
            ref = replay.verified_rows(root,w,n,pins[w])
            stage = "load"
            start = time.perf_counter()
            with checked_index(w, VERSION, installation=root, scratch=scratch) as index:
                opened = time.perf_counter() - start
                size = footprint(index)
                stage = "measure"
                result = measure(index, Worker, ref, w, VERSION, pairs, candidate)
                result.update(index_open_s=opened, staged_logical_bytes=size)
                windows.append(result)
                del index
                stage = "cleanup"
            del ref
        return 0, dict(status="measured", candidate=candidate, pairs=pairs, windows=windows,
                       process_peak_rss_bytes=resources())
    except Exception:
        return 2, dict(status="blocked", stage=stage)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("installation", type=Path)
    parser.add_argument("scratch", type=Path)
    parser.add_argument("--pairs", type=int, default=3)
    parser.add_argument("--candidate", choices=("all", "w-only"), default="all")
    args = parser.parse_args()
    code, report = run(args.installation, args.scratch, args.pairs, args.candidate)
    print(json.dumps(report, sort_keys=True, allow_nan=False))
    raise SystemExit(code)
