"""Secondary paired check of the frozen crossUnion arm and loss-budget reranking."""

import sys
from pathlib import Path

import numpy as np
from compare import delta
from rank_control import Window


def check(path, seed, model, penalty=None):
    win = Window(path, seed)
    d = win.d
    score = model.predict(win.features, num_threads=3)
    base = win.order(score, win.masks[0])
    n, r, _ = d.metrics(base)
    with np.load(path / f"arms{seed}.npz") as f:
        np.testing.assert_array_equal(f["uid"], d.uid)
        assert f["names"][21] == "W4DST"
        fixed = f["n"][:, 21]
        print(
            "PAIR",
            path.name,
            seed,
            round(n.mean(), 7),
            delta(n - fixed),
            delta(r - f["r"][:, 21]),
        )
    groups = [d.cnt <= 20, (d.cnt > 20) & (d.cnt <= 50), d.cnt > 50]
    for mask in groups:
        print("VERSUS_FIXED", mask.sum(), delta((n - fixed)[mask]))
    pop = np.bincount(d.m)
    freq = pop[np.searchsorted(d.ids, base)]
    options = []
    for alpha in (
        [0, 0.025, 0.05, 0.1, 0.15, 0.2, 0.3]
        if penalty is None
        else sorted({0, penalty})
    ):
        values = -np.log(11 + np.arange(100)) - alpha * np.log(freq)
        values[base < 0] = -np.inf
        idx = np.argsort(-values[:, 3:], kind="stable")[:, :7] + 3
        top = np.hstack([base[:, :3], np.take_along_axis(base, idx, 1)])
        if alpha == 0:
            np.testing.assert_array_equal(top, base[:, :10])
        diff = d.metrics(top)[0] - n
        cov = len(np.unique(top[top > 0]))
        lows = [float(delta(diff[m]).split()[1]) for m in groups]
        print("RERANK", alpha, round((n + diff).mean(), 7), cov, delta(diff), lows)
        if min(lows) >= -0.005:
            options.append((cov, -alpha))
    return -max(options)[1]


if __name__ == "__main__":
    root = Path(sys.argv[1])
    model = Window(root / "early/50", 42).fit("cross")
    penalty = check(root / "60", 42, model)
    print("LOCK", penalty)
    for seed in [42, 17, 73]:
        for win in ["70", "80"]:
            check(root / win, seed, model, penalty)
