"""Ensure empty, short and overlapping lists do not lose or repeat seats."""

import numpy as np
from prefix_tradeoff import splice


def test_splice():
    a = np.array([list(range(1, 11)), [3, 2, 1] + [-1] * 7, [-1] * 10])
    b = np.array(
        [[2, 4, 11, 12, 13, 14, 15, 16, 17, 18], [1, 2, 3] + [-1] * 7, [-1] * 10]
    )
    for k in range(11):
        z = splice(a, b, k)
        for i in range(len(a)):
            p = list(a[i, :k])
            expected = p + [v for v in b[i] if v > 0 and v not in p]
            assert z[i].tolist() == (expected + [-1] * 10)[:10]
    print("PASS all 11 prefixes, gaps, repeats and empty lists")


if __name__ == "__main__":
    test_splice()
