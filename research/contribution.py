"""Exploratory decomposition, keeping W weight four in every coalition."""

import sys
from math import comb
from pathlib import Path

import numpy as np
from compare import delta
from rank_control import Window


def replay(win):
    d = win.d
    print("WINDOW", d.d.name)
    rank = win.ranks.astype(float)
    weights = np.where(rank <= 100, 1 / (10 + rank), 0.0)
    outcome = []
    for mask in range(8):
        scores = np.zeros(len(rank))
        # Preserve floating-point addition order of action_cache.
        for j in range(3):
            if mask & (1 << j):
                scores += weights[:, j + 1]
        scores += 4 * weights[:, 0]
        top = win.order(scores, scores > 0)
        if mask == 0:
            np.testing.assert_array_equal(top, win.w)
        if mask == 7:
            with np.load(d.d / "arms42.npz") as f:
                np.testing.assert_array_equal(top[:, :10], f["top"][:, 21])
                np.testing.assert_allclose(d.metrics(top)[1], f["r"][:, 21])
            restricted = win.order(scores, win.inside)
            old = d.metrics(restricted)
            print("REORDER", delta(old[0] - outcome[0][0]))
            print("EXTRA", delta(d.metrics(top)[0] - old[0]))
        n, r, h = d.metrics(top)
        outcome.append((n, r))
        print(
            "COALITION",
            mask,
            round(n.mean(), 7),
            round(r.mean(), 7),
            len(np.unique(top[:, :10][top[:, :10] > 0])),
            delta(n - outcome[0][0]),
            delta(r - outcome[0][1]),
        )
    z = np.array(outcome)
    total = 0
    for j, key in enumerate(["D90", "Signed", "Tags"]):
        bit = 1 << j
        value = sum(
            (z[s | bit] - z[s]) / (3 * comb(2, s.bit_count()))
            for s in range(8)
            if not s & bit
        )
        total += value
        print(
            "MARGINAL",
            key,
            delta(value[0]),
            delta(value[1]),
            "last",
            delta(z[7, 0] - z[7 - bit, 0]),
        )
    np.testing.assert_allclose(total, z[7] - z[0], atol=1e-12)
    for mask in [d.cnt <= 20, (d.cnt > 20) & (d.cnt <= 50), d.cnt > 50]:
        print("SEGMENT", mask.sum(), delta((z[7, 0] - z[0, 0])[mask]))


for path in sys.argv[1:]:
    replay(Window(Path(path), 42))
