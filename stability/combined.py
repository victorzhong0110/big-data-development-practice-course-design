"""Hold the full t60 root fixed across ALL deletions. Cross with a switch margin."""

import time

import numpy as np
from leave_one import predict
from plans import OPTIONS, Plans, load, locked, utility
from root_check import root
from sklearn.tree import DecisionTreeRegressor


def main():
    p = Plans()
    col, threshold = root(p.m)
    train = load(60)
    y = utility(train)
    y -= y[:, :1]
    wins = {w: load(w) for w in (70, 80)}
    old = {w: np.array(list(map(locked, z["x"]))) for w, z in wins.items()}
    base = {
        w: predict(p.m, p.r, p.t.value[:, :, 0] - 0.003 * p.cost, z["x"], old[w])
        for w, z in wins.items()
    }
    records = {(w, k): [] for w in wins for k in range(2)}
    start = time.thread_time()
    for left in (False, True):
        ids = np.flatnonzero((train["x"][:, col] <= threshold) == left)
        loc = {
            w: np.flatnonzero((z["x"][:, col] <= threshold) == left)
            for w, z in wins.items()
        }
        # Only the subtree containing the omitted user changes. Fit its full control first.
        for j in range(-1, len(ids)):
            a = ids if j < 0 else np.delete(ids, j)
            m = DecisionTreeRegressor(
                max_depth=3, min_samples_leaf=120, random_state=42
            ).fit(train["x"][a, :5], y[a])
            v = m.tree_.value[:, :, 0] - 0.003 * p.cost
            r = OPTIONS[v[:, OPTIONS].argmax(1)]
            for w, z in wins.items():
                ix = loc[w]
                out = predict(m, r, v, z["x"][ix], old[w][ix])
                ref = base[w][:, ix]
                if j < 0:
                    np.testing.assert_array_equal(out, ref)
                    continue
                for k, (new, b) in enumerate(zip(out, ref)):
                    moved = new != b
                    h = ix[moved]
                    u, t = new[moved], b[moved]
                    records[w, k].append(
                        np.array(
                            [
                                len(h),
                                (z["top"][h, u] != z["top"][h, t]).any(1).sum(),
                                (z["n"][h, u] - z["n"][h, t]).sum(),
                                (z["r"][h, u] - z["r"][h, t]).sum(),
                            ]
                        )
                        / len(old[w])
                    )
    print("CPU_SECONDS", time.thread_time() - start)
    for (w, k), rows in records.items():
        assert len(rows) == len(y)
        x = np.array(rows)
        print(
            "FIX",
            w,
            ("refit", "margin")[k],
            len(x),
            int((x[:, 0] > 0).sum()),
            int((x[:, 0] >= 0.1).sum()),
            *np.round(np.quantile(x, [0, 0.5, 0.95, 0.99, 1], axis=0).T.ravel(), 8),
        )


if __name__ == "__main__":
    main()
