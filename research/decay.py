"""Only change query weights on the same 10k EASE solution."""

import sys
from pathlib import Path

import numpy as np
from common import Data
from compare import delta
from scipy.linalg.lapack import spotrf, spotri


def run(d):
    pick = np.sort(np.argsort(-np.bincount(d.m), kind="stable")[:10000])
    x = d.seen.astype("f4")
    x.data[:] = d.r >= 4
    x.eliminate_zeros()
    x = x[:, pick]
    left = x.T.tocsr()
    g = np.empty((len(pick), len(pick)), dtype="f4", order="F")
    for i in range(0, len(g), 128):
        g[:, i : i + 128] = (left[i : i + 128] @ x).toarray().T
    g.flat[:: len(g) + 1] += 500
    g, info = spotrf(g, lower=True, overwrite_a=True, clean=False)
    assert info == 0
    g, info = spotri(g, lower=True, overwrite_c=True)
    assert info == 0
    for i in range(len(g)):
        g[i, i + 1 :] = g[i + 1 :, i]
    g /= -g.diagonal().copy()
    np.fill_diagonal(g, 0)
    seen = d.q[:, pick]
    past = d.seen.astype("i4")
    past.data[:] = np.where(d.r >= 4, d.t, 0)
    past = past[d.eval][:, pick]
    past.eliminate_zeros()
    age = (
        np.repeat(past.max(1).toarray().ravel(), np.diff(past.indptr)) - past.data
    ) / 86400.0
    assert (age >= 0).all()
    metrics = []
    for name, h in [("Uniform", np.inf), ("Half90", 90), ("Half365", 365)]:
        q = past.astype("f4")
        q.data[:] = np.exp2(-age / h)
        top = np.full((d.n, 200), -1, "i4")
        for i in range(0, d.n, 96):
            z = q[i : i + 96] @ g
            z[seen[i : i + 96].nonzero()] = -np.inf
            for j, row in enumerate(z, i):
                p = np.flatnonzero(row > 0)
                best = p[np.argsort(-row[p], kind="stable")[:200]]
                top[j, : len(best)] = pick[best]
        d.save(name, top)
        ids = np.load(d.d / (name + ".npy"))
        if name == "Uniform" and (d.d / "EASE10k.npy").exists():
            ref = np.load(d.d / "EASE10k.npy")
            print(
                "RECHECK",
                d.d.name,
                *[int((ids[:, :k] != ref[:, :k]).sum()) for k in (10, 100, 200)],
            )
            # BLAS reduction order can switch near ties. Bound rank drift and metric drift.
            assert (ids != ref).mean() < 0.001
            for a, b in zip(d.metrics(ids)[:2], d.metrics(ref)[:2]):
                assert abs(a.mean() - b.mean()) < 0.0001
        metrics.append(d.metrics(ids)[:2])
    return np.stack([v[0] for v in metrics], 1), np.stack([v[1] for v in metrics], 1)


root = Path(sys.argv[1])
if sys.argv[2:]:
    for win in sys.argv[2:]:
        run(Data(root / win))
    sys.exit()
choice = run(Data(root / "60"))[0].mean(0).argmax()
print("CHOSEN", choice)
for win in ["70", "80"]:
    d = Data(root / win)
    n, r = run(d)
    print("WEIGHT", win, delta(n[:, choice] - n[:, 0]), delta(r[:, choice] - r[:, 0]))
    for mask in [d.cnt <= 20, (d.cnt > 20) & (d.cnt <= 50), d.cnt > 50]:
        print("SUBSET", mask.sum(), delta((n[:, choice] - n[:, 0])[mask]))
