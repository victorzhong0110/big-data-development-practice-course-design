"""Separate a single membership-changing tag row from five order-only rows."""

import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from engine import loc
from prefix_tradeoff import splice
from rank_control import Window


def run(root, path):
    src = loc(50)
    path.mkdir()
    for key in ("ids", "users", "u", "m", "r", "t", "Signed42", "Half365", "D90"):
        f = key + ".npy"
        (path / f).symlink_to((src / f).resolve())
    (path / "labels.npz").symlink_to((src / "labels.npz").resolve())
    a = np.load(src / "Tags.npy")[:, :100]
    b = np.load(root / "unsorted50.npy")
    changed = (a != b).any(1)
    swap = (np.sort(a) != np.sort(b)).any(1)
    if changed.sum() != 6 or swap.sum() != 1 or (a[swap] != b[swap]).sum() != 1:
        raise ValueError("unexpected training perturbation")
    models = {}
    for label, mask in [("one", swap), ("order", changed & ~swap), ("both", changed)]:
        z = a.copy()
        z[mask] = b[mask]
        np.save(path / "Tags.npy", z)
        tr = Window(path, 42)
        print(
            "EDIT", label, int(mask.sum()), int((z != a).sum()), len(tr.row), flush=True
        )
        models[label] = tr.fit("cross")
        del tr
    for w in (70, 80):
        v = Window(loc(w), 42)
        d = v.d
        with np.load(root / f"reference{w}.npz") as z:
            np.testing.assert_array_equal(d.uid, z["uid"])
            fixed = z["a"][:, :10]
            old = z["b"][:, :10]
            prev = z["c"]
        k = np.select([d.cnt <= 20, d.cnt <= 50], [10, 6], default=7)
        tops = {}
        for label, m in models.items():
            top = v.order(m.predict(v.features, num_threads=1), v.masks[0])[:, :10]
            c = np.empty_like(prev)
            for j in (6, 7, 10):
                ix = k == j
                c[ix] = splice(top[ix], fixed[ix], j)
            for key, x, y in [("B", top, old), ("C", c, prev)]:
                diff = (x != y).any(1)
                print(
                    "IMPACT",
                    w,
                    label,
                    key,
                    len(x),
                    int(diff.sum()),
                    int((np.sort(x) != np.sort(y)).any(1).sum()),
                    int((x[:, 0] != y[:, 0]).sum()),
                    round(d.metrics(x)[0].mean(), 8),
                    flush=True,
                )
                tops[label, key] = x
        for key in ("B", "C"):
            print(
                "RESIDUAL",
                w,
                key,
                int((tops["one", key] != tops["both", key]).any(1).sum()),
            )
        del v


if __name__ == "__main__":
    with TemporaryDirectory(dir=sys.argv[1]) as tmp:
        run(Path(sys.argv[1]), Path(tmp) / "50")
