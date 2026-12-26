"""Exhaustive leave-one-training-user-out. Outputs are aggregate only."""

import time
from collections import Counter

import numpy as np
from evaluate import changes
from plans import Plans, fit, load, locked


def predict(m, r, value, x, o):
    j = m.apply(x[:, :5])
    a = r[j]
    return np.stack([a, np.where(value[j, a] - value[j, o] > 0.01, a, o)])


def main():
    p = Plans()
    d = load(60)
    base = p.m.tree_
    wins = {w: load(w) for w in (70, 80)}
    old = {w: np.array(list(map(locked, z["x"]))) for w, z in wins.items()}
    baseline = {
        w: predict(p.m, p.r, base.value[:, :, 0] - 0.003 * p.cost, z["x"], old[w])
        for w, z in wins.items()
    }
    rows = {(w, k): [] for w in wins for k in ("refit", "margin")}
    causes = Counter()
    u = np.arange(len(d["x"]))
    start = time.thread_time()
    for rep in u:
        m, r, v = fit(d, np.delete(u, rep), p.cost)
        tree = m.tree_
        same = np.array_equal(tree.feature, base.feature) and np.array_equal(
            tree.threshold, base.threshold
        )
        root = (
            tree.feature[0] != base.feature[0] or tree.threshold[0] != base.threshold[0]
        )
        kind = "root" if root else "internal" if not same else "leaves"
        causes[kind] += 1
        for w, z in wins.items():
            idx = np.arange(len(z["x"]))
            pred = predict(m, r, v, z["x"], old[w])
            for key, a, b in zip(("refit", "margin"), pred, baseline[w]):
                move = a != b
                if not move.any():
                    rows[w, key].append((0.0, 0.0, 0.0, 0.0))
                    continue
                j = idx[move]
                changed = changes(z["top"][j, a[j]], z["top"][j, b[j]])
                diff = z["n"][j, a[j]] - z["n"][j, b[j]]
                rows[w, key].append(
                    (
                        move.mean(),
                        changed.sum() / len(idx),
                        diff.sum() / len(idx),
                        (diff <= -0.1).sum() / len(idx),
                    )
                )
                causes[w, key, kind, "any"] += 1
                if move.mean() >= 0.1:
                    causes[w, key, kind, "large"] += 1
        if (rep + 1) % 500 == 0:
            print("PROGRESS", rep + 1, flush=True)
    print("FITS", len(u), round(time.thread_time() - start, 4))
    for kind in ("leaves", "internal", "root"):
        print("STRUCTURE", kind, causes[kind])
    for (w, k), vals in rows.items():
        a = np.array(vals)
        print(
            "LOO",
            w,
            k,
            len(a),
            int((a[:, 0] > 0).sum()),
            int((a[:, 0] >= 0.1).sum()),
            *np.round(np.quantile(a, [0.5, 0.95, 0.99, 1], axis=0).T.ravel(), 8),
        )
        for kind in ("leaves", "internal", "root"):
            print(
                "CAUSE",
                w,
                k,
                kind,
                causes[w, k, kind, "any"],
                causes[w, k, kind, "large"],
            )


if __name__ == "__main__":
    main()
