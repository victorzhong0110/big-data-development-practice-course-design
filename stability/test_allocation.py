import unittest

import numpy as np
from allocation import score_order


class Order(unittest.TestCase):
    def test_objectives_and_ties(self):
        x = np.array([[0.2, 4], [0.1, 1], [0.15, 3], [0.15, 3]])
        tie = np.array([4, 3, 2, 1])
        idx = score_order(x, tie, 2)
        self.assertEqual(idx["risk"].tolist(), [1, 3])
        self.assertEqual(idx["cost"].tolist(), [0, 3])
        for k, v in idx.items():
            self.assertTrue(np.array_equal(v, score_order(x, tie, 4)[k][:2]))
            self.assertEqual(len(set(v)), 2)

    def test_budget(self):
        x = np.ones((4, 2))
        self.assertEqual(score_order(x, np.arange(4), 0)["cost"].size, 0)
        for k in [-1, 5]:
            with self.assertRaises(ValueError):
                score_order(x, np.arange(4), k)


if __name__ == "__main__":
    unittest.main()
