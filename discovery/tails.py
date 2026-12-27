"""Paired expansion of discovery/PLAN, frozen candidate budget, no user-level output."""

import os
import time
from pathlib import Path

import numpy as np
from common import Data
from content import SEEDS, interests, load_catalogue
from evaluation import ci, costs, means, measure
from scipy.sparse import load_npz
from tail_policy import choose, prepare


def make(d, i, cat, b, c):
    sl = slice(*d.seen.indptr[d.eval[i] : d.eval[i] + 2])
    liked = d.ids[d.m[sl][d.r[sl] >= 4]]
    p = interests(cat, liked)
    return p, prepare(c[i], b[i], p, cat.code)


def measure_list(d, cat, out, known, rare, basehit, base):
    codes = cat.code[out]
    nov = ((codes & ~known[:, None]) != 0) & (known[:, None] != 0)
    low = ((codes & rare[:, None]) != 0) & (known[:, None] != 0)
    hits = d.hits(out).astype(bool)
    nh = hits & nov
    n, r, _ = d.metrics(out)
    same = out == base
    gained = ((~same) & hits).sum(1)
    gone = ((~same) & basehit).sum(1)
    return np.column_stack(
        [
            n,
            r,
            hits.any(1),
            nov.any(1),
            nh.any(1),
            nh.sum(1),
            (hits & low).any(1),
            (~same).any(1),
            (~same).sum(1),
            gained,
            gone,
            (basehit.any(1) & ~hits.any(1)),
            (~basehit.any(1) & hits.any(1)),
            ((~same) & nh).sum(1),
            ((out > 0) & (codes == 0)).sum(1),
        ]
    )


