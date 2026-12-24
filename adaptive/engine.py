"""One synchronous request. No validation targets or stored top lists in the serving path."""

import ctypes as ct
from pathlib import Path

import numpy as np
from common import Data
from scipy.sparse import load_npz

ROOT = Path("work/ad")


def loc(win):
    return Path("work") / ("early/50" if str(win) == "50" else str(win))


def ptr(a):
    return a.ctypes.data


def best(z, k=100):
    if len(z) > k:
        edge = np.partition(z, -k)[-k]
        ids = np.flatnonzero((z >= edge) & np.isfinite(z))
    else:
        ids = np.flatnonzero(np.isfinite(z))
    return ids[np.argsort(-z[ids], kind="stable")[:k]]


class Engine:
    def __init__(self, win, seed=42):
        self.d = d = Data(loc(win))
        path = ROOT / str(win)

        def load(k):
            return np.load(path / (k + ".npy"))

        self.ease, self.pick, self.near, self.sim, self.user, self.item = map(
            load,
            ["ease", "pick", "near", "sim", "users" + str(seed), "items" + str(seed)],
        )
        self.n = n = len(d.ids)
        self.inv = np.full(n, -1, "i4")
        self.inv[self.pick] = np.arange(len(self.pick))
        self.valid = self.item.any(1)
        self.tag, self.post, self.prof = [
            load_npz(path / (k + ".npz")) for k in ["tag", "post", "profile"]
        ]
        self.lib = ct.CDLL(str((ROOT / "score.so").resolve()))
        self.scan = self.lib.scan
        self.scan.restype = None
        self.scan.argtypes = (
            [ct.c_int] * 5 + [ct.c_void_p] * 13 + [ct.c_int] + [ct.c_void_p] * 5
        )
        self.pointers = []
        for a in [self.tag, self.post, self.prof]:
            for x, dtype in zip((a.indptr, a.indices, a.data), ("i4", "i4", "f4")):
                assert x.flags.c_contiguous and x.dtype == dtype
                if a is not self.prof:
                    self.pointers.append(ptr(x))
        for a, dt in [
            (self.near, "i4"),
            (self.sim, "f8"),
            (self.user, "f4"),
            (self.item, "f4"),
        ]:
            assert a.flags.c_contiguous and a.dtype == dt
        assert (
            self.near.shape == self.sim.shape == (n, 100)
            and self.user.shape == (d.n, 16)
            and self.item.shape == (n, 16)
        )
        assert (
            self.near.max() < n
            and self.prof.shape == (d.n, self.tag.shape[1])
            and self.tag.shape[0] == n
        )
        self.cut = {
            "50": 1272560297,
            "60": 1422823574,
            "70": 1476381981,
            "80": 1538547585,
        }[str(win)]
        count = np.bincount(d.m)
        self.itemx = np.column_stack(
            [
                count,
                np.bincount(d.m, weights=d.r >= 4) / count,
                np.bincount(d.m, weights=d.t >= self.cut - 90 * 86400) / count,
                np.bincount(d.m, weights=d.r) / count,
            ]
        ).astype("f4")
        self.refs = np.random.default_rng(108).permutation(n).astype("i4")

    def request(self, i):
        d = self.d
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
            [
                len(t),
                np.ptp(t) / 86400,
                (self.cut - t.max()) / 86400,
                pos.mean(),
                r.mean(),
            ],
            dtype="f4",
        )
        col = self.inv[like]
        ok = col >= 0
        if ok.any():
            age = ts[ok].astype(float)
            w = np.exp2((age - age.max()) / (365 * 86400)).astype("f4")
            z = np.einsum("i,ij->j", w, self.ease[col[ok]])
            viewed = self.inv[seen]
            z[viewed[viewed >= 0]] = 0
            z[z <= 0] = -np.inf
            top = best(z)
            primary = self.pick[top]
            signal = z[top]
        else:
            primary = np.empty(0, "i4")
            signal = np.empty(0, "f4")
        return (i, seen, like, wt, ux, primary, signal)

    def aux(self, q, ids=None, mask=7):
        i, seen, like, wt = q[:4]
        if ids is not None:
            assert ids.dtype == np.int32 and ids.flags.c_contiguous
            if len(ids):
                assert ids.min() >= 0 and ids.max() < self.n
        m = self.n if ids is None else len(ids)
        v = [np.zeros(m, x) for x in ("f8", "f4", "f4")]
        a, b = self.prof.indptr[i : i + 2]
        self.scan(
            self.n,
            m,
            mask,
            self.tag.shape[1],
            len(like),
            None if ids is None else ptr(ids),
            ptr(like),
            ptr(wt),
            ptr(self.near),
            ptr(self.sim),
            ptr(self.user[i]),
            ptr(self.item),
            *self.pointers,
            int(b - a),
            ptr(self.prof.indices[a:b]),
            ptr(self.prof.data[a:b]),
            *map(ptr, v),
        )
        if ids is None:
            for j, z in enumerate(v):
                if not mask & (1 << j):
                    continue
                if j == 1:
                    z[~self.valid] = -np.inf
                    if not self.user[i].any():
                        z[:] = -np.inf
                else:
                    z[z <= 0] = -np.inf
                z[seen] = -np.inf
        return v

    def common(self, q, ids, rank):
        x = np.empty((len(ids), 10), "f4")
        x[:, 0] = rank
        x[:, 1:5] = self.itemx[ids]
        x[:, 5:10] = q[4]
        return x

    def full(self, q, mask=7, restrict=False):
        v = self.aux(q, mask=mask)
        pools = [q[5]] + [
            best(z) if mask & (1 << j) else np.empty(0, "i4") for j, z in enumerate(v)
        ]
        ids = np.sort(pools[0]) if restrict else np.unique(np.concatenate(pools))
        ranks = np.full((len(ids), 4), 101, "i4")
        for j, p in enumerate(pools):
            ix = np.searchsorted(ids, p)
            ok = ix < len(ids)
            ok[ok] = ids[ix[ok]] == p[ok]
            ranks[ix[ok], j] = 1 + np.flatnonzero(ok)
        x = self.common(q, ids, ranks[:, 0])
        return ids, np.column_stack([x, ranks[:, 1:], (ranks <= 100).sum(1)]).astype(
            "f4"
        )

    def context(self, q):
        z = q[6]
        ctx = [*q[4], len(z)]
        if len(z) >= 10:
            ctx.extend(
                [
                    z.mean(),
                    z.std(),
                    z[0],
                    z[9],
                    z[-1],
                    (z[0] - z[9]) / (abs(z[0]) + 1e-7),
                    z.std() / (abs(z.mean()) + 1e-7),
                    self.itemx[q[5][:10], 0].mean(),
                ]
            )
        else:
            ctx.extend([0] * 8)
        return np.asarray(ctx, "f4")

    def local(self, q, num=0, mask=7):
        ids = q[5]
        # Unique native lookup, even when a reference movie is already a candidate.
        if num:
            m = self.refs[:1024]
            refs = m[~np.isin(m, q[1], kind="sort")][:num]
            allids, rev = np.unique(np.r_[ids, refs], return_inverse=True)
            raw = np.column_stack(self.aux(q, allids))[rev]
        else:
            raw = np.column_stack(self.aux(q, ids, mask))
        x = raw[: len(ids)]
        r = np.empty_like(x)
        for j in range(3):
            order = np.lexsort((ids, -x[:, j]))
            r[order, j] = np.arange(1, len(ids) + 1)
            if j != 1:
                r[x[:, j] <= 0, j] = 101
        if len(ids):
            z = (x - x.mean(0)) / (x.std(0) + 1e-8)
            # Disagreement: auxiliary support for the W head and local score contrasts.
            h = min(10, len(ids))
            ctx = np.r_[
                (r[:h] <= 10).mean(0),
                z[:h].mean(0),
                z[:h].std(1).mean(),
                (x[:h] > 0).mean(0),
            ]
        else:
            z = x
            ctx = np.zeros(10)
        common = self.common(q, ids, np.arange(1, len(ids) + 1))
        features = np.column_stack([common, x, r, z]).astype("f4")
        estimates = []
        if num:
            for count in [128, 1024]:
                if count > num:
                    break
                ref = raw[len(ids) : len(ids) + count]
                assert len(ref) > 0
                values = np.empty_like(x)
                for j in range(3):
                    above = len(ref) - np.searchsorted(
                        np.sort(ref[:, j]), x[:, j], side="right"
                    )
                    values[:, j] = 1 + above * (self.n - len(q[1])) / len(ref)
                    if j != 1:
                        values[x[:, j] <= 0, j] = self.n
                estimates.append(np.log1p(values))
        return (
            ids,
            np.column_stack([features, *estimates]).astype("f4"),
            ctx.astype("f4"),
        )
