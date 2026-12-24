"""Build the extra actions without refitting the models or changing older arms."""

import sys
from pathlib import Path

import numpy as np
from common import Data
from fusion import actions

for arg in sys.argv[1:]:
    d = Data(Path(arg))
    for seed in [42] if d.d.name in ("50", "60") else [42, 17, 73]:
        names, n, r, x, top = actions(d, seed, True, True)
        for j, key in enumerate(["Half365", "Uniform", "Half90"], 17):
            np.testing.assert_array_equal(top[j], np.load(d.d / (key + ".npy"))[:, :10])
        if d.d.name in ("70", "80"):
            with np.load(d.d / f"fusion-plus-{seed}.npz") as ref:
                np.testing.assert_array_equal(ref["uid"], d.uid)
                np.testing.assert_array_equal(ref["top"], np.stack(top[:17], 1))
                np.testing.assert_allclose(ref["n"], n[:, :17])
                np.testing.assert_allclose(ref["r"], r[:, :17])
        np.savez(
            d.d / f"arms{seed}.npz",
            names=names,
            x=x,
            n=n,
            r=r,
            top=np.stack(top, 1),
            uid=d.uid,
        )
        print("CACHE", d.d.name, seed, n.shape, flush=True)
