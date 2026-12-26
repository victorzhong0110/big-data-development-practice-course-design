"""Isolate legacy batch arithmetic without mutating live snapshots.

Use current indexes, switch only reduction order/time-weight arithmetic and
sparse traversal. All artifacts except aggregate counters are temporary.
"""

import sys
import tempfile
from pathlib import Path

import numpy as np
from engine import Engine, loc
from prefix_tradeoff import splice
from rank_control import Window

KEYS = ("Half365", "D90", "Signed42", "Tags")
FROZEN = {70: [0.1716084, 0.1768587, 0.1783278], 80: [0.1684252, 0.1793232, 0.1801586]}


def rebuild(w, dest):
    e = Engine(w)
    d = e.d
    src = loc(w)
    dest.mkdir()
    for k in ("users", "ids", "u", "m", "r", "t"):
        (dest / (k + ".npy")).symlink_to((src / (k + ".npy")).resolve())
    (dest / "labels.npz").symlink_to((src / "labels.npz").resolve())
    # Save writes only into a fresh directory; original snapshots are never targets.
    d.d = dest
    d.factors("Signed42", e.user, e.item, e.valid)
    out = np.full((3, d.n, 100), -1, "i4")
    past = d.seen.astype("i4")
    past.data[:] = np.where(d.r >= 4, d.t, 0)
    past = past[d.eval][:, e.pick]
    past.eliminate_zeros()
    age = (
        np.repeat(past.max(1).toarray().ravel(), np.diff(past.indptr)) - past.data
    ) / 86400.0
    q = past.astype("f4")
    q.data[:] = np.exp2(-age / 365)
    seen = d.q[:, e.pick]

    def ordered(row):
        p = np.flatnonzero(row > 0)
        return p[np.argsort(-row[p], kind="stable")[:100]]

    for i in range(0, d.n, 96):
        z = q[i : i + 96] @ e.ease
        z[seen[i : i + 96].nonzero()] = -np.inf
        for j, row in enumerate(z, i):
            ids = e.pick[ordered(row)]
            out[0, j, : len(ids)] = d.ids[ids]
    for i, u in enumerate(d.eval):
        sl = slice(*d.seen.indptr[u : u + 2])
        mask = d.r[sl] >= 4
        liked = d.m[sl][mask]
        if not len(liked):
            continue
        t = d.t[sl][mask]
        age = (t.max() - t) / 86400.0
        ix = e.near[liked].ravel()
        ok = ix >= 0
        wt = (e.sim[liked] * np.exp2(-age[:, None] / 90)).ravel()
        z = np.bincount(ix[ok], weights=wt[ok], minlength=e.n)
        z[d.m[sl]] = 0
        ids = ordered(z)
        out[1, i, : len(ids)] = d.ids[ids]
    # The original sparse profile is not sorted after multiplication.
    from sklearn.preprocessing import normalize

    x = d.seen.astype("f4")
    x.data[:] = d.r >= 4
    x.eliminate_zeros()
    prof = normalize(x[d.eval] @ e.tag)
    for i in range(0, d.n, 64):
        z = (prof[i : i + 64] @ e.post).toarray()
        z[d.q[i : i + 64].nonzero()] = 0
        for j, row in enumerate(z, i):
            ids = ordered(row)
            out[2, j, : len(ids)] = d.ids[ids]
    for k, v in zip(("Half365", "D90", "Tags"), out, strict=True):
        np.save(dest / (k + ".npy"), v)
    changed = []
    for key in KEYS:
        a, b = [np.load(p / (key + ".npy"))[:, :100] for p in (src, dest)]
        diff = a != b
        print(
            "DRIFT",
            w,
            key,
            int(diff.sum()),
            int(diff.any(1).sum()),
            int((np.sort(a) != np.sort(b)).any(1).sum()),
            flush=True,
        )
        if diff.any():
            changed.append(key)
    return changed


def evaluate(model, v, label):
    d = v.d
    r = v.ranks.astype(float)
    rr = np.where(r <= 100, 1 / (r + 10), 0)
    s = rr[:, 1] + rr[:, 2] + rr[:, 3] + 4 * rr[:, 0]
    a = v.order(s, s > 0)
    b = v.order(model.predict(v.features, num_threads=1), v.masks[0])
    c = np.empty_like(a[:, :10])
    k = np.select([d.cnt <= 20, d.cnt <= 50], [10, 6], default=7)
    for j in (6, 7, 10):
        ix = k == j
        c[ix] = splice(b[ix, :10], a[ix, :10], j)
    metrics = [round(d.metrics(z)[0].mean(), 7) for z in [a, b, c]]
    w = int(d.d.name)
    print(
        "TRANSFER",
        w,
        label,
        *metrics,
        int(np.allclose(metrics, FROZEN[w], rtol=0, atol=1e-7)),
        flush=True,
    )


def run(root):
    changed = rebuild(50, root / "50")
    for w in [70, 80]:
        rebuild(w, root / str(w))
    original = {k: np.load(root / "50" / (k + ".npy")) for k in KEYS}
    models = {}
    for label, keys in [("batch", KEYS)] + [
        (key, [key]) for key in changed if len(changed) > 1
    ]:
        for key in KEYS:
            if key not in keys:
                np.save(root / "50" / (key + ".npy"), np.load(loc(50) / (key + ".npy")))
            else:
                np.save(root / "50" / (key + ".npy"), original[key])
        tr = Window(root / "50", 42)
        print("TRAIN_SET", label, len(tr.row))
        models[label] = tr.fit("cross")
        del tr
    for w in [70, 80]:
        for label, path in [("live", loc(w)), ("batch", root / str(w))]:
            v = Window(path, 42)
            for name, m in models.items():
                evaluate(m, v, name + "_" + label)
            del v


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(dir=sys.argv[1]) as tmp:
        run(Path(tmp))
