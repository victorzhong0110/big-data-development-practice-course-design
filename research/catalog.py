"""Compare refitted EASE models on the original user cohort and denominator."""

import sys
from pathlib import Path

import numpy as np
from common import Data
from compare import delta

for path in sys.argv[1:]:
    d = Data(Path(path))
    small, full = [np.load(d.d / (k + ".npy")) for k in ("EASE10k", "EASE")]
    ns, rs, _ = d.metrics(small)
    nf, rf, _ = d.metrics(full)
    print("CATALOG", path, "full-small", delta(nf - ns), delta(rf - rs))
    for k in [10, 100]:
        a, b = small[:, :k], full[:, :k]
        overlap = ((a[:, :, None] == b[:, None, :]) & (a[:, :, None] > 0)).any(2)
        outside = (b > 0) & ~np.isin(b, np.load(d.d / "limited.npy"))
        print(
            "DEPTH",
            k,
            "distinctSmallFull",
            len(np.unique(a[a > 0])),
            len(np.unique(b[b > 0])),
            "common",
            round(overlap.sum(1).mean(), 4),
            "outside",
            outside.sum(),
            "outsideHits",
            (d.hits(b) * outside).sum(),
        )
    for lo, hi in [(1, 20), (21, 50), (51, 10**7)]:
        ok = (d.cnt >= lo) & (d.cnt <= hi)
        print("HISTORY", lo, ok.sum(), delta((nf - ns)[ok]))
