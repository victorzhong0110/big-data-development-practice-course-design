"""Evaluate the same user/film outcomes for each policy; write aggregate data only."""

import json
import sys
from pathlib import Path

import numpy as np
from common import Data
from engine import loc
from live import source
from plans import ACTIONS, OPTIONS, OUT, Plans, load, rbo
from tail import merge


def changes(a, b):
    return (a != b).any(1)


def coverage(x):
    return len(np.unique(x[x >= 0]))


def candidate_lists(w):
    with np.load(OUT / f"{w}-42.npz") as z:
        pool = dict(z)
    h = pool["ST"]

    def tail(k):
        v = np.full_like(h, -1)
        for i, (old, extra) in enumerate(zip(h, pool["ALS"])):
            ids = merge(old, extra, k)
            v[i, : len(ids)] = ids
        return v

    return {
        a: tail(source(ACTIONS[a])[1])
        if ACTIONS[a].startswith("ALS")
        else pool[ACTIONS[a]]
        for a in OPTIONS
    }


def paired(z):
    rng = np.random.default_rng(42)
    means = []
    for _ in range(20):
        ids = rng.integers(len(z), size=(100, len(z)))
        weights = np.array([np.bincount(x, minlength=len(z)) for x in ids])
        means.extend(weights @ z / len(z))
    return np.vstack([z.mean(0), np.quantile(means, [0.025, 0.975], axis=0)]).T


def random_control(d, a, b):
    # Same number of changes to each target, random users within each old action.
    # Match total changes per old action as well. No simulated latency.
    out = np.zeros((len(a), 3))
    for old in np.unique(a):
        g = a == old
        for new in np.unique(b[g]):
            rate = (b[g] == new).mean()
            if old != new:
                for j, k in enumerate(["n", "r"]):
                    out[g, j] += rate * (d[k][g, new] - d[k][g, old])
                out[g, 2] += rate * changes(d["top"][g, new], d["top"][g, old])
    return out


def evaluate(w, p):
    data = load(w)
    truth = Data(loc(w))
    candidates = candidate_lists(w)
    u = np.arange(len(data["x"]))
    chosen = {
        k: np.array(
            [
                p.pick_user(k, x, uid) if hasattr(p, "pick_user") else p.pick(k, x)
                for x, uid in zip(data["x"], truth.uid, strict=True)
            ]
        )
        for k in p.keys
    }
    old = chosen["locked"]
    result = {}
    diffs = []
    for k, a in chosen.items():
        head = data["top"][u, a]
        n, r = data["n"][u, a], data["r"][u, a]
        v = np.full((len(a), 100), -1, "i4")
        for key in np.unique(a):
            v[a == key] = candidates[key][a == key]
        np.testing.assert_array_equal(v[:, :10], head)
        n2, r2, _ = truth.metrics(v)
        np.testing.assert_allclose(n, n2)
        np.testing.assert_allclose(r, r2)
        if k == "locked":
            ref = head
            rn = n
            rr = r
            rv = v
        dn, dr = n - rn, r - rr
        ch = changes(head, ref)
        moved = a != old
        assert not (ch & ~moved).any()
        neg = (rn > 0) & (n == 0)
        pos = (rn == 0) & (n > 0)

        def set_change(z, t):
            return changes(np.sort(z, axis=1), np.sort(t, axis=1))

        same_count = random_control(data, old, a)
        diffs.extend([dn, dr, dn - same_count[:, 0], dr - same_count[:, 1]])

        def count(z):
            return int(z.sum())

        rec = dict(
            window=w,
            name=k,
            users=len(a),
            switch=count(moved),
            changed10=count(ch),
            negative=count(neg),
            coverage=coverage(head),
            base_coverage=coverage(ref),
            empty=count(head[:, 0] < 0),
            base_empty=count(ref[:, 0] < 0),
        )
        result[k] = rec
        print(
            "OUTCOME",
            w,
            k,
            *np.round([n.mean(), r.mean()], 8),
            count(moved),
            count(ch),
            count(set_change(head, ref)),
            count(head[:, 0] != ref[:, 0]),
            count(set_change(v, rv)),
            round(rbo(ref, head).mean(), 7),
            count(neg),
            count(pos),
            count(dn < 0),
            count(dn > 0),
            count(dn <= -0.1),
            round(same_count[:, 2].mean(), 7),
            flush=True,
        )
        for ix in range(3):
            g = np.digitize(data["x"][:, 0], [21, 51]) == ix
            print(
                "GROUP",
                w,
                k,
                ix,
                count(g),
                count(moved & g),
                count(ch & g),
                count(neg & g),
                count(pos & g),
                *np.round([dn[g].mean(), dr[g].mean()], 7),
            )
        for o, j in sorted(set(zip(old[moved], a[moved]))):
            g = (old == o) & (a == j)
            print(
                "MOVE",
                w,
                k,
                ACTIONS[o],
                ACTIONS[j],
                count(g),
                count(ch & g),
                count(neg & g),
                count(pos & g),
                *np.round([dn[g].mean(), dr[g].mean()], 7),
            )
    stats = paired(np.column_stack(diffs)).reshape(-1, 4, 3)
    for rec, v in zip(result.values(), stats):
        rec.update(ndcg=v[0].tolist(), recall=v[1].tolist())
        print("PAIR", w, rec["name"], *np.round(v.ravel(), 8))
    return result


def run(folder):
    p = Plans(True)
    rows = []
    timing = {}
    for line in (folder / "timing.log").read_text().splitlines():
        x = line.split()
        if x and x[0] == "TIME":
            timing[int(x[1]), x[2]] = list(map(float, x[5:]))
    for w in (70, 80):
        if w == 80:
            p.forward(True)
        for k, r in evaluate(w, p).items():
            t = timing[w, k]
            r.update(cpu=t[5:], p95_ratio=t[4] / timing[w, "locked"][4])
            rows.append(r)
    (folder / "gate.json").write_text(
        json.dumps(rows, indent=2, allow_nan=False) + "\n"
    )


if __name__ == "__main__":
    run(Path(sys.argv[1]))
