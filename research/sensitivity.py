"""Repeat temporal ItemCF on separately keyed ml-latest, never join identities."""

import hashlib
import sys
from pathlib import Path

import numpy as np
import pyarrow as pa
from pyarrow import csv

src = Path(sys.argv[1]) / "ratings.csv"
with src.open("rb") as f:
    assert (
        hashlib.file_digest(f, "sha256").hexdigest()
        == "ae77c01e7c895e7d61ba3594a1c5ff191b5f7f3a9d788000315a463322fa44f6"
    )
types = dict(
    userId=pa.int32(), movieId=pa.int32(), rating=pa.float32(), timestamp=pa.int32()
)
table = csv.read_csv(src, convert_options=csv.ConvertOptions(column_types=types))
u, m, r, t = (table[c].to_numpy() for c in types)
assert len(u) == 33832162 and (u[1:] >= u[:-1]).all()
assert np.all((u[1:] != u[:-1]) | (m[1:] > m[:-1]))
del table
for k, cut, end in [(70, 1476381981, 1538547585), (80, 1538547585, 1604590052)]:
    dest = Path(sys.argv[2]) / ("latest" + str(k))
    dest.mkdir(exist_ok=True)
    past = t < cut
    users = np.unique(u[past])
    ids = np.unique(m[past])
    ui = np.searchsorted(users, u[past]).astype("i4")
    for key, v in [
        ("users", users),
        ("ids", ids),
        ("u", ui),
        ("m", np.searchsorted(ids, m[past]).astype("i4")),
        ("t", t[past]),
        ("r", r[past]),
    ]:
        np.save(dest / (key + ".npy"), v)
    future = (t >= cut) & (t < end) & np.isin(u, users)
    pos = future & (r >= 4)
    np.savez(dest / "labels.npz", uid=u[pos], mid=m[pos], active=np.unique(u[future]))
    n = np.bincount(ui)
    print(k, past.sum(), len(users), len(ids), len(np.unique(u[pos])), pos.sum())
    for lo, hi in [(1, 5), (6, 19), (20, 20), (21, 50), (51, 10**7)]:
        use = users[(n >= lo) & (n <= hi)]
        print(
            lo,
            hi,
            len(use),
            np.isin(use, np.unique(u[future])).sum(),
            np.isin(use, np.unique(u[pos])).sum(),
        )
