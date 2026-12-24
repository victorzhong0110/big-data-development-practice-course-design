"""Compare user-conditioned policies with fixed and matched-proportion controls."""

import sys
from pathlib import Path

import numpy as np
from compare import delta
from sklearn.ensemble import RandomForestRegressor

root = Path(sys.argv[1])


def read(win, seed=42):
    path = root / ("early/50" if win == "50" else win)
    with np.load(path / f"arms{seed}.npz") as f:
        return {k: f[k] for k in f.files}


def report(name, z, action, ref, detail=False):
    i = np.arange(len(action))
    v = z["n"][i, action]
    r = z["r"][i, action]
    a = z["top"][i, action]
    hist = z["x"][:, 0]
    print(
        "POLICY",
        name,
        round(v.mean(), 7),
        round(r.mean(), 7),
        len(np.unique(a[a > 0])),
        (a[:, 0] < 0).sum(),
        "vsW",
        delta(v - z["n"][:, 17]),
        "vsFixed",
        delta(v - z["n"][:, ref]),
    )
    if detail:
        freq = np.bincount(action, minlength=z["n"].shape[1])
        rnd = np.random.default_rng(42).permutation(action)
        print(
            "ALLOCATION",
            name,
            freq.tolist(),
            "vsShuffle",
            delta(v - z["n"][i, rnd]),
            "vsMix",
            delta(v - z["n"] @ (freq / len(i))),
        )
        for mask in [hist <= 20, (hist > 20) & (hist <= 50), hist > 50]:
            print(
                "SEGMENT",
                name,
                mask.sum(),
                delta((v - z["n"][:, 17])[mask]),
                np.bincount(action[mask], minlength=len(freq)).tolist(),
            )
    return v


def fit(t, cols):
    y = t["n"][:, cols]
    return RandomForestRegressor(
        n_estimators=100, max_depth=5, min_samples_leaf=100, random_state=42, n_jobs=2
    ).fit(t["x"], y - t["n"][:, 17:18])


for train in (sys.argv[2:] or ("60", "50")):
    t = read(train)
    assert t["names"][17] == "W"
    ref = t["n"].mean(0).argmax()
    print(
        "TRAIN",
        train,
        t["names"][ref],
        list(zip(t["names"].tolist(), t["n"].mean(0).round(7).tolist())),
    )
    sets = {"all": np.arange(22), "light": np.arange(17, 20)}
    models = {k: fit(t, c) for k, c in sets.items()}
    for win in ("70", "80"):
        for seed in [42, 17, 73]:
            z = read(win, seed)
            np.testing.assert_array_equal(z["names"], t["names"])
            print("WINDOW", train, win, seed)
            if seed == 42:
                for j in [17, 18, 19, 20, 21]:
                    report(z["names"][j], z, np.full(len(z["n"]), j), ref)
            scores = {}
            for name, c in sets.items():
                action = c[models[name].predict(z["x"]).argmax(1)]
                scores[name] = report(name, z, action, ref, seed == 42)
            print("ALL_MINUS_LIGHT", delta(scores["all"] - scores["light"]))
