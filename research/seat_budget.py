"""Exploratory offline seat allocation with the exact C quota histogram."""

import sys
from pathlib import Path

import numpy as np
from compare import delta
from prefix_tradeoff import splice
from rank_control import Window


def run(path, seed, model):
    win = Window(path, seed)
    d = win.d
    scores = model.predict(win.features, num_threads=3)
    b = win.order(scores, win.masks[0])
    with np.load(path / f"arms{seed}.npz") as x:
        np.testing.assert_array_equal(d.uid, x["uid"])
        assert x["names"][21] == "W4DST"
        a = x["top"][:, 21]
    original = np.select([d.cnt <= 20, d.cnt <= 50], [10, 6], default=7)
    lists = {k: splice(b[:, :10], a, k) for k in (6, 7, 10)}
    radix = int(d.ids.max()) + 1
    codes = win.row * radix + win.mid

    def lookup(v):
        key = np.arange(d.n)[:, None] * radix + v
        use = v > 0
        idx = np.searchsorted(codes, key[use])
        np.testing.assert_array_equal(codes[idx], key[use])
        out = np.zeros(v.shape)
        out[use] = scores[idx]
        return out

    discount = 1 / np.log2(np.arange(2, 12))
    spread = np.ptp(lookup(b), axis=1).clip(min=1e-6)
    quality = {k: lookup(v) @ discount / spread for k, v in lists.items()}

    # When the two lists agree, there is no predicted loss from a substitution.
    def assign(prefer10):
        idx = np.argsort(-prefer10, kind="stable")[: (original == 10).sum()]
        result = np.full(d.n, 7)
        result[idx] = 10
        cost = quality[7] - quality[6]
        cost[idx] = np.inf
        result[np.argsort(cost, kind="stable")[: (original == 6).sum()]] = 6
        np.testing.assert_array_equal(np.sort(result), np.sort(original))
        return result

    choice = assign(quality[10] - quality[7])

    # All assignments frozen before evaluation.
    def show(k):
        return np.select(
            [(k == j)[:, None] for j in lists], list(lists.values()), default=-1
        )

    base = show(original)
    out = show(choice)
    n = d.metrics(out)[0]
    ref = d.metrics(base)[0]
    expectation = sum((choice == k).mean() * d.metrics(v)[0] for k, v in lists.items())
    print(
        "BUDGET",
        path.name,
        seed,
        (choice != original).sum(),
        round(ref.mean(), 7),
        round(n.mean(), 7),
        len(np.unique(out[out > 0])),
        "vsC",
        delta(n - ref),
        "vsMix",
        delta(n - expectation),
    )
    for group in (10, 6, 7):
        mask = original == group
        print(
            "GROUP",
            mask.sum(),
            [(choice[mask] == k).sum().item() for k in [10, 6, 7]],
            delta((n - ref)[mask]),
        )


if __name__ == "__main__":
    root = Path(sys.argv[1])
    model = Window(root / "early/50", 42).fit("cross")
    for seed in [42, 17, 73]:
        for win in ["70", "80"]:
            run(root / win, seed, model)
