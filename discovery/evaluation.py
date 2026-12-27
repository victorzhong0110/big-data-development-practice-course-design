"""Evaluation common to development windows, separated from the inference code."""

import time

import numpy as np


def measure(f):
    t = time.perf_counter_ns()
    c = time.thread_time_ns()
    val = f()
    return val, [
        (time.thread_time_ns() - c) * 1e-6,
        (time.perf_counter_ns() - t) * 1e-6,
    ]


def costs(seq):
    a = np.asarray(seq)
    return np.round([a[:, 0].mean(), *np.percentile(a[:, 1], [50, 95, 99])], 6).tolist()


def ci(x):
    if not len(x):
        raise ValueError("empty sample")
    rng = np.random.default_rng(816)
    z = np.concatenate(
        [x[rng.integers(len(x), size=(50, len(x)))].mean(axis=1) for _ in range(40)]
    )
    return np.round([x.mean(), *np.quantile(z, [0.025, 0.975])], 8).tolist()


def means(x):
    return np.round(np.mean(x, axis=0), 8).tolist()
