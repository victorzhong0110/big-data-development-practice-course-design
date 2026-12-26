import sys
from collections import Counter
from pathlib import Path

import numpy as np
from fraction import Fraction, load
from plans import ACTIONS
from selector import Run, equal, request


def run(w, root):
    p = Fraction(w)
    v = Run(w, root, True)
    e = v.raw.e
    d = load(w)
    counter = Counter()
    ranked = []

    def rank(key, ids, x):
        if not len(ids):
            return ids
        pred = v.raw.models[key].predict(x, num_threads=1)
        ranked.append((key, ids, x, pred))
        return ids[np.lexsort((ids, -pred))[:100]]

    v.raw.rank = v.fast.rank = rank
    nscore = 0
    for i, uid in enumerate(e.d.uid):
        ref = request(e, i, v.s)
        q = v.prepare(e, i, v.s)
        for a, b in zip(ref[1:], q[1:], strict=True):
            equal(a, b)
        k = p.pick_user("sticky", q[4], uid)
        arm = ACTIONS[k]
        ranked.clear()
        old = v.raw.act(ref, arm)
        h = len(ranked)
        new = v.fast.act(q, arm)
        equal(old, new)
        assert len(ranked) == 2 * h
        for x, y in zip(ranked[:h], ranked[h:], strict=True):
            assert x[0] == y[0]
            nscore += len(x[3])
            for a, b in zip(x[1:], y[1:], strict=True):
                equal(a, b)
        np.testing.assert_array_equal(
            np.pad(e.d.ids[new[:10]], (0, max(0, 10 - len(new))), constant_values=-1),
            d["top"][i, k],
        )
        if not len(q[5]) or not len(new):
            counter[(len(q[5]), arm, len(new))] += 1
        if (i + 1) % 1000 == 0:
            print("CHECK", w, i + 1, flush=True)
    print("PASS", w, e.d.n, *v.select.count, nscore, flush=True)
    for (n, a, r), count in sorted(counter.items()):
        print("EMPTY", w, n, a, r, count)


if __name__ == "__main__":
    for w in (70, 80):
        run(w, Path(sys.argv[1]))
