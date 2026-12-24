"""Build private indexes. Inputs are the P3 history snapshots, never next-window ratings."""

import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as pq
from common import Data
from scipy import sparse as sp
from scipy.linalg.lapack import spotrf, spotri
from sklearn.feature_extraction.text import TfidfTransformer
from sklearn.preprocessing import normalize

cut = {"50": 1272560297, "60": 1422823574, "70": 1476381981, "80": 1538547585}


def build(path, src):
    d = Data(path)
    dest = Path("work/ad") / path.name
    dest.mkdir(exist_ok=True)
    start = time.monotonic()

    def stage(key):
        print(path.name, key, round(time.monotonic() - start, 2), flush=True)

    def save(k, x):
        np.save(dest / k, x)

    x = d.seen.astype("f4")
    x.data[:] = d.r >= 4
    x.eliminate_zeros()
    pick = np.sort(np.argsort(-np.bincount(d.m), kind="stable")[:10000])
    y = x[:, pick]
    left = y.T.tocsr()
    g = np.empty((len(pick), len(pick)), dtype="f4", order="F")
    for i in range(0, len(g), 128):
        g[:, i : i + 128] = (left[i : i + 128] @ y).toarray().T
    g.flat[:: len(g) + 1] += 500
    g, info = spotrf(g, lower=True, overwrite_a=True, clean=False)
    assert info == 0
    g, info = spotri(g, lower=True, overwrite_c=True)
    assert info == 0
    for i in range(len(g)):
        g[i, i + 1 :] = g[i + 1 :, i]
    g /= -g.diagonal().copy()
    np.fill_diagonal(g, 0)
    save("ease", np.ascontiguousarray(g))
    save("pick", pick.astype("i4"))
    del g, y, left
    stage("EASE")
    freq = x.getnnz(0).astype("f8")
    left = x.T.tocsr()
    ids = np.full((len(freq), 100), -1, "i4")
    sim = np.zeros(ids.shape)
    for i in range(0, len(freq), 128):
        z = left[i : i + 128] @ x
        for j in range(z.shape[0]):
            s = slice(z.indptr[j], z.indptr[j + 1])
            col = z.indices[s]
            if not len(col):
                continue
            val = z.data[s] / np.sqrt(freq[i + j] * freq[col])
            val[col == i + j] = -1
            if len(val) > 101:
                keep = np.where(val >= np.partition(val, -100)[-100])[0]
                val, col = val[keep], col[keep]
            top = np.lexsort((col, -val))[:100]
            top = top[val[top] > 0]
            ids[i + j, : len(top)] = col[top]
            sim[i + j, : len(top)] = val[top]
    save("near", ids)
    save("sim", sim)
    del left
    stage("ItemCF")
    tags = pd.read_csv(src / "tags.csv", keep_default_na=False)
    tags = tags[(tags.timestamp < cut[path.name]) & tags.movieId.isin(d.ids)]
    cols, vocab = pd.factorize(
        tags.tag.str.normalize("NFKC").str.strip().str.casefold()
    )
    rows = np.searchsorted(d.ids, tags.movieId)
    z = sp.csr_matrix(
        (np.ones(len(rows), "f4"), (rows, cols)), shape=(len(d.ids), len(vocab))
    )
    z = TfidfTransformer(sublinear_tf=True).fit_transform(z)
    profile = normalize(x[d.eval] @ z)
    for key, mat in [("tag", z), ("profile", profile), ("post", z.T.tocsr())]:
        mat.sort_indices()
        sp.save_npz(dest / (key + ".npz"), mat, compressed=False)
    stage("Tags")
    for seed in [42, 17, 73] if path.name in ("70", "80") else [42]:
        for key, keys in [("users", d.users), ("items", d.ids)]:
            t = pq.read_table(path / f"Signed{seed}-{key}")
            ix = np.searchsorted(keys, t["id"].to_numpy())
            assert np.array_equal(keys[ix], t["id"].to_numpy())
            out = np.zeros((len(keys), 16), "f4")
            out[ix] = t["features"].combine_chunks().values.to_numpy().reshape(-1, 16)
            save(key + str(seed), out[d.eval] if key == "users" else out)
    stage("ALS")


if __name__ == "__main__":
    for p in sys.argv[2:]:
        build(Path(p), Path(sys.argv[1]))
