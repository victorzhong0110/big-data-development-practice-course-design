"""Isolate router sensitivity to deletion of training users, not rating rows."""

import numpy as np
from evaluate import changes
from plans import Plans, batch, fit, load, locked


def main():
    p = Plans()
    train = load(60)
    users = np.arange(len(train["x"]))
    windows = {w: load(w) for w in (70, 80)}
    cache = {w: np.array(list(map(locked, d["x"]))) for w, d in windows.items()}
    rng = np.random.default_rng(404)
    for k in (1, 41, 203):
        rows = {}
        for rep in range(64):
            keep = np.delete(users, rng.choice(users, k, replace=False))
            m, r, v = fit(train, keep, p.cost)
            for w, d in windows.items():
                u = np.arange(len(d["x"]))
                o = cache[w]
                for label, price in [("refit", None), ("fee", 0.003), ("margin", 0.01)]:

                    def predict(tree, routes, value):
                        leaf = tree.apply(d["x"][:, :5])
                        a = routes[leaf]
                        return (
                            a
                            if price is None
                            else np.where(value[leaf, a] - value[leaf, o] > price, a, o)
                        )

                    a = predict(m, r, v)
                    base = (
                        batch(p.m, p.r, d)
                        if price is None
                        else p.maps[label][p.m.apply(d["x"][:, :5]), o]
                    )
                    y = d["n"][u, a] - d["n"][u, base]
                    rows.setdefault((w, label), []).append(
                        [
                            (a != base).mean(),
                            changes(d["top"][u, a], d["top"][u, base]).mean(),
                            y.mean(),
                            (y <= -0.1).mean(),
                        ]
                    )
        for (w, key), stats in rows.items():
            v = np.array(stats)
            print(
                "SHOCK",
                w,
                k,
                key,
                len(v),
                int((v[:, 0] > 0).sum()),
                *np.round(np.quantile(v, [0.5, 0.95, 1], axis=0).T.ravel(), 7),
                flush=True,
            )


if __name__ == "__main__":
    main()
