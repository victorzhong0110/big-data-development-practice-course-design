"""Matched t50 LambdaRank fits, scored on all eligible users, without sampled labels."""

import sys
import time

import lightgbm as lgb
import numpy as np
from common import Data
from engine import ROOT, loc
from rank_control import Window


def columns(name):
    if name == "base":
        return list(range(10))
    if name == "full":
        return list(range(14))
    if name in ("raw", "rank", "z"):
        start = {"raw": 10, "rank": 13, "z": 16}[name]
        return [*range(10), *range(start, start + 3)]
    if name in ["s128", "s1024"]:
        j = 19 if name == "s128" else 22
        return [*range(19), *range(j, j + 3)]
    assert name and set(name) <= set("DST")
    return [*range(10), *[j for j in range(10, 19) if "DST"[(j - 10) % 3] in name]]


def score(d, row, mid, x, name):
    path = ROOT / (name + ".txt")
    if d.d.name == "50":
        y = np.asarray(d.y[row, mid]).reshape(-1).astype("i4")
        group = np.bincount(row)
        start = time.monotonic()
        model = lgb.train(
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
        model.save_model(str(path))
        print(
            "TRAIN",
            name,
            len(row),
            x.shape[1],
            round(time.monotonic() - start, 3),
            flush=True,
        )
        return
    return lgb.Booster(model_file=str(path)).predict(x, num_threads=1)


def save(d, seed, key, v):
    n, r, h = d.metrics(v)
    print(
        "ARM",
        d.d.name,
        seed,
        key,
        round(n.mean(), 7),
        round(r.mean(), 7),
        round((h / d.truth).mean(), 7),
        len(np.unique(v[:, :10][v[:, :10] > 0])),
        (v[:, 0] < 0).sum(),
        flush=True,
    )
    np.savez(ROOT / d.d.name / f"{key}{seed}.npz", n=n, r=r, top=v[:, :10])


def run(win, seed, names):
    if names == ["full"]:
        w = Window(loc(win), seed)
        pred = score(w.d, w.row, w.mid, w.features, "full")
        if pred is not None:
            save(w.d, seed, "full", w.order(pred, w.masks[0]))
            save(w.d, seed, "globalW", w.order(pred, w.inside))
        return
    d = Data(loc(win))
    with np.load(ROOT / str(win) / f"local{seed}.npz") as z:
        row, mid, x = z["row"], z["mid"], z["x"]
    starts = np.bincount(row, minlength=d.n).cumsum()
    pos = np.arange(len(row)) - np.r_[0, starts[:-1]][row]
    assert pos.max() == 99
    for name in names:
        pred = score(d, row, mid, np.ascontiguousarray(x[:, columns(name)]), name)
        if pred is not None:
            idx = np.lexsort((mid, -pred, row))
            v = np.full((d.n, 100), -1, "i4")
            v[row, pos] = mid[idx]
            save(d, seed, name, v)


if __name__ == "__main__":
    for arg in sys.argv[2:]:
        run(*map(int, arg.split(":")), sys.argv[1].split(","))
