import sys
from pathlib import Path

import numpy as np
import pandas as pd
from common import Data
from scipy.sparse import csr_matrix
from sklearn.feature_extraction.text import TfidfTransformer
from sklearn.preprocessing import normalize


def audit(d):
    active = np.load(d.d / "labels.npz")["active"]
    n = np.diff(d.seen.indptr)
    pos = np.bincount(d.u[d.r >= 4], minlength=len(n))
    days = np.unique(d.u.astype("i8") * 100000 + d.t // 86400) // 100000
    days = np.bincount(days, minlength=len(n))
    print("AUDIT", d.d.name, "lo hi history active eval zeroLike oneDay full10")
    for lo, hi in [(1, 5), (6, 19), (20, 20), (21, 50), (51, 10**7)]:
        mask = (n >= lo) & (n <= hi)
        ev = mask[d.eval]
        ten = np.load(d.d / "I.npy")[:, 9] >= 0
        print(
            lo,
            hi,
            mask.sum(),
            np.isin(d.users[mask], active).sum(),
            ev.sum(),
            (pos[d.eval][ev] == 0).sum(),
            (days[d.eval][ev] == 1).sum(),
            ten[ev].sum(),
        )
    # Text profiles are derived only from tags visible before the cutoff.
    tags = pd.read_csv(source / "tags.csv", keep_default_na=False)
    cut = {50: 1272560297, 60: 1422823574, 70: 1476381981, 80: 1538547585}[
        int(d.d.name)
    ]
    tags = tags[(tags.timestamp < cut) & tags.movieId.isin(d.ids)].copy()
    clean = tags.tag.str.normalize("NFKC").str.strip().str.casefold()
    cols, vocab = pd.factorize(clean)
    rows = np.searchsorted(d.ids, tags.movieId)
    x = csr_matrix(
        (np.ones(len(rows), np.float32), (rows, cols)), shape=(len(d.ids), len(vocab))
    )
    has = x.getnnz(1) > 0
    print("TAGS", len(tags), len(vocab), has.sum(), len(d.ids), float(has[d.m].mean()))
    x = TfidfTransformer(sublinear_tf=True).fit_transform(x)
    liked = d.seen.astype(np.float32)
    liked.data[:] = d.r >= 4
    liked.eliminate_zeros()
    prof = normalize(liked[d.eval] @ x)
    result = np.full((d.n, 200), -1, np.int32)
    rev = x.T.tocsr()
    for start in range(0, d.n, 64):
        z = (prof[start : start + 64] @ rev).toarray()
        z[d.q[start : start + 64].nonzero()] = 0
        for i, line in enumerate(z, start):
            p = np.flatnonzero(line > 0)
            best = p[np.argsort(-line[p], kind="stable")[:200]]
            result[i, : len(best)] = best
    d.save("Tags", result)


source = Path(sys.argv[1])
links = pd.read_csv(source / "links.csv", dtype=str, keep_default_na=False)
for col in ["imdbId", "tmdbId"]:
    v = links.loc[links[col] != "", col]
    print(
        "LINK",
        col,
        "present",
        len(v),
        "distinct",
        v.nunique(),
        "collisionRows",
        v.duplicated(False).sum(),
        "leadingZero",
        v.str.startswith("0").sum(),
    )
for path in sys.argv[2:]:
    audit(Data(Path(path)))
