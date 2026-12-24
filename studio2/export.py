"""Build a private, self-contained P4 payload from the verified P3 work directory."""

import csv
import json
import sys
from collections import Counter
from pathlib import Path

import numpy as np
from prefix_tradeoff import splice
from rank_control import Window


def build(path, model, films):
    w = Window(path, 42)
    d = w.d
    ranks = w.ranks.astype(float)
    rr = np.where(ranks <= 100, 1 / (ranks + 10), 0)
    score = rr[:, 1] + rr[:, 2] + rr[:, 3] + 4 * rr[:, 0]
    pred = model.predict(w.features, num_threads=3)
    a = w.order(score, score > 0)
    b = w.order(pred, w.masks[0])
    with np.load(path / "arms42.npz") as ref:
        np.testing.assert_array_equal(d.uid, ref["uid"])
        np.testing.assert_array_equal(a[:, :10], ref["top"][:, 21])
    prefix = np.select([d.cnt <= 20, d.cnt <= 50], [10, 6], default=7)
    c = np.empty_like(a[:, :10])
    for k in [6, 7, 10]:
        sel = prefix == k
        c[sel] = splice(b[sel, :10], a[sel, :10], k)
    pop = np.bincount(d.m)
    order = np.argsort(-pop, kind="stable")
    head = d.ids[order[: np.searchsorted(pop[order].cumsum(), len(d.m) * 0.8) + 1]]
    metrics = []
    for v in [a, b, c]:
        n, _, h = d.metrics(v)
        top = v[:, :10]
        tail = (top > 0) & ~np.isin(top, head)
        metrics.append(
            [
                round(n.mean(), 7),
                round((h / d.truth).mean(), 7),
                len(np.unique(top[top > 0])),
                int(tail.sum()),
                int((tail * d.hits(top)).sum()),
                int((top[:, 0] < 0).sum()),
            ]
        )
    expected = {
        "70": [0.1716084, 0.1768587, 0.1783278],
        "80": [0.1684252, 0.1793232, 0.1801586],
    }
    np.testing.assert_allclose([v[0] for v in metrics], expected[path.name], atol=1e-7)
    print("VERIFIED", path.name, d.n, metrics, flush=True)
    if path.name == "70":
        return metrics
    profiles = []
    users = np.bincount(w.row, minlength=d.n)
    starts = np.r_[0, users.cumsum()]
    tailset = set(d.ids) - set(head)
    used = set()
    for i, u in enumerate(d.eval):
        sl = slice(d.seen.indptr[u], d.seen.indptr[u + 1])
        liked = d.ids[d.m[sl][d.r[sl] >= 4]]
        counter = Counter(
            g for mid in liked for g in films[mid][1] if g != "(no genres listed)"
        )
        span = slice(starts[i], starts[i + 1])
        mids = w.mid[span]
        ma = {int(v): j + 1 for j, v in enumerate(a[i]) if v > 0}
        mb = {int(v): j + 1 for j, v in enumerate(b[i]) if v > 0}
        records = []
        for mid in sorted(set(list(ma)[:30] + list(mb)[:30])):
            j = starts[i] + np.searchsorted(mids, mid)
            used.add(mid)
            records.append(
                [
                    mid,
                    ma.get(mid, 0),
                    mb.get(mid, 0),
                    *w.ranks[j].tolist(),
                    round(float(pred[j]), 5),
                    int(mid in tailset),
                    int(w.y[j]),
                ]
            )
        profiles.append(
            [
                int(d.uid[i]),
                int(d.cnt[i]),
                len(liked),
                int(users[i]),
                counter.most_common(4),
                records,
                [int(x) for x in c[i] if x > 0],
            ]
        )
    return metrics, profiles, {mid: films[mid] for mid in sorted(used)}


if __name__ == "__main__":
    root, src, dest = map(Path, sys.argv[1:])
    with (src / "movies.csv").open(encoding="utf8") as f:
        films = {
            int(r["movieId"]): [r["title"], r["genres"].split("|")]
            for r in csv.DictReader(f)
        }
    model = Window(root / "early/50", 42).fit("cross")
    m70 = build(root / "70", model, films)
    m80, profiles, films = build(root / "80", model, films)
    license = (
        (src / "README.txt")
        .read_text()
        .split("Usage License")[1]
        .split("Further Information")[0]
    )
    dest.write_text(
        json.dumps(
            dict(metrics=[m70, m80], profiles=profiles, films=films, license=license),
            ensure_ascii=False,
            separators=(",", ":"),
        )
    )
