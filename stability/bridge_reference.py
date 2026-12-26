"""Offline comparison only. Recreate studio2/export.py formulas from current factors."""

import sys
from pathlib import Path

import lightgbm as lgb
import numpy as np
from engine import loc
from prefix_tradeoff import splice
from rank_control import Window


def reference(root):
    model = Window(loc(50), 42).fit("cross")
    model.save_model(str(root / "cross.txt"))
    other = lgb.Booster(model_file="work/ad/full.txt")
    for w in (70, 80):
        v = Window(loc(w), 42)
        d = v.d
        ranks = v.ranks.astype(float)
        rr = np.where(ranks <= 100, 1 / (ranks + 10), 0)
        score = rr[:, 1] + rr[:, 2] + rr[:, 3] + 4 * rr[:, 0]
        a = v.order(score, score > 0)
        pred = model.predict(v.features, num_threads=3)
        y = other.predict(v.features, num_threads=1)
        b = v.order(pred, v.masks[0])
        alt = v.order(y, v.masks[0])
        print(
            "MODEL",
            w,
            len(y),
            int(np.sum(y != pred)),
            int(np.sum((b[:, :10] != alt[:, :10]).any(1))),
        )
        prefix = np.select([d.cnt <= 20, d.cnt <= 50], [10, 6], default=7)
        c = np.empty_like(a[:, :10])
        for k in [6, 7, 10]:
            sel = prefix == k
            c[sel] = splice(b[sel, :10], a[sel, :10], k)
        for key, z in zip("ABC", [a, b, c], strict=True):
            top = z[:, :10]
            n, r, _ = d.metrics(top)
            print(
                "REFERENCE",
                w,
                key,
                d.n,
                round(n.mean(), 8),
                round(r.mean(), 8),
                len(np.unique(top[top > 0])),
                int((top[:, 0] < 0).sum()),
                flush=True,
            )
        np.savez(root / f"reference{w}.npz", uid=d.uid, a=a, b=b, c=c)


if __name__ == "__main__":
    reference(Path(sys.argv[1]))
