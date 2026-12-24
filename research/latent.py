import ctypes as ct
import sys
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq
from common import Data


def als(d, variant, seed):
    def read(key, ids):
        t = pq.read_table(d.d / f"{variant}{seed}-{key}")
        key = t["id"].to_numpy()
        out = np.zeros((len(ids), 16), np.float32)
        ix = np.searchsorted(ids, key)
        assert np.array_equal(ids[ix], key) and np.unique(ix).size == len(ix)
        out[ix] = t["features"].combine_chunks().values.to_numpy().reshape(-1, 16)
        return out

    a, b = read("users", d.users), read("items", d.ids)
    d.factors(variant + str(seed), a[d.eval], b, b.any(1))


def bpr(d, variant, seed):
    fit = ct.CDLL(str(Path("work/bpr.so").resolve())).fit
    fit.argtypes = [ct.c_int] * 6 + [ct.c_void_p] * 5
    fit.restype = ct.c_int
    a = np.empty((len(d.users), 16), np.float32)
    b = np.empty((len(d.ids), 16), np.float32)
    low = variant == "Low"
    ptr = d.seen.indptr.astype("i4")
    n = fit(
        seed,
        len(a),
        len(b),
        len(d.r),
        6,
        int(low),
        *[v.ctypes.data for v in (ptr, d.m, d.r, a, b)],
    )
    assert n > 0
    train = d.r >= 4
    counts = np.bincount(d.u[train], minlength=len(a))
    valid = counts > 0
    if low:
        valid &= np.bincount(d.u[d.r <= 2.5], minlength=len(a)) > 0
    assert counts[valid].sum() == n
    a[~valid] = 0
    print(variant, seed, "pairs/epoch", n, "users", valid.sum(), flush=True)
    # Exclude random untrained factors and unsupported candidates.
    support = np.bincount(d.m[train & valid[d.u]], minlength=len(b)) > 0
    d.factors(variant + str(seed), a[d.eval], b, support)


for path in sys.argv[3:]:
    d = Data(Path(path))
    for variant in sys.argv[1].split(","):
        (bpr if variant in ("BPR", "Low") else als)(d, variant, int(sys.argv[2]))
