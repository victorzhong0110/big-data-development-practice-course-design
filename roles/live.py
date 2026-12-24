"""All model paths start at the same request. No unselected retrieval at inference."""

import time

import lightgbm as lgb
import numpy as np
from pools import (
    MASK,
    OUT,
    ROOT,
    Engine,
    columns,
    compact,
    features,
    tag_scores,
    union,
)
from tail import merge

SLOTS = [5, 10, 15, 25, 40]
ACTIONS = [
    "ST",
    *[f"{source}{k}" for source in ["ALS", "D90_", "Tags"] for k in SLOTS],
    *MASK,
    *["P" + s for s in MASK],
]


def source(a):
    for key in ["ALS", "D90", "Tags"]:
        if a.startswith(key):
            return key, int(a[len(key) :].strip("_"))
    return a, 0


def protect(head, second):
    if len(head) == 0:
        return second
    return np.r_[head[:10], second[~np.isin(second, head[:10], kind="sort")]][:100]


class Live:
    def __init__(self, w):
        self.e = Engine(w)
        self.models = {
            k: lgb.Booster(model_file=str(p / (k + ".txt")))
            for k, p in [
                ("ST", ROOT),
                ("DST", ROOT),
                ("full", ROOT),
                ("D", OUT),
                ("S", OUT),
                ("DS", OUT),
            ]
        }
        self.cols = {k: columns(k) for k in ("ST", "DST")}

    def rank(self, key, ids, x):
        if not len(ids):
            return ids
        pred = self.models[key].predict(x, num_threads=1)
        return ids[np.lexsort((ids, -pred))[:100]]

    def local(self, q, key="ST"):
        ids, x, _ = self.e.local(q, mask=6 if key == "ST" else 7)
        return self.rank(key, ids, np.ascontiguousarray(x[:, self.cols[key]]))

    def expand(self, q, key):
        mask = MASK[key]
        v = self.e.aux(q, mask=mask)
        ids, r = union(
            [q[5]] + [compact(z) for j, z in enumerate(v) if mask & (1 << j)]
        )
        x = self.e.common(q, ids, r[:, 0])
        t = None if key == "B" else tag_scores(self.e, q[0], ids)
        return self.rank("full" if key == "B" else key, ids, features(x, r, t))

    def act(self, q, a, after=None):
        if a == "old":
            return self.rank("full", *self.e.full(q))
        if a in ("ST", "DST"):
            return self.local(q, a)
        if a in MASK:
            return self.expand(q, a)
        h = self.local(q)
        if a.startswith("P"):
            return protect(h, self.expand(q, a[1:]))
        src, k = source(a)
        j = ["D90", "ALS", "Tags"].index(src)
        extra = compact(self.e.aux(q, mask=1 << j)[j])
        if after is not None:
            k = after(h, extra)
        return merge(h, extra, k)


def calibrate():
    live = Live(60)
    rng = np.random.default_rng(341)
    arms = ["ST", "ALS25", "D90_25", "Tags25", *MASK, *["P" + s for s in MASK]]
    stats = {k: [] for k in arms}
    for i in rng.choice(live.e.d.n, 192, replace=False):
        q = live.e.request(i)
        for k in rng.permutation(arms).tolist():
            t = time.thread_time_ns()
            live.act(q, k)
            stats[k].append((time.thread_time_ns() - t) / 1e6)
    for k, v in stats.items():
        print("COST", k, round(np.mean(v), 5), round(np.median(v), 5))
    np.savez(OUT / "cost.npz", **{k: np.mean(v) for k, v in stats.items()})


if __name__ == "__main__":
    calibrate()
