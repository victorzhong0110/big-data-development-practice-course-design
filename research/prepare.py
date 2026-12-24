"""Build local snapshots from the checksum-locked 32M, never use t90+ labels."""

import hashlib
import sys
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
from pyarrow import csv

source = Path(sys.argv[1])
out = Path(sys.argv[2])
out.mkdir(exist_ok=True)
for name, digest in {
    "ratings": "91159850e41ee59c86231165a688709647e2726cab2e7ba9faf04001bd5261ee",
    "tags": "c52e458a89b9deee410f50813e7a64491fbe92a6f07b5c4b58e64c0b3cc95b89",
    "movies": "b37ca1abc7798de741138ed252b62f69f7e37c84b8a8fab1b82d409b4c6c5cc2",
    "links": "ef17da7710be76f7d510d5768d1b61826e3af4bf57812b9ca377e4c912123b22",
}.items():
    with (source / (name + ".csv")).open("rb") as f:
        assert hashlib.file_digest(f, "sha256").hexdigest() == digest
types = dict(
    userId=pa.int32(), movieId=pa.int32(), rating=pa.float32(), timestamp=pa.int32()
)
table = csv.read_csv(
    source / "ratings.csv", convert_options=csv.ConvertOptions(column_types=types)
)
u, m, r, t = (table[c].to_numpy() for c in types)
assert len(u) == 32000204 and (u[1:] >= u[:-1]).all()
assert np.all((u[1:] != u[:-1]) | (m[1:] > m[:-1]))
del table
for k, cut, end in [
    (50, 1272560297, 1422823574),
    (60, 1422823574, 1476381981),
    (70, 1476381981, 1538547585),
    (80, 1538547585, 1604590052),
]:
    if k == 50 and not sys.argv[3:]:
        continue
    if sys.argv[3:] and str(k) not in sys.argv[3:]:
        continue
    dest = out / str(k)
    dest.mkdir(exist_ok=True)
    past = t < cut
    users = np.unique(u[past])
    ids = np.unique(m[past])
    assert (past.sum(), len(users), len(ids)) == {
        50: (15998843, 112387, 13229),
        60: (19199817, 134387, 23350),
        70: (22400672, 154617, 36529),
        80: (25599988, 170489, 50977),
    }[k]
    np.save(dest / "ids.npy", ids)
    np.save(dest / "users.npy", users)
    for key, v in [
        ("u", np.searchsorted(users, u[past]).astype("i4")),
        ("m", np.searchsorted(ids, m[past]).astype("i4")),
        ("r", r[past]),
        ("t", t[past]),
    ]:
        np.save(dest / (key + ".npy"), v)
    pq.write_table(
        pa.table({"userId": u[past], "movieId": m[past], "rating": r[past]}),
        dest / "train.parquet",
        row_group_size=1000000,
    )
    future = (t >= cut) & (t < end) & np.isin(u, users)
    pos = future & (r >= 4)
    np.savez(dest / "labels.npz", uid=u[pos], mid=m[pos], active=np.unique(u[future]))
    assert (len(np.unique(u[pos])), pos.sum()) == {
        50: (5151, 247810),
        60: (4061, 148669),
        70: (6299, 222908),
        80: (6542, 226357),
    }[k]
    print(k, past.sum(), len(users), len(ids), len(np.unique(u[pos])), pos.sum())
