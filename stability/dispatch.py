"""Explicit selector boundary for the frozen Sticky action set, offline only."""

from collections import Counter

import numpy as np
from live import MASK, Live, features, merge, source, tag_scores, union
from selector import compact, equal, request

MODES = ("base", "all", "als", "dynamic")


def use_heap(mode, channel, z):
    if mode == "base":
        return False
    if mode == "all":
        return True
    if mode == "als":
        return channel == "S"
    if mode != "dynamic":
        raise ValueError(mode)
    # Small arrays stay on NumPy. At most 64 equally spaced probes.
    if len(z) < 16384:
        return False
    sample = z[:: len(z) // 64][:64]
    return np.count_nonzero(np.isfinite(sample)) >= 8


def freeze(e):
    """Make array writes via the shared scoring objects fail in Python."""
    arrays = []
    for obj in (e, e.d, e.d.seen, e.tag, e.prof, e.post):
        for x in vars(obj).values():
            if isinstance(x, np.ndarray):
                x.flags.writeable = False
                arrays.append(x)
    return arrays


class Dispatch(Live):
    def __init__(self, run, mode, audit=False):
        if mode not in MODES:
            raise ValueError(mode)
        self.e, self.models, self.cols = run.raw.e, run.raw.models, run.raw.cols
        self.stream, self.select = run.s, run.select
        self.mode = mode
        self.counts = Counter() if audit else None
        # W is fixed to 10k by Run. Only "all" ever switches this channel.
        if self.e.ease.shape != (10000, 10000):
            raise ValueError("unexpected W")
        self.prepare = run.prepare if mode == "all" else request

    def pick(self, j, z):
        name = "DST"[j]
        heap = use_heap(self.mode, name, z)
        ids = self.select.aux(z) if heap else compact(z)
        if self.counts is not None:
            self.counts[name, int(heap)] += 1
            equal(ids, compact(z))
        return ids

    def expand(self, q, key):
        mask = MASK[key]
        v = self.e.aux(q, mask=mask)
        ids, r = union(
            [q[5]] + [self.pick(j, z) for j, z in enumerate(v) if mask & (1 << j)]
        )
        x = self.e.common(q, ids, r[:, 0])
        t = None if key == "B" else tag_scores(self.e, q[0], ids)
        return self.rank("full" if key == "B" else key, ids, features(x, r, t))

    def act(self, q, a, after=None):
        if after is not None:
            raise ValueError("quota overrides not supported")
        if a == "ST":
            return self.local(q)
        if a in ("DS", "B"):
            return self.expand(q, a)
        if a not in ("ALS5", "ALS15", "ALS25", "ALS40"):
            raise ValueError(a)
        _, k = source(a)
        head = self.local(q)
        return merge(head, self.pick(1, self.e.aux(q, mask=2)[1]), k)

    def serve(self, router, i):
        q = self.prepare(self.e, i, self.stream)
        a = router(q[4], self.e.d.uid[i])
        return a, self.e.d.ids[self.act(q, a)]
