import os
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

import numpy as np
from dispatch import MODES, Dispatch, freeze, use_heap
from selector import Selector, compact, equal


class Four(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.s = Selector(Path(os.environ.get("SELECT_DIR", "work/select")))

    def test_boundaries(self):
        z = np.full(16384, -np.inf)
        z[: 7 * 256 : 256] = 0
        self.assertFalse(use_heap("dynamic", "T", z))
        z[7 * 256] = 0
        self.assertTrue(use_heap("dynamic", "T", z))
        self.assertFalse(use_heap("dynamic", "T", z[:-1]))
        for c in "WDST":
            self.assertEqual(use_heap("als", c, z), c == "S")
        with self.assertRaises(ValueError):
            use_heap("bad", "T", z)

    def test_misleading_sample(self):
        x = np.arange(50977, dtype="f4")
        y = x.copy()
        x[:: len(x) // 64] = -np.inf
        y[:] = -np.inf
        y[:: len(y) // 64] = 1
        self.assertFalse(use_heap("dynamic", "D", x))
        self.assertTrue(use_heap("dynamic", "T", y))
        for mode in MODES:
            eng = object.__new__(Dispatch)
            eng.select = self.s
            eng.mode = mode
            eng.counts = None
            for j in range(3):
                for z in (x, y, x[::-1], np.full(17000, np.nan), np.zeros(0)):
                    equal(eng.pick(j, z), compact(z))

    def test_readonly(self):
        x = np.zeros(10)
        obj = SimpleNamespace(vec=x)
        d = SimpleNamespace(seen=obj)
        freeze(SimpleNamespace(d=d, tag=obj, prof=obj, post=obj))
        with self.assertRaises(ValueError):
            x[0] = 1

    def test_unknown_arm(self):
        with self.assertRaises(ValueError):
            object.__new__(Dispatch).act(None, "ALS45")

    def test_parallel_selector(self):
        def worker(seed):
            rng = np.random.default_rng(seed)
            for i in range(16):
                x = rng.integers(0, 20, 36529).astype("f4")
                x[:: i + 1] = -np.inf
                equal(self.s.aux(x), compact(x))

        with ThreadPoolExecutor(4) as ex:
            list(ex.map(worker, range(8)))


if __name__ == "__main__":
    unittest.main()
