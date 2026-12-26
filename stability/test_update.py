import unittest

import numpy as np
from decision import screen
from plans import rbo, train_transition


class Update(unittest.TestCase):
    def test_order(self):
        a = np.array([[2, 5, -1], [3, 2, 1], [-1, -1, -1]])
        np.testing.assert_allclose(rbo(a, a), 1.0)
        b = a.copy()
        b[0] = [5, 2, -1]
        b[1] = [6, 7, 8]
        b[2] = [4, -1, -1]
        np.testing.assert_allclose(rbo(a, b), [0.9, 0, 0])

    def test_low_support(self):
        for n in (79, 80):
            dd = dict(n=np.tile([0, 1], (n, 1)), r=np.zeros((n, 2)))
            allowed = train_transition(
                dd, np.zeros(n, int), np.ones(n, int), np.zeros(2), False
            )
            self.assertEqual(bool(allowed), n >= 80)

    def test_screen(self):
        d = dict(
            users=100,
            switch=15,
            changed10=10,
            negative=1,
            coverage=98,
            base_coverage=100,
            empty=1,
            base_empty=1,
            ndcg=[0, -0.001, 0.001],
            recall=[0, -0.002, 0.002],
            cpu=[-0.07, -0.09, -0.05],
            p95_ratio=1.05,
        )
        self.assertEqual(screen(d)[0], "REVIEW")
        for k, v in [
            ("switch", 16),
            ("negative", 2),
            ("coverage", 97),
            ("empty", 2),
            ("p95_ratio", 1.051),
            ("recall", [-0.003, -0.004, 0]),
        ]:
            self.assertEqual(screen({**d, k: v})[0], "REJECT")
        self.assertEqual(screen(dict(d, switch=16), True)[0], "REVIEW")
        for z in [
            {},
            dict(d, cpu=[0, 0, 0]),
            dict(d, p95_ratio=float("nan")),
            dict(d, ndcg=[0, -0.002, 0]),
            dict(d, switch=0, negative=0, changed10=0),
        ]:
            self.assertEqual(screen(z)[0], "HOLD")


if __name__ == "__main__":
    unittest.main()
