"""Exact EASE and refit ItemCF on the same restricted movie universe."""

import sys
from pathlib import Path

import numpy as np
from common import Data
from scipy.linalg.lapack import spotrf, spotri


def run(d):
    freq = np.bincount(d.m, minlength=len(d.ids))
    pick = np.sort(np.argsort(-freq, kind="stable")[:10000])
    np.save(d.d / "limited.npy", d.ids[pick])
    x = d.seen.astype(np.float32)
    x.data[:] = d.r >= 4
    x.eliminate_zeros()
    x = x[:, pick]
    g = np.empty((len(pick), len(pick)), dtype=np.float32, order="F")
    for i in range(0, len(pick), 128):
        g[i : i + 128] = (x[:, i : i + 128].T @ x).toarray()
    print("Gram", d.d, flush=True)
    diag = g.diagonal().astype("f8")
    nbr = np.zeros_like(g, dtype="f8", order="C")
    for i in range(len(g)):
        if diag[i] == 0:
            continue
        z = g[i] / np.sqrt(diag[i] * diag.clip(1))
        z[i] = 0
        sel = np.argsort(-z, kind="stable")[:100]
        nbr[i, sel] = z[sel]
    from scipy.sparse import csr_matrix

    near = csr_matrix(nbr)
    del nbr
    query = x[d.eval]
    seen = d.q[:, pick]

    def rank(key, matrix):
        result = np.full((d.n, 200), -1, np.int32)
        for start in range(0, d.n, 128):
            z = query[start : start + 128] @ matrix
            if hasattr(z, "toarray"):
                z = z.toarray()
            z[seen[start : start + 128].nonzero()] = -np.inf
            for i, row in enumerate(z, start):
                p = np.flatnonzero(row > 0)
                p = p[np.argsort(-row[p], kind="stable")[:200]]
                result[i, : len(p)] = pick[p]
        d.save(key, result)

    rank("I10k", near)
    # Regularization chosen before fitting. Check sampled columns of the inverse.
    g.flat[:: len(g) + 1] += 500.0
    test = np.arange(0, len(g), 500)
    sample = g[test].copy()
    g, info = spotrf(g, lower=True, overwrite_a=True, clean=False)
    assert info == 0
    g, info = spotri(g, lower=True, overwrite_c=True)
    assert info == 0
    for i in range(len(g)):
        g[i, i + 1 :] = g[i + 1 :, i]
    check = sample @ g
    check[np.arange(len(test)), test] -= 1
    print("residual", np.abs(check).max(), flush=True)
    assert np.abs(check).max() < 0.005
    g /= -g.diagonal().copy()
    np.fill_diagonal(g, 0)
    rank("EASE10k", g)


for path in sys.argv[1:]:
    run(Data(Path(path)))
