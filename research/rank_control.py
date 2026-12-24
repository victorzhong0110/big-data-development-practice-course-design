"""Same rows for feature ablations, same scores for pool ablations."""

import sys
import time
from pathlib import Path

import lightgbm as lgb
import numpy as np
from common import Data
from compare import delta


class Window:
    def __init__(self, path, seed):
        d = self.d = Data(path)
        cutoff = {
            "50": 1272560297,
            "60": 1422823574,
            "70": 1476381981,
            "80": 1538547585,
        }[path.name]
        keys = ["Half365", "D90", f"Signed{seed}", "Tags"]
        raw = [np.load(path / (k + ".npy"))[:, :100] for k in keys]
        self.w = raw[0]
        rows, slots = np.where(np.hstack(raw) > 0)
        ids = np.hstack(raw)[rows, slots]
        radix = int(d.ids.max()) + 1
        code, where = np.unique(rows * radix + ids, return_inverse=True)
        self.row = code // radix
        self.mid = (code % radix).astype("i4")
        ix = np.searchsorted(d.ids, self.mid)
        assert np.array_equal(self.mid, d.ids[ix])
        assert not np.asarray(d.q[self.row, ix]).any()
        ranks = np.full((len(code), 4), 101, "i2")
        ranks[where, slots // 100] = 1 + slots % 100
        assert (ranks < 101).sum() == len(rows)
        self.ranks = ranks
        self.inside = ranks[:, 0] <= 100
        self.y = np.asarray(d.y[self.row, self.mid]).reshape(-1).astype("i4")
        count = np.bincount(d.m)
        likes = np.bincount(d.m, weights=d.r >= 4, minlength=len(count))
        recent = np.bincount(
            d.m, weights=d.t >= cutoff - 90 * 86400, minlength=len(count)
        )
        mean = np.bincount(d.m, weights=d.r) / count
        user = []
        for u in d.eval:
            sl = slice(d.seen.indptr[u], d.seen.indptr[u + 1])
            t, r = d.t[sl], d.r[sl]
            user.append(
                [
                    len(t),
                    np.ptp(t) / 86400,
                    (cutoff - t.max()) / 86400,
                    (r >= 4).mean(),
                    r.mean(),
                ]
            )
        self.features = np.column_stack(
            [
                ranks[:, 0],
                count[ix],
                likes[ix] / count[ix],
                recent[ix] / count[ix],
                mean[ix],
                np.asarray(user)[self.row],
                ranks[:, 1:],
                (ranks <= 100).sum(1),
            ]
        ).astype("f4")
        self.masks = [np.ones(len(code), bool), self.inside]
        print(
            "POOL",
            path.name,
            seed,
            d.n,
            self.inside.sum(),
            len(code),
            int(self.y[self.inside].sum()),
            int(self.y.sum()),
            flush=True,
        )

    def fit(self, key):
        mask = self.masks[int(key == "only")]
        cols = 14 if key == "cross" else 10
        group = np.bincount(self.row[mask])
        group = group[group > 0]
        assert group.sum() == mask.sum()
        data = lgb.Dataset(self.features[mask, :cols], label=self.y[mask], group=group)
        start = time.monotonic()
        model = lgb.train(
            dict(
                objective="lambdarank",
                num_leaves=15,
                min_data_in_leaf=200,
                learning_rate=0.05,
                lambdarank_truncation_level=13,
                num_threads=3,
                seed=42,
                deterministic=True,
                force_col_wise=True,
                verbosity=-1,
            ),
            data,
            num_boost_round=60,
        )
        print(
            "FIT", key, len(group), cols, round(time.monotonic() - start, 2), flush=True
        )
        return model

    def order(self, score, mask):
        assert np.isfinite(score).all()
        idx = np.flatnonzero(mask)
        idx = idx[np.lexsort((self.mid[idx], -score[idx], self.row[idx]))]
        rows = self.row[idx]
        starts = np.bincount(rows, minlength=self.d.n).cumsum()
        pos = np.arange(len(rows)) - np.r_[0, starts[:-1]][rows]
        ok = pos < 100
        out = np.full_like(self.w, -1)
        out[rows[ok], pos[ok]] = self.mid[idx[ok]]
        return out

    def replay(self, models):
        out = {"W": self.w}
        for key, model in models.items():
            score = model.predict(
                self.features[:, : model.num_feature()], num_threads=3
            )
            out[key + "W"] = self.order(score, self.inside)
            np.testing.assert_array_equal(
                np.sort(out[key + "W"], axis=1), np.sort(self.w, axis=1)
            )
            if key != "only":
                out[key + "Union"] = self.order(score, self.masks[0])
            if key == "cross":
                protected = self.w.copy()
                protected[:, :10] = self.order(score, self.ranks[:, 0] <= 10)[:, :10]
                np.testing.assert_array_equal(
                    np.sort(protected[:, :10], axis=1), np.sort(self.w[:, :10], axis=1)
                )
                out["protect"] = protected
        # Independent of fitted scores, the raw W ranks must reconstruct W exactly.
        np.testing.assert_array_equal(
            self.order(-self.ranks[:, 0], self.inside), self.w
        )
        return out


def evaluate(win, models, frozen=None):
    d = win.d
    metrics = {}
    for key, v in win.replay(models).items():
        a, r, h = d.metrics(v)
        metrics[key] = (a, r)
        print(
            "ARM",
            key,
            round(a.mean(), 7),
            round(r.mean(), 7),
            round((h / d.truth).mean(), 7),
            len(np.unique(v[:, :10][v[:, :10] > 0])),
            (v[:, 0] < 0).sum(),
            delta(a - metrics["W"][0]),
        )
    if frozen is None:
        choice = max(metrics, key=lambda k: metrics[k][0].mean())
        print("FREEZE", choice)
        return choice
    for k, j in [
        ("crossW", "baseW"),
        ("crossUnion", "baseUnion"),
        ("crossUnion", "crossW"),
        ("baseUnion", "baseW"),
        ("onlyW", "baseW"),
        (frozen, "W"),
    ]:
        print("DELTA", k, j, *(delta(a - b) for a, b in zip(metrics[k], metrics[j])))
    for mask in [d.cnt <= 20, (d.cnt > 20) & (d.cnt <= 50), d.cnt > 50]:
        print(
            "GROUP",
            frozen,
            mask.sum(),
            delta((metrics[frozen][0] - metrics["W"][0])[mask]),
        )


if __name__ == "__main__":
    root = Path(sys.argv[1])
    train = Window(root / "early/50", 42)
    models = {key: train.fit(key) for key in ["only", "base", "cross"]}
    del train
    frozen = evaluate(Window(root / "60", 42), models)
    for seed in [42, 17, 73]:
        for win in ["70", "80"]:
            evaluate(Window(root / win, seed), models, frozen)
