"""Paired validation of the extended router against strong, simpler policies."""

import sys
from pathlib import Path

import numpy as np
from common import Data
from compare import delta

for path in sys.argv[1:]:
    d = Data(Path(path))
    idx = np.arange(d.n)
    x = np.load(d.d / "fusion-plus-42.npz")
    assert np.array_equal(d.uid, x["uid"])
    a = x["actions"]
    n = x["n"][idx, a]
    r = x["r"][idx, a]
    w, rw, _ = d.metrics(np.load(d.d / "Half365.npy"))
    print("ROUTER", path)
    for name, v, rv in [
        ("ED", x["n"][:, 12], x["r"][:, 12]),
        ("EASE", x["n"][:, 11], x["r"][:, 11]),
        ("E4DST", x["n"][:, 16], x["r"][:, 16]),
        ("Half365", w, rw),
    ]:
        print("VERSUS", name, delta(n - v), delta(r - rv))
    for ok in [d.cnt <= 20, (d.cnt > 20) & (d.cnt <= 50), d.cnt > 50]:
        print("ACTIONS", ok.sum(), np.bincount(a[ok], minlength=17).tolist())
        print(
            "SUBGROUP",
            ok.sum(),
            "vsED",
            delta((n - x["n"][:, 12])[ok]),
            "vsHalf365",
            delta((n - w)[ok]),
        )
