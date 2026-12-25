"""Replay the rounded first-run tree on the second run's action outcomes."""

import numpy as np
from compare import delta
from tiny import ACTIONS, Tree, load


def first(x):
    count, span, gap, like = x[:4]
    if gap > 136.106:
        return "B"
    if span <= 1066.08:
        return "ST" if count > 46.5 and like > 0.346085 else "DS"
    return "ALS25" if like > 0.223328 and gap <= 61.0962 else "DS"


if __name__ == "__main__":
    tree = Tree()
    for w in (70, 80):
        d = load(w)
        u = np.arange(len(d["x"]))
        initial = np.array([ACTIONS.index(first(x)) for x in d["x"]])
        refit = tree.routes[0.003][tree.model.apply(d["x"][:, :5])]
        flip = initial != refit
        for j in np.unique(initial):
            ix = initial == j
            print(
                "FLOW",
                w,
                ACTIONS[j],
                ix.sum(),
                *[f"{k}={v}" for k, v in zip(ACTIONS, np.bincount(refit[ix])) if v],
            )
        for f in ("n", "r"):
            z = d[f][u, initial]
            print(
                "FIXED",
                w,
                f,
                round(z.mean(), 7),
                delta(z - d[f][:, ACTIONS.index("B")]),
            )
            diff = d[f][u, refit] - z
            print(
                "TRANSFER",
                w,
                f,
                flip.sum(),
                len(u),
                round(z.mean(), 7),
                delta(diff),
                delta(diff[flip]) if flip.any() else "none",
                int((diff > 0).sum()),
                int((diff < 0).sum()),
            )
