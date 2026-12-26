"""Verify dense scores, selected inputs and model outputs before measuring."""

import sys
from collections import Counter
from pathlib import Path

import numpy as np
from exact import Lean, Live, Stream, equal, request
from fraction import Fraction, load
from plans import ACTIONS


def audit(w, root):
    s = Stream(root)
    live = Live(w)
    opt = object.__new__(Lean)
    opt.__dict__ = live.__dict__.copy()
    d = live.e.d
    p = Fraction(w)
    data = load(w)
    actions = Counter()
    sizes = []
    records = []

    def record(k, ids, x):
        pred = live.models[k].predict(x, num_threads=1) if len(ids) else np.empty(0)
        if len(ids):
            records.append((k, ids, x, pred))
        return ids[np.lexsort((ids, -pred))[:100]]

    live.rank = opt.rank = record
    for i in range(d.n):
        q = live.e.request(i)
        y = request(live.e, i, s, sizes)
        assert q[0] == y[0]
        for x, z in zip(q[1:], y[1:], strict=True):
            equal(x, z)
        a = p.pick_user("sticky", q[4], d.uid[i])
        assert a == p.pick_user("sticky", y[4], d.uid[i])
        key = ACTIONS[a]
        actions[key] += 1
        records.clear()
        v = live.act(q, key)
        half = len(records)
        u = opt.act(y, key)
        equal(v, u)
        assert len(records) == 2 * half
        for old, new in zip(records[:half], records[half:], strict=True):
            assert old[0] == new[0]
            for b, c in zip(old[1:], new[1:], strict=True):
                equal(b, c)
        np.testing.assert_array_equal(
            np.pad(d.ids[v[:10]], (0, max(0, 10 - len(v))), constant_values=-1),
            data["top"][i, a],
        )
        if (i + 1) % 1000 == 0:
            print("CHECKED", w, i + 1, flush=True)
    print(
        "PASS",
        w,
        d.n,
        len(sizes),
        len(sizes) * live.e.ease.shape[1],
        sum(sizes) * live.e.ease.shape[1] * 4,
        max(sizes) * live.e.ease.shape[1] * 4,
        dict(actions),
        flush=True,
    )


if __name__ == "__main__":
    for w in (70, 80):
        audit(w, Path(sys.argv[1]))
