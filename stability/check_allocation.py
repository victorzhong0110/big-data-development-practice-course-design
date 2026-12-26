"""After selection, compare against exact random expectation and paired Sticky outcomes."""

import json
import sys
from pathlib import Path

import numpy as np
from allocation import Allocation, K, load
from decision import screen
from evaluate import evaluate, paired
from scipy.stats import hypergeom, spearmanr
from sklearn.metrics import roc_auc_score


def diagnostic(p, root):
    with np.load(root / "private-80.npz") as z:
        np.testing.assert_array_equal(z["ix"], p.ix)
        times = z["t"]
    d = load(80)
    m = len(p.ix)
    total = len(p.ids)
    j, o = p.part
    a = p.r[j]
    n, r = [d[k][p.ix, a] - d[k][p.ix, o] for k in ("n", "r")]
    neg = (d["n"][p.ix, o] > 0) & (d["n"][p.ix, a] == 0)
    pos = (d["n"][p.ix, o] == 0) & (d["n"][p.ix, a] > 0)
    saving = times[:, 0] - times[:, 1]
    print(
        "MODEL",
        int(neg.sum()),
        int(pos.sum()),
        round(roc_auc_score(neg, p.pred[:, 0]), 6),
        round(spearmanr(p.pred[:, 1], np.median(saving, axis=1)).statistic, 6),
        round(spearmanr(saving[:, 0], saving[:, 1]).statistic, 6),
    )
    x = np.column_stack([n / total, r / total, neg, pos, saving.mean(1) / total])
    print(
        "EXPECTED",
        K,
        *np.round(x.sum(0) * K / m, 8),
        *hypergeom.interval(0.95, m, int(neg.sum()), K),
    )
    masks = {k: np.array([int(u) in s for u in p.ids[p.ix]]) for k, s in p.sets.items()}
    base = masks["sticky"]
    for k, mask in masks.items():
        assert mask.sum() == K
        print(
            "SELECT",
            k,
            int(mask.sum()),
            int((mask & base).sum()),
            *np.round(x[mask].sum(0), 8),
        )
        print("REPS", k, *np.round(saving[mask].sum(0) / total, 8))
        # Fixed selections, resampling only the partial group. Report full-window contribution.
        contrast = paired((mask.astype(int) - base.astype(int))[:, None] * x * m)
        print("VERSUS_STICKY", k, *np.round(contrast.ravel(), 8))
    with np.load(root / "private-70.npz") as z:
        print("LABEL_CPU_MS", round(z["t"].sum(), 4))


def main(root):
    p = Allocation(root)
    diagnostic(p, root)
    tables = {}
    for line in (root / "allocation-time.log").read_text().splitlines():
        s = line.split()
        if s and s[0] == "TIME":
            assert s[3:5] == ["6542", "1"]
            tables[s[2]] = list(map(float, s[5:]))
    assert set(tables) == set(p.keys)
    rows = evaluate(80, p)
    for k, r in rows.items():
        t = tables[k]
        r.update(cpu=t[5:], p95_ratio=t[4] / tables["locked"][4])
        if k != "locked":
            assert r["switch"] == 524 and r["changed10"] == 523
        print("SCREEN", k, screen(r), screen(r, True))
    (root / "allocation.json").write_text(
        json.dumps(list(rows.values()), indent=2, allow_nan=False) + "\n"
    )


if __name__ == "__main__":
    main(Path(sys.argv[1]))
