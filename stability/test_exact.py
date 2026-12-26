import ctypes as ct
import os
import unittest

import numpy as np
from engine import Engine
from exact import Lean, Live, Stream, equal
from ranking import columns


class Exact(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.s = Stream(os.environ.get("EXACT_ROOT", "work/exact"))

    def test_layout(self):
        rng = np.random.default_rng(42)
        for width in (1, 17, 10000):
            table = rng.normal(size=(31, width)).astype("f4")
            for count in (0, 1, 2, 39):
                idx = rng.integers(31, size=count, dtype="i4")
                w = rng.random(count, dtype="f4")
                equal(self.s(table, idx, w), np.einsum("i,ij->j", w, table[idx]))

    def test_rounding(self):
        rng = np.random.default_rng(42)
        x = rng.random((70, 10000), dtype="f4")
        w = x[0, :70].copy()
        ref = np.einsum("i,ij->j", w, x)
        equal(self.s(x, np.arange(70, dtype="i4"), w), ref)
        fused = np.zeros_like(ref)
        for row, v in zip(x, w):
            fused[:] = row.astype(float) * float(v) + fused
        print("ROUNDING_DIAGNOSTIC", int((fused != ref).sum()))

    def test_reject(self):
        x = np.ones((2, 10000), "f4")
        w = np.ones(2, "f4")
        for idx in ([0, -1], [2, 0], [1]):
            with self.assertRaises(ValueError):
                self.s(x, np.array(idx, "i4"), w)
        with self.assertRaises(ct.ArgumentError):
            self.s(x[:, ::-1], np.array([0, 1], "i4"), w)

    def test_ties_and_empty(self):
        e = object.__new__(Engine)
        e.aux = lambda q, ids, mask: [
            np.zeros(len(ids)),
            np.resize(np.array([1, 1, 0, -1], "f4"), len(ids)),
            np.zeros(len(ids), "f4"),
        ]
        e.common = lambda q, ids, r: np.zeros((len(ids), 10), "f4")
        for n in (0, 1, 4, 100):
            q = (None,) * 5 + (np.arange(n, dtype="i4")[::-1].copy(),)
            baseline = object.__new__(Live)
            fast = object.__new__(Lean)

            def echo(k, ids, x):
                return x if len(ids) else ids

            for b in (baseline, fast):
                b.e = e
                b.cols = {"ST": columns("ST")}
                b.rank = echo
            equal(baseline.local(q), fast.local(q))


if __name__ == "__main__":
    unittest.main()