def follow(d, cat, known, out, dated, w, label):
    hits = d.hits(out).astype(bool)
    rows, cols = np.where(
        hits & ((cat.code[out] & ~known[:, None]) != 0) & (known[:, None] != 0)
    )
    anytime = set()
    mature = set()
    censored = 0
    for i, j in zip(rows, cols, strict=True):
        mid = out[i, j]
        sl = slice(*d.y.indptr[i : i + 2])
        movies = d.y.indices[sl]
        days = dated[sl]
        day = days[np.searchsorted(movies, mid)]
        if day + 30 >= ({70: 1538547585, 80: 1604590052}[w] // 86400):
            censored += 1
            continue
        mature.add(i)
        future = (days > day) & (days <= day + 30)
        if (cat.code[movies[future]] & (cat.code[mid] & ~known[i])).any():
            anytime.add(i)
    print("FOLLOW", w, label, len(rows), censored, len(mature), len(anytime))


def audit(w):
    root = Path("work/dispatch")
    d = Data(Path("work") / str(w))
    cat = load_catalogue(Path(os.environ["ML32"]))
    with np.load(root / f"reference{w}.npz") as z:
        np.testing.assert_array_equal(z["uid"], d.uid)
        b, c = z["b"], z["c"]
    started = time.perf_counter()
    count = np.bincount(d.m, minlength=len(d.ids))
    bucket = np.zeros(len(cat.code), "i4")
    bucket[d.ids] = np.floor(np.log2(count)).astype("i4")
    pp = []
    duration = []
    for i in range(d.n):
        item, t = measure(lambda i=i: make(d, i, cat, b, c))
        pp.append(item)
        duration.append(t)
    profiles, pools = zip(*pp, strict=True)
    known = np.array([p.known for p in profiles], "u4")
    rare = np.array([p.rare for p in profiles], "u4")
    eligible = np.array([len(p.linked) > 0 and len(p.original) > 0 for p in pools])
    one = (
        np.array(
            [
                len(p.unfamiliar[bucket[p.unfamiliar] == bucket[p.linked[0]]]) == 1
                if len(p.linked)
                else False
                for p in pools
            ]
        )
        & eligible
    )
    pop = np.array([np.mean(bucket[d.ids[d.q[i].indices]] >= 10) for i in range(d.n)])
    tag = load_npz(Path("work/ad") / str(w) / "profile.npz").getnnz(axis=1)
    groups = {
        "short": d.cnt <= 20,
        "mid": (d.cnt > 20) & (d.cnt <= 50),
        "long": d.cnt > 50,
        "eligible": eligible,
        "choice": eligible & ~one,
        "popular": pop >= 0.5,
        "other": pop < 0.5,
        "tags_sparse": tag < 100,
        "tags_dense": tag >= 100,
    }
    dated = np.load(root / f"days{w}.npy")
    assert len(dated) == len(d.y.indices)
    print(
        "INFO",
        w,
        d.n,
        eligible.sum(),
        one.sum(),
        (known == 0).sum(),
        (np.bitwise_count(known) == len(cat.names)).sum(),
        round(d.metrics(b)[1].mean(), 8),
        round(time.perf_counter() - started, 3),
        *costs(duration),
        flush=True,
    )
    basehit = d.hits(c).astype(bool)
    arms = {}

    def score(name, method, k, seeds):
        metrics = []
        timings = []
        cover = []
        unknown = []
        for seed in seeds:
            rng = np.random.default_rng(seed)
            out = np.full_like(c, -1)
            for i, p in enumerate(pools):
                limit = k if k is not None else p.dynamic

                def select(p=p, limit=limit, rng=rng):
                    return choose(p, method, limit, cat.code, bucket, rng)

                ids, t = measure(select)
                out[i, : len(ids)] = ids
                timings.append(t)
                delta = ids[ids != p.original]
                if len(delta) != min(limit, len(p.linked), len(p.original)) or len(
                    set(ids)
                ) != len(ids):
                    raise AssertionError("quota")
                if method == "match" and not np.array_equal(
                    bucket[delta], bucket[p.linked[: len(delta)]]
                ):
                    raise AssertionError("popularity")
            if name in ("C", "link1", "dyn"):
                follow(d, cat, known, out, dated, w, name)
            if name == "C":
                np.testing.assert_array_equal(c, out)
            cover.append(len(np.unique(out[out > 0])))
            unknown.append(int((out[:, 0] < 0).sum()))
            metrics.append(measure_list(d, cat, out, known, rare, basehit, c))
        m = arms[name] = np.mean(metrics, axis=0)
        print(
            "ARM",
            w,
            name,
            *means(m),
            "COVER",
            np.mean(cover),
            np.mean(unknown),
            "TIME",
            *costs(timings),
            flush=True,
        )

    score("C", "linked", 0, [7])
    for k in (1, 2, 3, 5):
        score(f"link{k}", "linked", k, [7])
    score("dyn", "linked", None, [7])
    score("matched", "match", 1, SEEDS)
    score("random", "random", 1, SEEDS)
    score("diverse", "diverse", 1, [7])
    score("dm", "match", None, SEEDS)
    for arm, value in arms.items():
        if arm == "C":
            continue
        delta = value - arms["C"]
        print("VS_C", w, arm, *ci(delta[:, 0]), *ci(delta[:, 4]), flush=True)
    for a, control in (("link1", "matched"), ("dyn", "dm")):
        delta = arms[a] - arms[control]
        quality = ci((arms[a] - arms["C"])[:, 0])
        discovery = ci(delta[:, 4])
        print(
            "PAIRED",
            w,
            a,
            control,
            *ci(delta[:, 0]),
            *discovery,
            *ci(delta[:, 6]),
            int(quality[1] >= -0.005 and discovery[1] > 0),
            flush=True,
        )
        for key, mask in groups.items():
            if not mask.any():
                continue
            print(
                "GROUP",
                w,
                a,
                key,
                mask.sum(),
                int(eligible[mask].sum()),
                *means(
                    np.column_stack(
                        [
                            (arms[a] - arms["C"])[mask, 0],
                            delta[mask, 4],
                            delta[mask, 6],
                            arms[a][mask, 7],
                        ]
                    )
                ),
            )
    for name in (
        "C",
        "link1",
        "link2",
        "link3",
        "link5",
        "dyn",
        "matched",
        "random",
        "diverse",
        "dm",
    ):
        print(
            "COUNTS",
            w,
            name,
            *np.round(arms[name][:, [4, 5, 7, 8, 9, 10, 11, 12, 13]].sum(axis=0), 2),
        )


if __name__ == "__main__":
    for w in (70, 80):
        audit(w)
