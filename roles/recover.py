"""Regenerate just the seed-42 serving inputs from four P3 snapshots and native indexes."""

import sys

import numpy as np
import pyarrow.parquet as pq
from common import Data
from engine import ROOT, Engine, loc
from pools import compact


def recover(w):
    path = loc(w)
    dest = ROOT / str(w)
    d = Data(path)
    for key, keys in [("users", d.users), ("items", d.ids)]:
        t = pq.read_table(path / f"Signed42-{key}")
        ix = np.searchsorted(keys, t["id"].to_numpy())
        assert np.array_equal(keys[ix], t["id"].to_numpy())
        out = np.zeros((len(keys), 16), "f4")
        out[ix] = t["features"].combine_chunks().values.to_numpy().reshape(-1, 16)
        np.save(dest / (key + "42.npy"), out[d.eval] if key == "users" else out)
    del d
    e = Engine(w)
    d = e.d
    lists = np.full((4, d.n, 100), -1, "i4")
    x = []
    ctx = []
    mid = []
    rows = []
    for i in range(d.n):
        q = e.request(i)
        full = e.aux(q)
        ids, f, probe = e.local(q)
        for j, v in enumerate([ids, *map(compact, full)]):
            lists[j, i, : len(v)] = d.ids[v]
        rows.append(np.full(len(ids), i, "i4"))
        x.append(f)
        mid.append(d.ids[ids])
        ctx.append(np.r_[e.context(q), probe])
        if i % 1000 == 0:
            print("USER", w, i, flush=True)
    for a, arr in zip(["Half365", "D90", "Signed42", "Tags"], lists):
        np.save(path / (a + ".npy"), arr)
        n, r, _ = d.metrics(arr)
        print("REBUILT", w, a, n.mean(), r.mean(), flush=True)
    np.savez(
        dest / "local42.npz",
        row=np.concatenate(rows),
        mid=np.concatenate(mid),
        x=np.vstack(x),
        ctx=np.array(ctx),
    )


if __name__ == "__main__":
    recover(int(sys.argv[1]))
