import itertools
import unittest

import numpy as np
from tie_control import expected, shortlist


class TieTest(unittest.TestCase):
    def test_straddling_cut(self):
        y = np.array([0, 1, 1, 0, 0, 1, 0, 0, 1, 0, 0, 1])
        s = np.array([3] * 3 + [2] * 5 + [1] * 4)
        disc = 1 / np.log2(np.arange(2, 12))
        values = []
        for a, b, c in itertools.product(
            *[list(itertools.permutations(np.flatnonzero(s == j))) for j in (3, 2, 1)]
        ):
            values.append(y[list(a + b + c)][:10] @ disc / disc[: y.sum()].sum())
        self.assertAlmostEqual(expected(y, s, y.sum()), np.mean(values))

    def test_tie_threshold(self):
        self.assertEqual(
            shortlist(
                np.array([2, 6, 2, 1, 3]),
                np.array([False, True, False, False, False]),
                2,
            ).tolist(),
            [0, 2, 4],
        )

    def test_positives_beyond_shortlist(self):
        self.assertAlmostEqual(expected(np.array([1, 0]), np.array([3, 3]), 2), 0.5)
        self.assertEqual(expected(np.array([], bool), np.array([]), 1), 0)
