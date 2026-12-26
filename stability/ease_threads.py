"""Diagnose EASE rank drift across BLAS thread counts. No model tuning."""

import base64
import gzip
import json
import sys
import tempfile
from pathlib import Path

import lightgbm as lgb
import numpy as np
from archive_check import predict
from archive_guard import signature
from common import Data
from rank_control import Window
from scipy.linalg.lapack import spotrf, spotri
from threadpoolctl import threadpool_limits


def run(d):
    pick = np.sort(np.argsort(-np.bincount(d.m), kind="stable")[:10000])
    x = d.seen.astype("f4")
    x.data[:] = d.r >= 4
    x.eliminate_zeros()
    x = x[:, pick]
    left = x.T.tocsr()
    g = np.empty((len(pick), len(pick)), dtype="f4", order="F")
    for i in range(0, len(g), 128):
        g[:, i : i + 128] = (left[i : i + 128] @ x).toarray().T
    from hashlib import sha256

    text = Path(sys.argv[1]).read_text()
    obj = text.split('<script id="data" type="application/octet-stream">', 1)[1].split(
        "</script>", 1
    )[0]
    profiles = json.loads(gzip.decompress(base64.b64decode(obj)))["profiles"]
    np.testing.assert_array_equal(d.uid, [p[0] for p in profiles])
    base = np.load(d.d / "Half365.npy")[:, :100]
    sample = []
    for i, p in enumerate(profiles):
        rank = {int(m): j + 1 for j, m in enumerate(base[i]) if m > 0}
        if any(rank.get(r[0], 101) != r[3] for r in p[-2]):
            sample.append(i)
    print("TARGET", len(sample), flush=True)
    with tempfile.TemporaryDirectory(dir="work/dispatch") as tmp:
        path = Path(tmp) / "80"
        path.mkdir()
        for key in (
            "ids.npy",
            "users.npy",
            "u.npy",
            "m.npy",
            "r.npy",
            "t.npy",
            "labels.npz",
            "Signed42.npy",
            "D90.npy",
            "Tags.npy",
        ):
            (path / key).symlink_to((d.d / key).resolve())
        model = lgb.Booster(model_file="work/dispatch/archive-cross.txt")
        expected = json.loads(
            Path("stability/evidence/dispatch/archive.json").read_text()
        )
        emitted = set()
        for n in (1, 2, 3, 4, 8):
            with threadpool_limits(limits=n, user_api="blas"):
                table = g.copy(order="F")
                table.flat[:: len(table) + 1] += 500
                table, info = spotrf(table, lower=True, overwrite_a=True, clean=False)
                assert info == 0
                table, info = spotri(table, lower=True, overwrite_c=True)
                assert info == 0
                for i in range(len(table)):
                    table[i, i + 1 :] = table[i + 1 :, i]
                table /= -table.diagonal().copy()
                np.fill_diagonal(table, 0)
                a = np.ascontiguousarray(table)
            digest = sha256(a).hexdigest()
            del table

            def top(i, a):
                sl = slice(*d.seen.indptr[d.eval[i] : d.eval[i] + 2])
                seen = d.m[sl]
                inv = np.full(len(d.ids), -1)
                inv[pick] = np.arange(len(pick))
                ok = (d.r[sl] >= 4) & (inv[seen] >= 0)
                tt = d.t[sl][ok].astype(float)
                if not len(tt):
                    return np.array([], dtype="i4")
                wt = np.exp2(-(tt.max() - tt) / 86400 / 365).astype("f4")
                row = np.einsum("i,ij->j", wt, a[inv[seen[ok]]])
                row[inv[seen][inv[seen] >= 0]] = 0
                idx = np.flatnonzero(row > 0)
                return d.ids[pick[idx[np.argsort(-row[idx], kind="stable")[:100]]]]

            misses = 0
            for i in sample:
                ranks = {int(m): j + 1 for j, m in enumerate(top(i, a))}
                misses += sum(ranks.get(r[0], 101) != r[3] for r in profiles[i][-2])
            print("THREADS", n, digest, misses, flush=True)
            if misses == 0 and digest not in emitted:
                emitted.add(digest)
                out = np.full_like(base, -1)
                for i in range(d.n):
                    ids = top(i, a)
                    out[i, : len(ids)] = ids
                np.save(path / "Half365.npy", out)
                v = Window(path, 42)
                sig = signature(d.uid, predict(v, model))
                print(
                    "CONFIRM",
                    n,
                    *[k for k in "ABC" if sig[k] == expected[k]],
                    flush=True,
                )
                del v
            del a


if __name__ == "__main__":
    run(Data(Path("work/dispatch/replay/80")))
