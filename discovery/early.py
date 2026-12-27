"""Post hoc: at equal item ages, what does a little early feedback buy?"""

import os
from pathlib import Path

import numpy as np
from cold import cold_catalogue, profile
from common import Data
from content import CUT, ColdIndex, load_catalogue
from evaluation import ci, costs, means, measure


def counts(d, w, cold):
    when = np.full(len(d.ids), CUT[w], dtype="i4")
    np.minimum.at(when, d.m, d.t)
    # Include only items with 28 completed days by the date of scoring.
    cohort = cold & (when <= CUT[w] - 28 * 86400)
    mask = cohort[d.m]
    col = d.m[mask]
    age = d.t[mask].astype("i8") - when[col]
    result = {
        k: np.bincount(col[age < k * 86400], minlength=len(d.ids))[cohort]
        for k in (1, 7, 28)
    }
    assert (
        (result[1] > 0).all()
        and (result[1] <= result[7]).all()
        and (result[7] <= result[28]).all()
    )
    return cohort, result


def rerank(index, seen, u, k, counts, personalize):
    # Overall volume first. Content can only separate equal counts.
    scores = counts[k] if k else np.zeros(len(index.ids))
    if personalize:
        scores = scores + 0.5 * (index.vec @ (u if u.any() else index.prior))
    return index.rank(None, seen, override=scores)


def run(w):
    d = Data(Path("work") / str(w))
    cat = load_catalogue(Path(os.environ["ML32"]))
    cold, vec, old, _ = cold_catalogue(d, cat, w)
    eligible, stats = counts(d, w, cold)
    catalog = d.ids[eligible]
    index = ColdIndex(cat, catalog, cat.code[catalog], old.prior)
    profiles = [profile(d, cold, vec, i)[:2] for i in range(d.n)]
    y = np.asarray(d.y[:, catalog].sum(1)).ravel()
    users = y > 0
    print(
        "EARLY",
        w,
        len(catalog),
        users.sum(),
        y.sum(),
        *[(a > 1).sum() for a in stats.values()],
    )
    all_metrics = {}
    for k, personal in [
        (0, True),
        (1, False),
        (1, True),
        (7, False),
        (7, True),
        (28, False),
        (28, True),
    ]:
        out = np.full((d.n, 100), -1, "i4")
        timings = []
        for i, (seen, u) in enumerate(profiles):

            def call(seen=seen, u=u, k=k, personal=personal):
                return rerank(index, seen, u, k, stats, personal)

            v, t = measure(call)
            if set(v).intersection(seen):
                raise AssertionError("repeat")
            out[i, : len(v)] = v
            timings.append(t)
        h = d.hits(out)
        disc = 1 / np.log2(np.arange(2, 12))
        dcg = h[:, :10] @ disc / disc.cumsum()[y.clip(1, 10) - 1]
        r = h.sum(1) / y.clip(min=1)
        arm = str(k) + ("p" if personal else "v")
        mat = all_metrics[arm] = np.column_stack([dcg, r])[users]
        top = out[:, :10]
        print(
            "SCORE",
            w,
            arm,
            *means(mat),
            int(h[:, :10].any(1).sum()),
            len(np.unique(top[top > 0])),
            int((top[:, 0] < 0).sum()),
            *costs(timings),
            flush=True,
        )
    for a, b in [
        ("1v", "0p"),
        ("7v", "1v"),
        ("28v", "7v"),
        ("1p", "1v"),
        ("7p", "7v"),
        ("28p", "28v"),
    ]:
        dif = all_metrics[a] - all_metrics[b]
        print("DIFF", w, a, b, *ci(dif[:, 0]), *ci(dif[:, 1]), flush=True)


if __name__ == "__main__":
    for w in (70, 80):
        run(w)
