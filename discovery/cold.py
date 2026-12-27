"""Simulate a catalogue of first-seen items, with content-only and warm controls."""

import os
import time
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
from common import Data
from content import CUT, SEEDS, ColdIndex, dense_profile, load_catalogue
from evaluation import ci, costs, means, measure


def cold_catalogue(d, cat, w):
    if d.t.max() >= CUT[w]:
        raise ValueError("history beyond cutoff")
    first = np.full(len(d.ids), CUT[w], dtype="i4")
    np.minimum.at(first, d.m, d.t)
    cold = first >= CUT[w] - 90 * 86400
    count = np.bincount(d.m, minlength=len(d.ids))
    weights = np.bincount(d.m, weights=d.r >= 4, minlength=len(d.ids))
    vec = cat.vectors(cat.code[d.ids])
    prior = weights[~cold] @ vec[~cold]
    index = ColdIndex(cat, d.ids[cold], cat.code[d.ids[cold]], prior)
    return cold, vec, index, count[cold]


def profile(d, cold, vec, i):
    a, b = d.seen.indptr[d.eval[i] : d.eval[i] + 2]
    seen = d.m[a:b]
    mask = (d.r[a:b] >= 4) & ~cold[seen]
    v = vec[seen[mask]]
    return d.ids[seen[cold[seen]]], dense_profile(v), dense_profile(v, d.t[a:b][mask])


def run(w):
    d = Data(Path("work") / str(w))
    cat = load_catalogue(Path(os.environ["ML32"]))
    start = time.perf_counter()
    cold, vec, index, count = cold_catalogue(d, cat, w)
    year = datetime.fromtimestamp(CUT[w], UTC).year
    yrs = cat.years[index.ids]
    truth = np.asarray(d.y[:, index.ids].sum(1)).ravel()
    eligible = truth > 0
    future = np.unique(d.y.indices)
    absent = np.setdiff1d(future, d.ids)
    print(
        "CATALOG",
        w,
        d.n,
        len(index.ids),
        int((cat.code[index.ids] == 0).sum()),
        int((yrs == 0).sum()),
        int(((yrs >= year - 1) & (yrs <= year)).sum()),
        int((yrs > year).sum()),
        eligible.sum(),
        truth.sum(),
        d.truth.sum(),
        len(absent),
        np.isin(d.y.indices, absent).sum(),
        round(time.perf_counter() - start, 4),
        flush=True,
    )
    pp = []
    times = []
    for i in range(d.n):
        p, t = measure(lambda i=i: profile(d, cold, vec, i))
        pp.append(p)
        times.append(t)
    print("PROFILE", w, sum(not u.any() for _, u, _ in pp), *costs(times))
    metrics = {}
    for k in ["global", "personal", "recent", "warm", *SEEDS]:
        output = np.full((d.n, 100), -1, "i4")
        rng = np.random.default_rng(k) if isinstance(k, int) else None
        speed = []
        for i, (excluded, u, recent) in enumerate(pp):

            def rank(k=k, u=u, recent=recent, rng=rng, excluded=excluded):
                prior = u if k == "personal" else recent if k == "recent" else None
                extra = (
                    rng.random(len(index.ids))
                    if rng is not None
                    else count
                    if k == "warm"
                    else None
                )
                return index.rank(prior, excluded, override=extra)

            pred, t = measure(rank)
            speed.append(t)
            output[i, : len(pred)] = pred
        assert (
            not np.asarray(
                d.q[
                    np.repeat(np.arange(d.n), 100),
                    np.searchsorted(d.ids, output.ravel().clip(0)),
                ]
            )
            .reshape(output.shape)[output > 0]
            .any()
        )
        h = d.hits(output)
        disc = 1 / np.log2(np.arange(2, 12))
        nd = h[:, :10] @ disc / disc.cumsum()[truth.clip(1, 10) - 1]
        recall = h.sum(1) / truth.clip(min=1)
        hit = h[:, :10].any(1)
        top = output[:, :10]
        metrics[k] = np.column_stack([nd, recall, hit])[eligible]
        print(
            "COLD",
            w,
            k,
            *means(metrics[k]),
            hit.sum(),
            len(np.unique(top[top > 0])),
            int((top[:, 0] < 0).sum()),
            *costs(speed),
            flush=True,
        )
    metrics["random"] = np.mean([metrics[s] for s in SEEDS], axis=0)
    print("RANDOM", w, *means(metrics["random"]))
    for a, b in [
        ("personal", "global"),
        ("personal", "random"),
        ("recent", "personal"),
        ("warm", "personal"),
    ]:
        delta = metrics[a] - metrics[b]
        print("GAP", w, a, b, *ci(delta[:, 0]), *ci(delta[:, 1]), flush=True)


if __name__ == "__main__":
    for window in (70, 80):
        run(window)
