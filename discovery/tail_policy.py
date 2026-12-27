"""Opt-in policies over an immutable B100 and C10. All metadata is pre-cut."""

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class Pool:
    original: np.ndarray
    rest: np.ndarray
    unfamiliar: np.ndarray
    linked: np.ndarray
    dynamic: int


def prepare(c, b, profile, code):
    original = c[c > 0]
    extras = b[(b > 0) & ~np.isin(b, original)]
    if not profile.known:
        return Pool(original, extras, extras[:0], extras[:0], 0)
    inside = np.uint32(profile.known)
    outside = ~inside
    u = extras[(code[extras] & outside) != 0]
    linked = u[(code[u] & inside) != 0]
    seats = 0
    if profile.n >= 5 and not (code[original] & outside).any():
        seats = 2 if profile.n >= 20 and profile.known.bit_count() >= 5 else 1
    return Pool(original, extras, u, linked, seats)


def diverse(candidates, prefix, code, k):
    options = candidates[code[candidates] != 0]
    selected = []
    history = code[prefix]
    history = history[history != 0]
    for _ in range(k):
        if not len(options):
            break
        if len(history):
            a = code[options, None]
            similarity = np.bitwise_count(a & history) / np.bitwise_count(a | history)
            j = similarity.max(axis=1).argmin()
        else:
            j = 0
        selected.append(options[j])
        history = np.append(history, code[options[j]])
        options = np.delete(options, j)
    return np.asarray(selected, dtype=candidates.dtype)


def choose(pool, method, limit, code, bucket, rng=None):
    if limit not in (0, 1, 2, 3, 5) or method not in (
        "linked",
        "match",
        "random",
        "diverse",
    ):
        raise ValueError("unknown policy")
    k = min(limit, len(pool.linked), len(pool.original))
    if not k:
        return pool.original.copy()
    anchors = pool.linked[:k]
    if method == "linked":
        picked = anchors
    elif method == "random":
        picked = rng.choice(pool.rest, k, replace=False)
    elif method == "diverse":
        picked = diverse(pool.rest, pool.original[:-k], code, k)
    else:
        available = pool.unfamiliar
        selected = []
        for band in bucket[anchors]:
            same = available[bucket[available] == band]
            mid = rng.choice(same)
            available = available[available != mid]
            selected.append(mid)
        picked = np.asarray(selected, dtype=anchors.dtype)
    if len(picked) != k:
        raise AssertionError("inconsistent seat count")
    return np.concatenate((pool.original[:-k], picked))


def explore(c, b, profile, cat, limit=0):
    """Return C by default. If explicitly requested, explain each inserted item."""
    pool = prepare(
        np.asarray(c, dtype="i4"), np.asarray(b, dtype="i4"), profile, cat.code
    )
    ids = choose(pool, "linked", limit, cat.code, None)
    changes = []
    for before, after in zip(pool.original, ids, strict=True):
        if before != after:
            changes.append(
                {
                    "added": int(after),
                    "removed": int(before),
                    **cat.reason(profile.known, int(after)),
                }
            )
    return tuple(map(int, ids)), changes
