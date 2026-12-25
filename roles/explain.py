"""Aggregate leaf decisions and actual additions after duplicate filtering."""

import numpy as np
from compare import delta
from live import OUT, source
from sklearn.tree import DecisionTreeRegressor
from tiny import ACTIONS, Tree, load

tree = Tree()


def walk(j, path):
    t = tree.t
    if t.children_left[j] < 0:
        print("LEAF", j, t.n_node_samples[j], ACTIONS[tree.routes[0.003][j]], *path)
        return
    key = ["count", "span", "gap", "like", "mean"][t.feature[j]]
    for child, op in [(t.children_left[j], "<="), (t.children_right[j], ">")]:
        walk(child, path + [f"{key}{op}{t.threshold[j]:.6g}"])


walk(0, [])
for w in (70, 80):
    d = load(w)
    x = d["x"]
    m = tree.model.apply(x[:, :5])
    a = tree.routes[0.003][m]
    with np.load(OUT / f"{w}-42.npz") as z:
        primary = z["ST"]
        for key in np.unique(a):
            k = ACTIONS[key]
            u = a == key
            src, quota = source(k)
            if quota:
                added = np.minimum(
                    d["ov"][u, 0] - d["ov"][u, 3],
                    np.maximum(quota, (primary[u] < 0).sum(1)),
                )
            else:
                code = np.arange(u.sum(), dtype="i8")[:, None] << 32
                l = z[k][u]
                added = (
                    (l >= 0) & ~np.isin(code + l, code + primary[u], kind="sort")
                ).sum(1)
            print(
                "PROFILE",
                w,
                k,
                u.sum(),
                *np.round(np.median(x[u, :5], axis=0), 3),
                round(added.mean(), 3),
                *[
                    round((d[f][u, key] - d[f][u, ACTIONS.index("B")]).mean(), 6)
                    for f in ("n", "r")
                ],
            )
train = load(60)
y = train["n"] + 0.25 * train["r"]
for label, cols in [("gap", [2]), ("noGap", [0, 1, 3, 4]), ("count", [0])]:
    fitted = DecisionTreeRegressor(
        max_depth=4, min_samples_leaf=120, random_state=42
    ).fit(train["x"][:, cols], y - y[:, 0, None])
    for w in (70, 80):
        d = load(w)
        gain = fitted.predict(d["x"][:, cols]) - 0.003 * tree.c
        a = tree.allowed[gain[:, tree.allowed].argmax(1)]
        ref = tree.routes[0.003][tree.model.apply(d["x"][:, :5])]
        u = np.arange(len(a))
        print(
            "REFIT",
            w,
            label,
            round((a != ref).mean(), 6),
            *[
                v
                for k in ("n", "r")
                for v in [round(d[k][u, a].mean(), 7), delta(d[k][u, a] - d[k][u, ref])]
            ],
            *[f"{k}={n}" for k, n in zip(ACTIONS, np.bincount(a)) if n],
        )
