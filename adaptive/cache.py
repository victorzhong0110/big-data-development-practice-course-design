"""Generate restricted features and non-label gate context on the full time cohorts."""

import sys

import numpy as np
from engine import ROOT, Engine


def run(win, seed):
    e = Engine(win, seed)
    d = e.d
    w = np.load(d.d / "Half365.npy")[:, :100]
    ctx = []
    rows = []
    ids = []
    features = []
    wrong = 0
    for i in range(d.n):
        q = e.request(i)
        mid, x, probe = e.local(q, 1024)
        if len(mid):
            wrong += (d.ids[mid] != w[i, : len(mid)]).sum()
            assert len(mid) == (w[i] > 0).sum()
        ctx.append(np.r_[e.context(q), probe])
        rows.append(np.full(len(mid), i, "i4"))
        ids.append(d.ids[mid])
        features.append(x)
        if i < 50:
            full = e.aux(q)
            local = e.aux(q, mid)
            for j in range(3):
                v = full[j][mid].copy()
                v[~np.isfinite(v)] = 0
                np.testing.assert_allclose(local[j], v, atol=1e-6)
    print("CACHE", win, seed, d.n, "W positions changed", wrong, flush=True)
    assert wrong < d.n * 0.1
    np.savez(
        ROOT / str(win) / f"local{seed}.npz",
        row=np.concatenate(rows),
        mid=np.concatenate(ids),
        x=np.vstack(features),
        ctx=np.vstack(ctx),
    )


if __name__ == "__main__":
    for arg in sys.argv[1:]:
        win, seed = map(int, arg.split(":"))
        run(win, seed)
