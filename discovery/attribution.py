"""Post hoc: isolate B ordering from the shared-genre condition, one seat only."""

import os
from pathlib import Path

import numpy as np
from common import Data
from content import load_catalogue
from evaluation import ci
from tails import make


def alternatives(pool, bucket):
    first = pool.linked[0]
    band = bucket[first]
    u = pool.unfamiliar
    linked = pool.linked
    return (u[:1], linked[:1], u[bucket[u] == band], linked[bucket[linked] == band])


def run(w):
    d = Data(Path("work") / str(w))
    cat = load_catalogue(Path(os.environ["ML32"]))
    with np.load(f"work/dispatch/reference{w}.npz") as data:
        np.testing.assert_array_equal(data["uid"], d.uid)
        b, c = data["b"], data["c"]
    bucket = np.zeros(len(cat.code), int)
    bucket[d.ids] = np.floor(np.log2(np.bincount(d.m))).astype(int)
    # Effects vs C: discovery user, NDCG, loss of all hits, first ever hit in this list
    effects = np.zeros((d.n, 4, 4))
    diff = np.zeros((d.n, 2), bool)
    discount = 1 / np.log2(np.arange(2, 12))
    bh = d.hits(c).astype(bool)
    swaps = 0
    for i in range(d.n):
        profile, pool = make(d, i, cat, b, c)
        if not len(pool.linked) or not len(pool.original):
            continue
        swaps += 1
        original = pool.original
        sl = slice(*d.y.indptr[i : i + 2])
        positives = d.y.indices[sl]
        prefix = bh[i, : len(original) - 1]
        has = bool((cat.code[original[:-1][prefix]] & ~np.uint32(profile.known)).any())
        last = bool(bh[i, len(original) - 1])
        previous = last and bool(int(cat.code[original[-1]]) & ~profile.known)
        factor = discount[len(original) - 1] / discount[: d.truth[i]].sum()
        options = alternatives(pool, bucket)
        diff[i] = options[0][0] != options[1][0], len(options[2]) != len(options[3])
        for j, items in enumerate(options):
            p = np.isin(items, positives).mean()
            effects[i, j] = (
                (p - previous) * (not has),
                (p - last) * factor,
                (1 - p) * last * (not prefix.any()),
                p * (not last) * (not prefix.any()),
            )
    print("OPPORTUNITY", w, d.n, swaps, *diff.sum(0))
    for j, name in enumerate(["firstU", "firstLinked", "anyU", "anyLinked"]):
        print(
            "EFFECT",
            w,
            name,
            *np.round(effects[:, j].sum(0)[[0, 2, 3]], 5),
            *ci(effects[:, j, 0]),
            *ci(effects[:, j, 1]),
        )
    for a, r, name in [
        (1, 2, "total"),
        (1, 3, "order"),
        (3, 2, "filter"),
        (1, 0, "first"),
    ]:
        delta = effects[:, a] - effects[:, r]
        print("SOURCE", w, name, *ci(delta[:, 0]), *ci(delta[:, 1]), flush=True)
    np.testing.assert_allclose(
        effects[:, 1] - effects[:, 2],
        (effects[:, 1] - effects[:, 3]) + (effects[:, 3] - effects[:, 2]),
        atol=1e-12,
    )


if __name__ == "__main__":
    for w in (70, 80):
        run(w)
