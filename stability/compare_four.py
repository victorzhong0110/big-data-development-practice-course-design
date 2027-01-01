"""Measure selection only, using the actual four-channel routing functions."""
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

import loader_guard as guard


def choose(plan, rows):
    mode, primary, aux = plan
    trace = guard.CheckedTrace(mode)
    result = tuple(trace.call(k, primary if k == "W" else aux, z)
                   for k, z in zip("WDST", rows, strict=True))
    return result, trace.paths


def run(writer, plans, seed, percent):
    rng = np.random.default_rng(seed)
    orders = list(itertools.permutations(plans))
    samples = {mode: [] for mode in plans}
    for i in range(25):
        rows, expected = [], []
        for k in "WDST":
            n = 10000 if k == "W" else 50000
            z = np.full(n, -np.inf, dtype="f4" if k == "W" else "f8")
            m = n * (20 if k == "W" else percent) // 100
            ids = rng.choice(n, m, replace=False)
            z[ids] = rng.random(m)
            rows.append(z)
            expected.append(np.flatnonzero(np.isfinite(z))[np.argsort(-z[np.isfinite(z)], kind="stable")[:100]])
        rng.shuffle(orders)
        for order in orders:
            for mode in order:
                start = time.perf_counter_ns()
                cpu = time.process_time_ns()
                result, paths = choose(plans[mode], rows)
                elapsed = time.process_time_ns() - cpu
                wall = time.perf_counter_ns() - start
                for k, got, ref in zip("WDST", result, expected, strict=True):
                    native = mode == "all" or (mode == "w-only" and k == "W")
                    if paths[k] != ("native" if native else "base") or not np.array_equal(got, ref):
                        raise ValueError("wrong path or ranking")
                if i:
                    samples[mode].append((elapsed, wall))
    for mode, pairs in samples.items():
        cpu, wall = np.asarray(pairs).T / 1000
        writer.writerow([seed, percent, mode, len(cpu), round(cpu.mean(), 3),
                         round(np.percentile(wall, 95), 3)])


if __name__ == "__main__":
    with patch.dict(sys.modules, lightgbm=ModuleType("lightgbm")), tempfile.TemporaryDirectory() as folder:
        import unified
        root = Path(folder)
        lib = root / "select100.so"
        subprocess.run(["g++", "-O2", "-shared", "-fPIC", "-std=c++17",
                        str(Path(__file__).with_name("select100.cpp")), "-o", str(lib)], check=True)
        plans = {k: unified.selectors(k, unified.digest(lib), root) for k in ("base", "w-only", "all")}
        writer = csv.writer(sys.stdout, lineterminator="\n")
        writer.writerow("seed aux_percent mode calls cpu_mean_us wall_p95_us".split())
        for seed in (42, 73, 109):
            for percent in np.random.default_rng(seed).permutation([1, 20, 100]):
                run(writer, plans, seed, int(percent))
