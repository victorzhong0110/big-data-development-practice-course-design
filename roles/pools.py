"""Train restricted expansion rankers. Movie ids are global on disk, local within requests."""

import sys
from pathlib import Path
from time import monotonic

import lightgbm as lgb
import numpy as np
from engine import ROOT, Engine, best
from gate import read
from ranking import columns

OUT = Path("work/roles")
MASK = {"S": 2, "D": 1, "DS": 3, "B": 7}


def compact(z):
    ok = np.flatnonzero(np.isfinite(z))
    return ok[best(z[ok])].astype("i4")


def union(pools):
    ids = np.unique(np.concatenate(pools))
    ranks = np.full((len(ids), len(pools)), 101, "i4")
    for j, p in enumerate(pools):
        ranks[np.searchsorted(ids, p), j] = np.arange(1, len(p) + 1)
    return ids, ranks


def features(common, ranks, tags):
    if tags is None:
        return np.column_stack([common, ranks[:, 1:], (ranks <= 100).sum(1)]).astype(
            "f4"
        )
    return np.column_stack([common, ranks[:, 1:], tags, (ranks <= 100).sum(1)]).astype(
        "f4"
    )


def tag_scores(e, i, ids):
    empty = np.empty(0, "i4")
    return e.aux((i, empty, empty, np.empty(0)), ids, 4)[2]


def order(model, x, row, mid, n):
    pred = model.predict(x, num_threads=1)
    ix = np.lexsort((mid, -pred, row))
    out = np.full((n, 100), -1, "i4")
    pos = np.arange(len(row)) - np.r_[0, np.bincount(row, minlength=n).cumsum()][row]
    valid = pos < 100
    out[row[valid], pos[valid]] = mid[ix[valid]]
    return out


def run(w, seed):
    start = monotonic()
    e = Engine(w, seed)
    d = e.d
    z = np.load(ROOT / str(w) / f"local{seed}.npz")
    ctx = z["ctx"]
    row, mid, x = z["row"], z["mid"], z["x"]
    st = order(
        lgb.Booster(model_file=str(ROOT / "ST.txt")), x[:, columns("ST")], row, mid, d.n
    )
    if seed == 42 and w != 50:
        assert np.array_equal(st[:, :10], read(w, "ST")["top"])
    lists = [
        np.load(d.d / (k + ".npy"))[:, :100]
        for k in ["Half365", "D90", f"Signed{seed}", "Tags"]
    ]
    results = {"ST": st, "D90": lists[1], "ALS": lists[2], "Tags": lists[3]}
    for name, mask in MASK.items():
        if w == 50 and name == "B":
            continue
        sel = [0] + [j + 1 for j in range(3) if mask & (1 << j)]
        rows = []
        movies = []
        data = []
        for i in range(d.n):
            ids, ranks = union([v[i, v[i] > 0] for v in [lists[j] for j in sel]])
            local = np.searchsorted(d.ids, ids).astype("i4")
            common = e.common((i, None, None, None, ctx[i, :5]), local, ranks[:, 0])
            tags = None if name == "B" else tag_scores(e, i, local)
            data.append(features(common, ranks, tags))
            rows.append(np.full(len(ids), i, "i4"))
            movies.append(ids)
        row, mid, x = np.concatenate(rows), np.concatenate(movies), np.vstack(data)
        path = OUT / (name + ".txt") if name != "B" else ROOT / "full.txt"
        if w == 50:
            y = np.asarray(d.y[row, mid]).ravel().astype("i4")
            group = np.bincount(row)
            t = monotonic()
            m = lgb.train(
                dict(
                    objective="lambdarank",
                    num_leaves=15,
                    min_data_in_leaf=200,
                    learning_rate=0.05,
                    lambdarank_truncation_level=13,
                    num_threads=1,
                    seed=42,
                    deterministic=True,
                    force_col_wise=True,
                    verbosity=-1,
                ),
                lgb.Dataset(x, label=y, group=group[group > 0]),
                num_boost_round=60,
            )
            m.save_model(str(path))
            print("FIT", name, len(row), round(monotonic() - t, 3), flush=True)
        else:
            results[name] = order(lgb.Booster(model_file=str(path)), x, row, mid, d.n)
            if name == "B":
                assert np.array_equal(
                    results[name][:, :10], read(w, "full", seed)["top"]
                )
                np.testing.assert_allclose(
                    d.metrics(results[name])[1], read(w, "full", seed)["r"]
                )
            print(
                "POOL",
                w,
                seed,
                name,
                len(row),
                round(monotonic() - start, 2),
                flush=True,
            )
    if w != 50:
        np.savez(OUT / f"{w}-{seed}.npz", **results, ctx=ctx[:, :14])


if __name__ == "__main__":
    for arg in sys.argv[1:]:
        run(*map(int, arg.split(":")))
