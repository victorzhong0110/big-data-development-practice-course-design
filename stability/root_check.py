"""Only probe the 29 training deletions where the refitted root changed."""

import numpy as np
from evaluate import changes
from plans import OPTIONS, Plans, batch, fit, load, utility
from sklearn.tree import DecisionTreeRegressor


def root(m):
    return m.tree_.feature[0], m.tree_.threshold[0]


def constrained(train, wins, subset, split, cost):
    col, bound = split
    y = utility(train)
    result = {w: np.full(len(z["x"]), -1, int) for w, z in wins.items()}
    for left in (False, True):
        sel = subset[(train["x"][subset, col] <= bound) == left]
        model = DecisionTreeRegressor(
            max_depth=3, min_samples_leaf=120, random_state=42
        ).fit(train["x"][sel, :5], (y[sel] - y[sel, 0, None]))
        values = model.tree_.value[:, :, 0] - 0.003 * cost
        plans = OPTIONS[values[:, OPTIONS].argmax(1)]
        for w, d in wins.items():
            use = (d["x"][:, col] <= bound) == left
            result[w][use] = plans[model.apply(d["x"][use, :5])]
    return result


def run():
    d = load(60)
    p = Plans()
    wins = {w: load(w) for w in (70, 80)}
    ids = np.arange(len(d["x"]))
    locked = root(p.m)
    base = constrained(d, wins, ids, locked, p.cost)
    old = {w: batch(p.m, p.r, z) for w, z in wins.items()}
    for w in wins:
        print("REFERENCE", w, *(locked), int((old[w] != base[w]).sum()), flush=True)
    stats = {w: [] for w in wins}
    for j in ids:
        keep = np.delete(ids, j)
        m, r, _ = fit(d, keep, p.cost)
        if root(m) == locked:
            continue
        fixed = constrained(d, wins, keep, locked, p.cost)
        for w, z in wins.items():
            u = np.arange(len(old[w]))
            a = batch(m, r, z)
            b = fixed[w]
            stats[w].append(
                [
                    (a != old[w]).mean(),
                    (b != base[w]).mean(),
                    changes(z["top"][u, a], z["top"][u, old[w]]).mean(),
                    changes(z["top"][u, b], z["top"][u, base[w]]).mean(),
                    (z["n"][u, b] - z["n"][u, base[w]]).mean(),
                ]
            )
    for w, rows in stats.items():
        if not rows:
            print("NO_ROOT_CHANGE", w)
            continue
        x = np.array(rows)
        print(
            "ROOT",
            w,
            len(rows),
            *np.round(x.mean(0), 8),
            *np.round(x.max(0), 8),
            int((x[:, 1] >= 0.1).sum()),
        )


if __name__ == "__main__":
    run()
