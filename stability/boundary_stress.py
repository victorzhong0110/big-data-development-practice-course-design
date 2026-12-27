"""Counterexamples outside the discovered swap. Remove only a T-exclusive last candidate."""

from types import SimpleNamespace

import numpy as np
from engine import loc
from mechanism import ROOT, compare, display, fit, report
from rank_control import Window


def train():
    v = Window(loc(50), 42)
    # No label is used to choose a row. One eligible row per group at most.
    eligible = np.flatnonzero(
        (v.ranks[:, 3] == 100)
        & (v.ranks[:, :3] == 101).all(1)
        & (np.bincount(v.row)[v.row] > 1)
    )
    print("ELIGIBLE", len(eligible))
    models = {}
    models["base"], ref = fit(v, "base")
    models["full"], _ = fit(v, "full", bin_construct_sample_cnt=2000000)
    for pct in (10, 50, 90):
        i = eligible[(len(eligible) - 1) * pct // 100]
        keep = np.arange(len(v.row)) != i
        x = SimpleNamespace(row=v.row[keep], features=v.features[keep], y=v.y[keep])
        print(
            "DROP",
            pct,
            "rows",
            len(x.row),
            "y",
            v.y[i],
            "positives",
            v.y[v.row == v.row[i]].sum(),
            flush=True,
        )
        for key in ("base", "fixed", "full"):
            name = key + str(pct)
            kwargs = {"bin_construct_sample_cnt": 2000000} if key == "full" else {}
            models[name], _ = fit(x, name, ref if key == "fixed" else None, **kwargs)
            anchor = "full" if key == "full" else "base"
            print("SHAPE", name, *compare(models[anchor], models[name]))
    return models


def run():
    models = train()
    for w in (70, 80):
        v = Window(loc(w), 42)
        with np.load(ROOT / f"reference{w}.npz") as z:
            np.testing.assert_array_equal(v.d.uid, z["uid"])
            fixed = z["a"][:, :10]
            ref = z["c"]
        tops = {}
        for name, m in models.items():
            b = v.order(m.predict(v.features, num_threads=3), v.masks[0])
            c = display(v.d, b[:, :10], fixed)
            if name == "base":
                np.testing.assert_array_equal(c, ref)
            if name in ("base", "full"):
                tops[name] = c
                continue
            anchor = "full" if name.startswith("full") else "base"
            print("IMPACT", w, name, *report(v.d, tops[anchor], c), flush=True)
        del v


if __name__ == "__main__":
    run()
