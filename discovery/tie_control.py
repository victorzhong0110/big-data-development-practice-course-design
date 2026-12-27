"""Post hoc controls for accidental tie order and generic taste in early.py."""

import os
from pathlib import Path

import numpy as np
from cold import cold_catalogue, profile
from common import Data
from content import ColdIndex, load_catalogue
from early import counts
from evaluation import ci

REPS = 50


def expected(y, scores, positives):
    """Expected NDCG for a uniform permutation inside every equal-score block."""
    ideal = 1 / np.log2(np.arange(2, 12))
    _, group, size = np.unique(-scores, return_inverse=True, return_counts=True)
    hits = np.bincount(group, weights=y, minlength=len(size))
    dcg = np.r_[0, ideal.cumsum()]
    ends = size.cumsum()
    mass = dcg[ends.clip(max=10)] - dcg[(ends - size).clip(max=10)]
    return (hits / size) @ mass / dcg[min(10, positives)]


def unseeded(y, volume, seen, vec, p, prior):
    ids = shortlist(volume, seen)
    v = volume[ids]
    return [
        expected(y[ids], s, y.sum())
        for s in (v, v + 0.5 * (vec[ids] @ prior), v + 0.5 * (vec[ids] @ p))
    ]


def shortlist(volume, seen, width=10):
    available = np.flatnonzero(~seen)
    if len(available) <= width:
        return available
    threshold = np.partition(volume[available], -width)[-width]
    return available[volume[available] >= threshold]


def comparator(y, volume, seen, vec, profiles, ties, perm, i):
    ids = shortlist(volume, seen)
    counts = volume[ids]
    ideal = 1 / np.log2(np.arange(2, 12))
    weight = ideal[: min(10, len(ids))] / ideal[: min(10, y.sum())].sum()
    # 0 = seed 104, 1..50 = other catalogue orders
    plain = np.lexsort((ties[:, ids], np.broadcast_to(-counts, (len(ties), len(ids)))))[
        :, :10
    ]
    # 0 = correct profile, 1..50 = permuted profiles. Same fixed residual tie keys.
    sim = profiles[perm[:, i]] @ vec[ids].T
    personal = np.lexsort(
        (np.broadcast_to(ties[0, ids], sim.shape), -(counts + 0.5 * sim))
    )[:, :10]
    return np.array([y[ids][a] @ weight for a in (plain, personal)])


def run(w):
    d = Data(Path("work") / str(w))
    cat = load_catalogue(Path(os.environ["ML32"]))
    cold, vec, old, _ = cold_catalogue(d, cat, w)
    cohort, stats = counts(d, w, cold)
    mids = d.ids[cohort]
    index = ColdIndex(cat, mids, cat.code[mids], old.prior)
    rows = np.flatnonzero(np.asarray(d.y[:, mids].sum(1)).ravel())
    seen = d.q[rows][:, cohort].toarray().astype(bool)
    truth = d.y[rows][:, mids].toarray().astype(bool)
    pp = np.stack([profile(d, cold, vec, i)[1] for i in rows])
    pp[~pp.any(1)] = index.prior
    ties = np.stack(
        [index.ties]
        + [np.random.default_rng(seed).permutation(len(mids)) for seed in range(REPS)]
    )
    perm = np.stack(
        [np.arange(len(rows))]
        + [
            np.random.default_rng(500 + seed).permutation(len(rows))
            for seed in range(REPS)
        ]
    )
    for k, volume in stats.items():
        exact = np.array(
            [
                unseeded(truth[i], volume, seen[i], index.vec, pp[i], index.prior)
                for i in range(len(rows))
            ]
        )
        print(
            "EXACT",
            w,
            k,
            *np.round(exact.mean(0), 8),
            *ci(exact[:, 2] - exact[:, 0]),
            *ci(exact[:, 2] - exact[:, 1]),
        )
        runs = np.stack(
            [
                comparator(truth[i], volume, seen[i], index.vec, pp, ties, perm, i)
                for i in range(len(rows))
            ]
        )
        own = runs[:, 1, 0]
        print(
            "TARGET",
            w,
            k,
            len(rows),
            round(runs[:, 0, 0].mean(), 8),
            round(own.mean(), 8),
        )
        for j, name in enumerate(["order", "shuffle"]):
            controls = runs[:, j, 1:]
            scores = controls.mean(0)
            print(
                "CHECK",
                w,
                k,
                name,
                *np.round([scores.min(), np.median(scores), scores.max()], 8),
                int((scores < own.mean() - 1e-12).sum()),
                *ci(own - controls.mean(1)),
                flush=True,
            )


if __name__ == "__main__":
    for w in (70, 80):
        run(w)
