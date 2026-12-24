"""Small deterministic checks without access to the ratings or the compiled index."""

import unittest

import numpy as np
from conditional import conditional
from engine import Engine, best
from gate import Gate
from ranking import columns
from tail import merge


class Paths(unittest.TestCase):
    def test_tail(self):
        ids = np.arange(100)
        extra = np.arange(95, 195)
        actual = merge(ids, extra, 25)
        np.testing.assert_array_equal(actual, np.r_[ids[:75], np.arange(100, 125)])
        np.testing.assert_array_equal(
            merge(np.array([-1]), np.array([5, 1, -1]), 10), [5, 1]
        )
        np.testing.assert_array_equal(merge(ids, ids, 50), ids)

    def test_seats(self):
        t = np.array([False, True, True])
        y = conditional(t, np.array([1, 1, 4]))
        np.testing.assert_array_equal(y, [0.5, 0.5, 1])
        self.assertEqual(y.sum(), t.sum())

    def test_tree(self):
        g = Gate.__new__(Gate)
        g.key = "history"
        g.trees = [(0, 2.0, 1.0, -1.0), (1, 0.0, 2.0, 0.0)]
        np.testing.assert_array_equal(g.batch([[2, 1], [3, 0]]), [0.5, 0.5])

    def test_lexical(self):
        np.testing.assert_array_equal(
            best(np.array([-np.inf, 0.0, 3.0, 3.0, 3.0]), 2), [2, 3]
        )
        self.assertEqual(len(best(np.full(105, -np.inf))), 0)

    def test_no_global_scan(self):
        e = Engine.__new__(Engine)
        e.n = 2000
        e.refs = np.arange(e.n, dtype="i4")
        e.itemx = np.zeros((e.n, 4))
        primary = np.array([4, 7, 8], dtype="i4")
        q = (0, np.array([0, 2, 3]), None, None, np.zeros(5), primary, None)

        def aux(q, ids=None, mask=7):
            self.assertIsNotNone(ids)
            self.assertLessEqual(len(ids), 1027)
            self.assertEqual(len(ids), len(set(ids)))
            return [ids.astype(float)] * 3

        e.aux = aux
        a = e.local(q)[1]
        b = e.local(q, 128)[1]
        c = e.local(q, 1024)[1]
        np.testing.assert_array_equal(a, c[:, :19])
        np.testing.assert_array_equal(b, c[:, :22])
        self.assertEqual(columns("ST"), [*range(10), 11, 12, 14, 15, 17, 18])
        self.assertEqual(columns("s1024"), [*range(19), 22, 23, 24])
        empty = (*q[:5], primary[:0], None)
        self.assertEqual(e.local(empty)[1].shape, (0, 19))


if __name__ == "__main__":
    unittest.main()
