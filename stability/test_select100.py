import os
import unittest
from pathlib import Path

import numpy as np
from selector import Selector, best, compact, equal


class Top(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.s = Selector(Path(os.environ.get("SELECT_DIR", "work/select")))

    def check(self, x):
        before = x.tobytes()
        equal(self.s.aux(x), compact(x))
        equal(self.s.primary(x), best(x))
        self.assertEqual(before, x.tobytes())

    def test_boundary(self):
        for dt in ("f4", "f8"):
            for n in (0, 1, 99, 100, 101, 512, 10000):
                for v in (0, -np.inf, np.nan, 1, np.inf):
                    self.check(np.full(n, v, dtype=dt))
                self.check(np.arange(n, dtype=dt)[::-1].copy())

    def test_near_ties(self):
        for dt in ("f4", "f8"):
            x = np.ones(400, dtype=dt)
            x[199:230] = np.nextafter(x[0], x.dtype.type(2))
            x[10:30] = -0.0
            self.check(x)
            self.check(x[::-1])
            self.check(x[::2])

    def test_compact(self):
        rng = np.random.default_rng(13)
        for dt in ("f4", "f8"):
            for n in (99, 100, 101, 1000, 50977):
                for _ in range(25):
                    x = rng.integers(-7, 7, n).astype(dt)
                    x[::7] = -np.inf
                    self.check(x)
                    x[::37] = np.nan
                    x[::103] = np.inf
                    self.check(x)

    def test_all_equal(self):
        x = np.full(1000, 2.0, dtype="f4")
        np.testing.assert_array_equal(self.s.aux(x), np.arange(100))

    def test_repeat(self):
        for n in [200, 1, 0, 500]:
            self.check(np.arange(n, dtype="f8"))


if __name__ == "__main__":
    unittest.main()
