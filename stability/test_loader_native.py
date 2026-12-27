"""Optional integration check for the actual local selector, without a model."""
import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS

import numpy as np
from loader_guard import Trace
from test_loader_guard import module, substitute


def reference(z):
    valid = np.flatnonzero(np.isfinite(z))
    return valid[np.argsort(-z[valid], kind="stable")[:100]]


class Native(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        root = Path(temp.name)
        subprocess.run(["g++", "-O2", "-shared", "-fPIC", "-std=c++17",
                        str(Path(__file__).with_name("select100.cpp")),
                        "-o", str(root/"select100.so")], check=True)
        exact = NS(Live=None, Stream=None, equal=None, request=None,
                   vector=lambda dt, n: np.ctypeslib.ndpointer(
                       dtype=dt, ndim=n, flags=("C_CONTIGUOUS", "ALIGNED")))
        with substitute(dict(engine=NS(best=reference), pools=NS(compact=reference),
                             exact=exact)):
            cls.selector = module("selector").Selector(root)

    def test_native_vs_stable_sort(self):
        rng = np.random.default_rng(42)
        for dtype in ("f4", "f8"):
            for size in (0, 1, 99, 100, 101, 10000):
                for _ in range(10):
                    z = rng.integers(-10, 11, size=size).astype(dtype)
                    z[::13] = -np.inf
                    for picker in (self.selector.primary, self.selector.aux):
                        ids, path = picker(z, report=True)
                        self.assertEqual(path, "native")
                        np.testing.assert_array_equal(ids, reference(z))

    def test_real_return_codes(self):
        t = Trace("all")
        for channel, picker, z in (
            ("W", self.selector.primary, np.array([np.nan, 4.])),
            ("D", self.selector.aux, np.arange(8.)[::2]),
            ("S", self.selector.aux, np.ones(5,"f4")),
            ("T", self.selector.aux, np.array([-np.inf,3.]))):
            np.testing.assert_array_equal(t.call(channel, picker, z), reference(z))
        self.assertEqual(t.paths, dict(W="native-fallback", D="layout-fallback",
                                       S="native", T="native"))
