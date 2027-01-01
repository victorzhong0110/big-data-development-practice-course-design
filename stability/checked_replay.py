"""Strict serial replay of pinned development inputs. No legacy fallback."""
import argparse
import hashlib
import json
import time
from collections import Counter
from io import BytesIO
from pathlib import Path

import numpy as np

import replay_preflight as pf


def verified_rows(root, w, n, pin):
    # Recheck the actual bytes consumed, even if preflight just succeeded.
    display = (root / pf.DISPLAY).read_bytes()
    if hashlib.sha256(display).hexdigest() != pin["files"][pf.DISPLAY]:
        raise ValueError("display changed")
    data = (root / f"work/dispatch/reference{w}.npz").read_bytes()
    if pf.reference(BytesIO(data), n) != json.loads(display)["windows"][str(w)]:
        raise ValueError("reference changed")
    with np.load(BytesIO(data), allow_pickle=False) as z:
        return {key: z[key] for key in ("uid", "a", "b", "c")}


def compare(index, factory, ref, modes, w, version):
    if not np.array_equal(index.d.uid, ref["uid"]):
        raise ValueError("audience")
    workers = {mode: factory(index, mode) for mode in modes}
    if any(worker.mode != mode for mode, worker in workers.items()):
        raise ValueError("selector changed")
    n = len(ref["uid"])
    costs = {mode: np.empty((n, 2)) for mode in modes}
    mismatches = {mode: dict.fromkeys("ABC", 0) for mode in modes}
    counts = {mode: Counter() for mode in modes}
    for step, i in enumerate(np.random.default_rng(130).permutation(n)):
        uid = int(ref["uid"][i])
        expected = {}
        for key in "ABC":
            row = ref[key.lower()][i]
            expected[key] = tuple(row[row > 0])
        for mode in (modes if step % 2 == 0 else modes[::-1]):
            start, cpu = time.perf_counter_ns(), time.thread_time_ns()
            result = workers[mode].recommend(uid)
            elapsed = time.thread_time_ns() - cpu
            costs[mode][i] = elapsed, time.perf_counter_ns() - start
            if (result.window, result.edition, result.execution) != (w, version, mode):
                raise ValueError("wrong response")
            if result.movies() != result.movies("C"):
                raise ValueError("default")
            for key in "ABC":
                mismatches[mode][key] += int(result.movies(key) != expected[key])
            routes = dict(result.routes)
            if set(routes) != set("WDST") or len(result.routes) != 4:
                raise ValueError("route layout")
            for key, path in routes.items():
                if key == "W" and path == "skipped":
                    continue
                accelerated = mode == "all" or (mode == "w-only" and key == "W")
                allowed = {"native", "native-fallback", "layout-fallback"} if accelerated else {"base"}
                if path not in allowed:
                    raise ValueError("unknown route")
            counts[mode].update(result.routes)
    reports = []
    for mode in modes:
        if workers[mode].route_counts != counts[mode]:
            raise ValueError("route totals")
        cpu, wall = costs[mode].T / 1e6
        reports.append(dict(mode=mode, requests=n, mismatches=mismatches[mode],
                            thread_cpu_mean_ms=float(cpu.mean()),
                            wall_p95_ms=float(np.percentile(wall, 95)),
                            routes={k: dict(sorted((path, v) for (channel, path), v
                                                   in counts[mode].items() if channel == k))
                                    for k in "WDST"}))
    return reports


def run(root, scratch):
    stage = "inputs"
    try:
        if not all(p.is_absolute() and p.is_dir() for p in (root, scratch)):
            raise ValueError("paths")
        pins = {w: pf.guard.pinned(w) for w in pf.AUDIENCE}
        checks = [pf.scan(root, w, n, pins[w]) for w, n in pf.AUDIENCE.items()]
        if any(check["issues"] for check in checks):
            return 2, dict(status="blocked", inputs=checks)
        stage = "imports"
        from unified import VERSION, Worker, checked_index
        windows = []
        for check in checks:
            w = check["window"]
            stage = "reference"
            ref = verified_rows(root, w, pf.AUDIENCE[w], pins[w])
            modes = ("base", "all") if check["status"] == "matched" else ("base",)
            stage = "load"
            start = time.perf_counter()
            with checked_index(w, VERSION, installation=root, scratch=scratch) as index:
                seconds = time.perf_counter() - start
                stage = "compare"
                rows = compare(index, Worker, ref, modes, w, VERSION)
                windows.append(dict(window=w, index_open_s=seconds, results=rows))
                del index
                stage = "cleanup"
        failed = any(any(r["mismatches"].values()) for win in windows for r in win["results"])
        partial = any(len(win["results"]) == 1 for win in windows)
        status = "mismatch" if failed else "base-only" if partial else "matched"
        return (2 if failed else int(partial)), dict(status=status, windows=windows)
    except Exception:
        # Keep private paths, user identifiers and library error strings out of JSON.
        return 2, dict(status="blocked", stage=stage)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("installation", type=Path)
    parser.add_argument("scratch", type=Path)
    args = parser.parse_args()
    code, report = run(args.installation, args.scratch)
    print(json.dumps(report, sort_keys=True, allow_nan=False))
    raise SystemExit(code)
