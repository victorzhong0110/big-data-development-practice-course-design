"""Synthetic tests of eligibility, rank stability, quotas and actual channel calls."""

import unittest

import numpy as np
from engine import best
from live import Live, compact, merge, protect
from pools import union
from replay import overlap


class Stub:
    def __init__(self):
        self.calls = []

    def aux(self, q, ids=None, mask=7):
        self.calls.append((mask, ids is None))
        return [np.arange(120 if ids is None else len(ids), dtype=float)] * 3

    def common(self, q, ids, ranks):
        return np.zeros((len(ids), 10))


class Spy(Live):
    def __init__(self):
        self.e = Stub()

    def rank(self, key, ids, x):
        return ids[:100]

    def local(self, q, key="ST"):
        self.e.calls.append(key)
        return q[5]


class TestRoles(unittest.TestCase):
    def test_path(self):
        q = (1, None, None, None, None, np.arange(100, dtype="i4"))
        for key, calls in [
            ("ST", ["ST"]),
            ("ALS25", ["ST", (2, True)]),
            ("S", [(2, True), (4, False)]),
            ("D", [(1, True), (4, False)]),
            ("DS", [(3, True), (4, False)]),
            ("B", [(7, True)]),
            ("PB", ["ST", (7, True)]),
        ]:
            live = Spy()
            ids = live.act(q, key)
            self.assertEqual(live.e.calls, calls)
            self.assertEqual(len(set(ids)), 100)

    def test_ties(self):
        rng = np.random.default_rng(0)
        for n in [0, 5, 100, 101, 10000]:
            for pct in (0, 0.1, 1):
                z = rng.integers(-3, 4, n).astype(float)
                z[rng.random(n) < pct] = -np.inf
                np.testing.assert_array_equal(compact(z), best(z))

    def test_head(self):
        h = np.arange(100)
        ext = np.arange(50, 150)
        y = protect(h, ext)
        np.testing.assert_array_equal(y, np.r_[h[:10], ext[:90]])
        np.testing.assert_array_equal(protect(h[:0], ext), ext)
        np.testing.assert_array_equal(merge(h, ext, 15), np.r_[h[:85], ext[50:65]])
        self.assertEqual(overlap(h, ext), [100, 10, 25, 50, 0])

    def test_ranks(self):
        ids, r = union([np.array([8, 5]), np.array([6, 8])])
        np.testing.assert_array_equal(ids, [5, 6, 8])
        np.testing.assert_array_equal(r, [[2, 101], [101, 1], [1, 2]])


if __name__ == "__main__":
    unittest.main()
