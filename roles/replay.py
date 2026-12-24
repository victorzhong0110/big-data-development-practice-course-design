"""Vectorised replay of the same action space. No future data in routing features."""

import sys

import numpy as np
from common import Data
from engine import loc
from live import ACTIONS, merge, protect, source
from pools import OUT


def overlap(h, extra):
    # Unique film lists. Use sorted search, so equal IDs are counted only once.
    h = h[h >= 0]
    extra = extra[extra >= 0]
    return [
        len(extra),
        *[np.isin(extra[:k], h, kind="sort").sum() for k in [10, 25, 100]],
        np.isin(extra, h[:10], kind="sort").sum(),
    ]


def build(w, s):
    d = Data(loc(w))
    with np.load(OUT / f"{w}-{s}.npz") as z:
        pool = dict(z)
    h = pool["ST"]
    extra = pool["ALS"]
    ov = np.array([overlap(a, b) for a, b in zip(h, extra)], "f4")
    n = []
    r = []
    tops = []

    def unique(a, b):
        code = np.arange(d.n, dtype="i8")[:, None] << 32
        ref = np.sort((code + a).ravel())
        ids = code + b
        valid = (b >= 0) & (
            ref[np.searchsorted(ref, ids).clip(max=len(ref) - 1)] != ids
        )
        out = np.full_like(b, -1)
        i, j = np.where(valid)
        out[i, (valid.cumsum(1) - 1)[i, j]] = b[i, j]
        return out

    uniq = {k: unique(h, pool[k]) for k in ("D90", "ALS", "Tags")}
    ix = np.arange(100)[None, :]
    users = np.arange(d.n)[:, None]
    for a in ACTIONS:
        key, k = source(a)
        if k:
            rest = uniq[key]
            take = np.minimum((rest >= 0).sum(1), np.maximum(k, (h < 0).sum(1)))[
                :, None
            ]
            ids = np.where(
                ix < 100 - take, h, rest[users, (ix - 100 + take).clip(0, 99)]
            )
        elif a.startswith("P"):
            rest = unique(h[:, :10], pool[a[1:]])
            head = (h[:, :10] >= 0).sum(1)[:, None]
            ids = np.where(ix < head, h, rest[users, (ix - head).clip(0, 99)])
        else:
            ids = pool[a]
        if k or a.startswith("P"):
            for i in np.r_[np.arange(10), np.where(h[:, 0] < 0)[0]]:
                ref = (
                    merge(h[i], pool[key][i], k)
                    if k
                    else protect(h[i][h[i] >= 0], pool[a[1:]][i])
                )
                assert np.array_equal(ids[i][ids[i] >= 0], ref[ref >= 0])
        v = np.sort(ids, axis=1)
        assert not ((v[:, 1:] == v[:, :-1]) & (v[:, 1:] >= 0)).any()
        rows, slots = np.where(ids >= 0)
        assert not np.asarray(d.q[rows, np.searchsorted(d.ids, ids[rows, slots])]).any()
        y, z, _ = d.metrics(ids)
        n.append(y)
        r.append(z)
        tops.append(ids[:, :10])
        print("STATIC", w, s, a, round(y.mean(), 7), round(z.mean(), 7), flush=True)
    np.savez(
        OUT / f"arms{w}-{s}.npz",
        n=np.array(n).T,
        r=np.array(r).T,
        top=np.stack(tops, axis=1),
        x=pool["ctx"],
        ov=ov,
    )


if __name__ == "__main__":
    for arg in sys.argv[1:]:
        build(*map(int, arg.split(":")))
