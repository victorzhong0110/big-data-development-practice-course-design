"""Full-catalog binary EASE. Zero columns have exactly zero affinity.
Keep a single Fortran matrix, reuse its transpose for sparse-dense scoring.
"""

import sys
import tempfile
import time
from pathlib import Path

import numpy as np
from common import Data
from scipy.linalg.lapack import spotrf, spotri


def run(d):
    start = time.monotonic()
    x = d.seen.astype(np.float32)
    x.data[:] = d.r >= 4
    x.eliminate_zeros()
    pick = np.flatnonzero(x.getnnz(0))
    x = x[:, pick]
    left = x.T.tocsr()
    n = len(pick)
    print("FULL", d.d, n, round(n * n * 4 / 2**30, 2), flush=True)
    # File backing lets a small host reclaim pages during concurrent jobs.
    backing = tempfile.TemporaryFile(dir=d.d)
    g = np.asarray(np.memmap(backing, mode="w+", shape=(n, n), dtype="f4", order="F"))
    for i in range(0, n, 128):
        g[:, i : i + 128] = (left[i : i + 128] @ x).toarray().T
    del left
    g.flat[:: n + 1] += 500.0
    test = np.arange(0, n, 500)
    sample = g[test].copy()
    print("GRAM", time.monotonic() - start, flush=True)
    loc = g.ctypes.data
    g, info = spotrf(g, lower=True, overwrite_a=True, clean=False)
    assert info == 0 and loc == g.ctypes.data
    print("CHOLESKY", time.monotonic() - start, flush=True)
    g, info = spotri(g, lower=True, overwrite_c=True)
    assert info == 0 and loc == g.ctypes.data
    for i in range(0, n, 256):
        j = min(n, i + 256)
        g[i:j, j:] = g[j:, i:j].T
        a, b = np.triu_indices(j - i, k=1)
        g[i + a, i + b] = g[i + b, i + a]
    check = sample @ g.T
    check[np.arange(len(test)), test] -= 1
    print(
        "INVERSE", time.monotonic() - start, "residual", np.abs(check).max(), flush=True
    )
    assert np.abs(check).max() < 0.005
    # Scores for already-rated films excluded, so the diagonal never contributes.
    scale = -1 / g.diagonal().copy()
    result = np.full((d.n, 200), -1, np.int32)
    query = x[d.eval]
    seen = d.q[:, pick]
    for i in range(0, d.n, 64):
        z = query[i : i + 64] @ g.T
        z *= scale
        z[seen[i : i + 64].nonzero()] = -np.inf
        for j, row in enumerate(z, i):
            p = np.flatnonzero(row > 0)
            best = p[np.argsort(-row[p], kind="stable")[:200]]
            result[j, : len(best)] = pick[best]
    del g
    backing.close()
    d.save("EASE", result)
    print("DONE", time.monotonic() - start, flush=True)


for path in sys.argv[1:]:
    run(Data(Path(path)))
