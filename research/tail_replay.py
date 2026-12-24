"""Post-hoc coverage study. Protect three positions; choose penalty only on t60."""

import sys
from pathlib import Path

import numpy as np
from common import Data
from compare import delta


def run(path, seed, choice=None):
    d = Data(path)
    src = [
        np.load(path / (k + ".npy"))[:, :100]
        for k in ("D90", f"Signed{seed}", "Tags", "Half365")
    ]
    ids = np.hstack(src)
    row, col = np.where(ids > 0)
    radix = int(d.ids.max()) + 1
    key, where = np.unique(row * radix + ids[row, col], return_inverse=True)
    score = np.bincount(
        where, weights=np.where(col >= 300, 4.0, 1.0) / (11 + col % 100)
    )
    user = key // radix
    order = np.lexsort((key, -score, user))
    u = user[order]
    sizes = np.bincount(u, minlength=d.n)
    pos = np.arange(len(order)) - np.r_[0, sizes.cumsum()[:-1]][u]
    ok = pos < 100
    base = np.full_like(src[0], -1)
    base[u[ok], pos[ok]] = key[order[ok]] % radix
    with np.load(path / f"arms{seed}.npz") as f:
        np.testing.assert_array_equal(base[:, :10], f["top"][:, 21])
        np.testing.assert_allclose(d.metrics(base)[1], f["r"][:, 21])
    count = np.bincount(d.m)
    freq = count[np.searchsorted(d.ids, base)]
    by_pop = np.argsort(-count, kind="stable")
    head = by_pop[: np.searchsorted(count[by_pop].cumsum(), len(d.m) * 0.8) + 1]
    tail = (base > 0) & ~np.isin(base, d.ids[head])
    old = d.metrics(base)[0]
    print("WINDOW", path.name, seed, "head", len(head))
    eligible = []
    guarded = []
    groups = [d.cnt <= 20, (d.cnt > 20) & (d.cnt <= 50), d.cnt > 50]
    for alpha in (
        [0, 0.025, 0.05, 0.1, 0.15, 0.2, 0.3]
        if choice is None
        else sorted({0, *choice})
    ):
        value = -np.log(11 + np.arange(100)) - alpha * np.log(freq)
        value[base < 0] = -np.inf
        idx = np.argsort(-value[:, 3:], kind="stable")[:, :7] + 3
        top = np.hstack([base[:, :3], np.take_along_axis(base, idx, 1)])
        is_tail = np.hstack([tail[:, :3], np.take_along_axis(tail, idx, 1)])
        n = d.metrics(top)[0]
        h = d.hits(top)
        cov = len(np.unique(top[top > 0]))
        print(
            "TILT",
            alpha,
            round(n.mean(), 7),
            cov,
            int(is_tail.sum()),
            int((is_tail * h).sum()),
            delta(n - old),
        )
        if n.mean() >= old.mean() - 0.005:
            eligible.append((cov, -alpha))
        if choice is None:
            lows = [float(delta((n - old)[m]).split()[1]) for m in groups]
            print("GROUP_LOW", alpha, lows)
            if min(lows) >= -0.005:
                guarded.append((cov, -alpha))
        if choice is not None and alpha in choice:
            for mask in [d.cnt <= 20, (d.cnt > 20) & (d.cnt <= 50), d.cnt > 50]:
                print("SEGMENT", mask.sum(), delta((n - old)[mask]))
    if choice is None:
        return -max(eligible)[1], -max(guarded)[1]


root = Path(sys.argv[1])
chosen = run(root / "60", 42)
print("CHOSEN", chosen)
for seed in (42, 17, 73):
    for win in ["70", "80"]:
        run(root / win, seed, chosen)
