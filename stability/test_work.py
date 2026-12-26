import unittest
from types import SimpleNamespace as NS

import numpy as np
from work_check import interval, rho
from work_probe import count_work
from work_rank import K, top, weights


class Probe(unittest.TestCase):
    def test_metadata(self):
        e = NS(
            near=np.array([[1, 0], [2, -1], [1, -1]]),
            prof=NS(indptr=np.array([0, 2, 2]), indices=np.array([0, 2])),
            post=NS(indptr=np.array([0, 3, 4, 8])),
            d=NS(
                eval=np.array([1, 0]),
                seen=NS(indptr=np.array([0, 1, 4])),
                m=np.array([1, 0, 1, 2]),
                r=np.array([1, 4, 3, 5]),
            ),
        )
        x, _, _ = count_work(e, [0, 1])
        np.testing.assert_array_equal(x, [[3, 7, 2, 2], [0, 0, 0, 0]])
        e.near[0] = [-1, 1]
        with self.assertRaises(AssertionError):
            count_work(e, [0])

    def test_top(self):
        tie = np.arange(500)[::-1]
        np.testing.assert_array_equal(top(np.ones(500), tie), tie[:K])

    def test_nnls(self):
        x = np.array([[0, 0], [1, 0], [0, 1], [1, 1]])
        np.testing.assert_allclose(weights(x, x[:, 0] - x[:, 1]), [1, 0])

    def test_association(self):
        x = np.arange(80, dtype=float)
        self.assertAlmostEqual(rho(x, -x), -1)
        np.testing.assert_allclose(interval(x, x, (x, x)), 0)
        self.assertTrue(np.isnan(rho(x, np.zeros_like(x))))


if __name__ == "__main__":
    unittest.main()
