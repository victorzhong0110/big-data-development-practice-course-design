"""Bind isolated copies of the same research methods without patching shared globals."""

import ctypes as ct
import types
from pathlib import Path

import numpy as np
from engine import best
from exact import Live, Stream, equal, request, vector
from pools import compact


def bind(fn, **overrides):
    if not set(overrides) <= set(fn.__code__.co_names):
        raise ValueError("upstream call changed")
    return types.FunctionType(
        fn.__code__,
        {**fn.__globals__, **overrides},
        fn.__name__,
        fn.__defaults__,
        fn.__closure__,
    )


class Selector:
    def __init__(self, root, verify=False):
        lib = ct.CDLL(str(Path(root).resolve() / "select100.so"))
        self.fns = {np.dtype("f4"): lib.top32, np.dtype("f8"): lib.top64}
        self.verify = verify
        self.count = [0, 0]
        for dt, f in self.fns.items():
            f.argtypes = [vector(dt, 1), ct.c_int, vector("i4", 1), ct.c_int]
            f.restype = ct.c_int

    def pick(self, z, primary, report=False):
        ref = best if primary else compact
        if (
            z.dtype not in self.fns
            or z.ndim != 1
            or not z.flags.c_contiguous
            or not z.flags.aligned
            or z.size > 2147483647
        ):
            return (ref(z), "layout-fallback") if report else ref(z)
        out = np.empty(100, "i4")
        n = self.fns[z.dtype](z, len(z), out, int(primary))
        if n < 0:
            return (ref(z), "native-fallback") if report else ref(z)
        ids = out[:n]
        if primary:
            ids = ids.astype(np.intp)
        if self.verify:
            self.count[int(primary)] += 1
            equal(ids, ref(z))
        return (ids, "native") if report else ids

    def primary(self, z, report=False):
        return self.pick(z, True, report)

    def aux(self, z, report=False):
        return self.pick(z, False, report)


class Run:
    def __init__(self, w, root, verify=False):
        self.raw = Live(w)
        self.s = Stream(root)
        self.select = Selector(root, verify)
        self.fast = object.__new__(Live)
        self.fast.__dict__ = self.raw.__dict__.copy()
        for name in ("act", "expand"):
            fn = bind(getattr(Live, name), compact=self.select.aux)
            setattr(self.fast, name, types.MethodType(fn, self.fast))
        self.prepare = bind(request, best=self.select.primary)
        a = self.raw.e.ease
        if (
            a.dtype != np.float32
            or a.shape != (10000, 10000)
            or not a.flags.c_contiguous
            or not a.flags.aligned
        ):
            raise ValueError("unexpected EASE layout")
