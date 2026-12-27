"""Research-only: single request, no sharing across policies or users."""

import ctypes as ct
from pathlib import Path

import numpy as np
from engine import best
from live import Live


def vector(dtype, ndim):
    return np.ctypeslib.ndpointer(
        dtype=dtype, ndim=ndim, flags=("C_CONTIGUOUS", "ALIGNED")
    )


class Stream:
    def __init__(self, root):
        self.fn = ct.CDLL(str(Path(root).resolve() / "stream.so")).stream
        self.fn.restype = ct.c_int
        self.fn.argtypes = [ct.c_int] * 3 + [
            vector("i4", 1),
            vector("f4", 1),
            vector("f4", 2),
            vector("f4", 1),
        ]

    def __call__(self, table, idx, w):
        if len(idx) != len(w) or max(*table.shape, len(w)) > 2**31 - 1:
            raise ValueError("shape")
        # Width-one einsum can use a different reduction order. Native path only
        # for the verified project layout. Keep the original reference for others.
        if table.shape[1] != 10000:
            if np.any((idx < 0) | (idx >= table.shape[0])):
                raise ValueError("index")
            return np.einsum("i,ij->j", w, table[idx])
        out = np.zeros(table.shape[1], "f4")
        if self.fn(*table.shape, len(w), idx, w, table, out):
            raise ValueError("index")
        return out


def request(e, i, reduce, verify=None, primary_picker=None):
    d = e.d
    sl = slice(*d.seen.indptr[d.eval[i] : d.eval[i] + 2])
    seen, r, t = d.m[sl], d.r[sl], d.t[sl]
    pos = r >= 4
    like = seen[pos]
    ts = t[pos]
    wt = (
        np.exp2((ts.astype(float) - ts.max()) / (90 * 86400))
        if len(ts)
        else np.empty(0)
    )
    ux = np.array(
        [len(t), np.ptp(t) / 86400, (e.cut - t.max()) / 86400, pos.mean(), r.mean()],
        dtype="f4",
    )
    col = e.inv[like]
    ok = col >= 0
    if ok.any():
        age = ts[ok].astype(float)
        w = np.exp2((age - age.max()) / (365 * 86400)).astype("f4")
        ix = col[ok]
        z = reduce(e.ease, ix, w)
        if verify is not None:
            equal(z, np.einsum("i,ij->j", w, e.ease[ix]))
            verify.append(len(ix))
        viewed = e.inv[seen]
        z[viewed[viewed >= 0]] = 0
        z[z <= 0] = -np.inf
        top = best(z) if primary_picker is None else primary_picker(z)
        primary = e.pick[top]
        signal = z[top]
    else:
        primary = np.empty(0, "i4")
        signal = np.empty(0, "f4")
    return (i, seen, like, wt, ux, primary, signal)


def equal(a, b):
    if a.shape != b.shape or a.dtype != b.dtype or a.tobytes() != b.tobytes():
        raise AssertionError((a.shape, b.shape, a.dtype, b.dtype))


class Lean(Live):
    def local(self, q, key="ST"):
        if key != "ST":
            return super().local(q, key)
        ids = q[5]
        if not len(ids):
            return ids
        # Keep the original three-column reduction layout. D is a zero column.
        x = np.column_stack(self.e.aux(q, ids, 6))
        r = np.empty_like(x)
        for j in (1, 2):
            order = np.lexsort((ids, -x[:, j]))
            r[order, j] = np.arange(1, len(ids) + 1)
        r[x[:, 2] <= 0, 2] = 101
        z = (x - x.mean(0)) / (x.std(0) + 1e-8)
        v = self.e.common(q, ids, np.arange(1, len(ids) + 1))
        feats = np.column_stack((v, x[:, 1:], r[:, 1:], z[:, 1:])).astype("f4")
        return self.rank(key, ids, feats)
