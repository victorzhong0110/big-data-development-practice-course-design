"""Sensitivity only. Compare equal quotas without using the later outcomes for ordering."""

import sys
from pathlib import Path

import numpy as np
from allocation import Allocation, bucket, load, score_order


def main(root):
    p = Allocation(root)
    idx = p.ix
    tie = np.array([bucket(u, 42) for u in p.ids[idx]], dtype=np.uint64)
    orders = score_order(p.pred, tie, len(idx))
    orders["sticky"] = np.argsort(tie)
    d = load(80)
    j, o = p.part
    a = p.r[j]
    with np.load(root / "private-80.npz") as z:
        np.testing.assert_array_equal(idx, z["ix"])
        cpu = z["t"].mean(2)
    dn, dr = [d[k][idx, a] - d[k][idx, o] for k in ("n", "r")]
    neg = (d["n"][idx, a] == 0) & (d["n"][idx, o] > 0)
    pos = (d["n"][idx, a] > 0) & (d["n"][idx, o] == 0)
    z = np.column_stack([neg, pos, dn, dr, cpu[:, 0] - cpu[:, 1]]) / [
        1,
        1,
        len(p.ids),
        len(p.ids),
        len(p.ids),
    ]
    for n in [182, 364, 382, 545, 727]:
        print("POINT", n, "random", *np.round(z.sum(0) * n / len(idx), 8))
        for k, order in orders.items():
            if n == 382:
                assert set(p.ids[idx[order[:n]]]) == p.sets[k]
            print("POINT", n, k, *np.round(z[order[:n]].sum(0), 8))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
