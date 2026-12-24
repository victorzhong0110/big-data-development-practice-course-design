import sys
from pathlib import Path

import numpy as np
from common import Data


def run(d):
    x = d.seen.astype(np.float64)
    x.data[:] = d.r >= 4
    x.eliminate_zeros()
    freq = np.asarray(x.sum(0)).ravel()
    left = x.T.tocsr()
    targets = np.unique(x[d.eval].indices)
    ids = np.full((len(d.ids), 100), -1, np.int32)
    sim = np.zeros(ids.shape)
    for start in range(0, len(targets), 128):
        part = targets[start : start + 128]
        c = left[part] @ x
        for j, m in enumerate(part):
            sl = slice(c.indptr[j], c.indptr[j + 1])
            col = c.indices[sl]
            z = c.data[sl] / np.sqrt(freq[m] * freq[col])
            z[col == m] = -1
            top = np.lexsort((col, -z))[: min(100, len(col) - 1)]
            ids[m, : len(top)] = col[top]
            sim[m, : len(top)] = z[top]
    scores = np.full((3, d.n, 200), -1, np.int32)
    for row, u in enumerate(d.eval):
        sl = slice(d.seen.indptr[u], d.seen.indptr[u + 1])
        mask = d.r[sl] >= 4
        a = d.m[sl][mask]
        if not len(a):
            continue
        times = d.t[sl][mask]
        age = (times.max() - times) / 86400.0
        ix = ids[a].ravel()
        ok = ix >= 0
        for k, h in enumerate([np.inf, 90, 365]):
            wt = (sim[a] * np.exp2(-age[:, None] / h)).ravel()
            z = np.bincount(ix[ok], weights=wt[ok], minlength=len(d.ids))
            z[d.m[sl]] = 0
            p = np.flatnonzero(z)
            p = p[np.argsort(-z[p], kind="stable")[:200]]
            scores[k, row, : len(p)] = p
        if not age.any():
            assert (scores[:, row] == scores[0, row]).all()
    for key, top in zip(["I", "D90", "D365"], scores):
        d.save(key, top)


for path in sys.argv[1:]:
    run(Data(Path(path)))
