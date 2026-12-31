"""Compare shipped Top-100 implementations on paired synthetic inputs."""
import csv
import itertools
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from types import ModuleType
from unittest.mock import patch

import numpy as np


def rows(case, seed):
    length, percent, levels, dtype = case
    rng = np.random.default_rng(seed)
    size = length * percent // 100
    for _ in range(24):
        z = np.full(length, -np.inf, dtype)
        ids = rng.choice(length, size, replace=False)
        z[ids] = rng.random(size) if not levels else rng.integers(1, levels+1, size)
        valid = np.flatnonzero(np.isfinite(z))
        expected = valid[np.argsort(-z[valid], kind="stable")[:100]]
        yield z, expected


def measure(inputs, baseline, candidate):
    samples = np.zeros((2, 2, len(inputs), 2), dtype=np.int64)
    for z, expected in inputs:
        actual, route = candidate(z, report=True)
        if route != "native":
            raise ValueError("unexpected fallback")
        np.testing.assert_array_equal(actual, expected)
        np.testing.assert_array_equal(baseline(z), expected)
    for turn in range(2):
        for i, (z, expected) in enumerate(inputs):
            order = (0, 1) if (i+turn) % 2 == 0 else (1, 0)
            for j in order:
                wall = time.perf_counter_ns()
                cpu = time.process_time_ns()
                if j:
                    result, route = candidate(z, report=True)
                else:
                    result = baseline(z)
                cost = time.process_time_ns() - cpu
                elapsed = time.perf_counter_ns() - wall
                samples[j, turn, i] = cost, elapsed
                if (j and route != "native") or not np.array_equal(result, expected):
                    raise ValueError("timed selection mismatch")
    out = []
    for mode in samples:
        cpu, wall = mode.reshape(-1, 2).T / 1000
        out.extend((round(float(cpu.mean()), 3), round(float(np.percentile(wall, 95)), 3)))
    return out


def fallback_checks(native, best, compact):
    for dtype in ("f4", "f8"):
        for bad in (np.nan, np.inf):
            z = np.arange(201, dtype=dtype)
            z[-1] = bad
            for fn, ref, path in [(native.primary, best, "native-fallback"),
                                  (native.aux, compact, "native")]:
                ids, route = fn(z, report=True)
                if route != path:
                    raise ValueError("wrong fallback")
                np.testing.assert_array_equal(ids, ref(z))
                print(dtype, bad, route, len(ids), file=sys.stderr)


def main():
    # Only the unused model package is substituted. No Booster is created.
    with patch.dict(sys.modules, lightgbm=ModuleType("lightgbm")):
        from selector import Selector, best, compact
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            subprocess.run(["g++", "-O2", "-shared", "-fPIC", "-std=c++17",
                            str(Path(__file__).with_name("select100.cpp")),
                            "-o", str(root/"select100.so")], check=True)
            native = Selector(root)
            fallback_checks(native, best, compact)
            writer = csv.writer(sys.stdout, lineterminator="\n")
            writer.writerow("seed length percent levels dtype path base_cpu_us base_p95_us native_cpu_us native_p95_us".split())
            cases = list(itertools.product((256, 10000, 50000), (1, 20, 100), (0, 8), ("f4", "f8")))
            for seed in (42, 73, 109):
                for idx in np.random.default_rng(seed).permutation(len(cases)):
                    case = cases[idx]
                    inputs = list(rows(case, seed))
                    for name, ref, fn in (("primary", best, native.primary), ("aux", compact, native.aux)):
                        writer.writerow([seed, *case, name, *measure(inputs, ref, fn)])


if __name__ == "__main__":
    main()
