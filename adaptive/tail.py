"""Keep ST head. Buy only one additional top list, filling fixed tail quotas."""

import time

import lightgbm as lgb
import numpy as np
from compare import delta
from engine import ROOT, Engine, best
from gate import read
from ranking import columns


def merge(primary, extra, k):
    extra = extra[extra >= 0]
    inside = primary[primary >= 0]
    unique = extra[~np.isin(extra, inside, kind="sort")]
    n = min(len(unique), max(k, 100 - len(inside)))
    return np.r_[inside[: 100 - n], unique[:n]]


def run(w):
    e = Engine(w)
    d = e.d
    p = ROOT / str(w)
    with np.load(p / "local42.npz") as f:
        x, row, mid = f["x"], f["row"], f["mid"]
    model = lgb.Booster(model_file=str(ROOT / "ST.txt"))
    cols = columns("ST")
    scores = model.predict(x[:, cols], num_threads=1)
    idx = np.lexsort((mid, -scores, row))
    base = np.full((d.n, 100), -1, "i4")
    base[
        row,
        np.arange(len(row)) - np.r_[0, np.bincount(row, minlength=d.n).cumsum()][row],
    ] = mid[idx]
    st = read(w, "ST")
    assert np.array_equal(st["top"], base[:, :10])
    full = read(w, "full")
    samples = np.random.default_rng(341).choice(d.n, 512, replace=False)
    for j, key in enumerate(["D90", "Signed42", "Tags"]):
        ref = np.load(d.d / (key + ".npy"))[:, :100]
        for k in [10, 25, 50]:
            out = np.full_like(base, -1)
            for i in range(len(base)):
                a = merge(base[i], ref[i], k)
                out[i, : len(a)] = a
            n, r, _ = d.metrics(out)
            print(
                "TAIL",
                w,
                key,
                k,
                n.mean(),
                r.mean(),
                delta(r - st["r"]),
                delta(r - full["r"]),
                int((out[:, 0] < 0).sum()),
                flush=True,
            )

    def request(i, j):
        t = time.thread_time_ns()
        start = time.perf_counter_ns()
        q = e.request(i)
        ids, x, _ = e.local(q, mask=6)
        if len(ids):
            scores = model.predict(np.ascontiguousarray(x[:, cols]), num_threads=1)
            ids = ids[np.lexsort((ids, -scores))]
        if j >= 0:
            ids = merge(ids, best(e.aux(q, mask=1 << j)[j]), 25)
        out = d.ids[ids]
        return time.thread_time_ns() - t, time.perf_counter_ns() - start, out

    rng = np.random.default_rng(519)
    for i in samples[:10]:
        for j in range(-1, 3):
            request(i, j)
    stats = {j: [] for j in range(-1, 3)}
    for i in samples:
        for j in rng.permutation([-1, 0, 1, 2]):
            c, t, out = request(i, j)
            stats[j].append((c, t))
            assert len(out) == len(set(out)) <= 100
    for j, v in stats.items():
        c, t = np.array(v).T / 1000
        print("TAILTIME", w, j, len(v), c.mean(), t.mean(), np.percentile(t, 95))


if __name__ == "__main__":
    for w in [70, 80]:
        run(w)
