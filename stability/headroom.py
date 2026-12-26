"""Conditional action-only envelope and held-out round selection, never used for serving."""

import sys
from itertools import combinations
from pathlib import Path

import numpy as np
from allocation import K, bucket
from common import Data
from engine import loc
from evaluate import paired
from work_rank import top


def run(root):
    users = Data(loc(80)).uid
    with np.load(root / "probe80.npz") as z:
        ix = z["ix"]
        t = z["t"]
    tie = np.array([bucket(u, 42) for u in users[ix]], dtype=np.uint64)
    assert len(np.unique(tie)) == len(ix)
    diff = t[:, 1] - t[:, 2]
    m = len(ix)
    sticky = (tie < int(490 / 895 * (1 << 64))).astype(int)
    assert sticky.sum() == K

    def mask(z):
        v = np.zeros(m, int)
        v[top(z, tie)] = 1
        return v

    avg = diff.mean(1)
    allfit = mask(avg)
    upper = (allfit - sticky) @ avg / len(users)
    print("COMPONENTS", round(allfit @ avg / len(users), 9), round(sticky @ avg / len(users), 9))
    print("EMPIRICAL", K, round(upper, 8), int(((allfit == 1) & (sticky == 1)).sum()))
    held = []
    sets = []
    for h in range(3):
        train = np.delete(diff, h, axis=1).mean(1)
        selected = mask(train)
        sets.append(selected)
        v = (selected - sticky) * diff[:, h]
        held.append(v)
        print(
            "HELD",
            h,
            round((selected - sticky) @ train / len(users), 8),
            round(v.sum() / len(users), 8),
            round((mask(diff[:, h]) - sticky) @ diff[:, h] / len(users), 8),
        )
    for i, j in combinations(range(3), 2):
        print("CHURN", i, j, int((sets[i] > sets[j]).sum()))
    print(
        "MEAN_HELD",
        *np.round(paired(np.mean(held, axis=0)[:, None] * m / len(users)).ravel(), 8),
    )
    assert upper >= -1e-10


if __name__ == "__main__":
    run(Path(sys.argv[1]))
