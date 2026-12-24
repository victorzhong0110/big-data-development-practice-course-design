"""Paired bootstrap with shared user resamples for all policies."""

import sys

import numpy as np
from gate import read
from policy import ACTIONS, Policy, load

KEYS = "split75 guard75 split guard mix binary quota lateOnly restricted history joint late recall free mid cheap".split()


def audit(p, w, s):
    data = load(w, s)
    x, n, r, top, ov = [data[k] for k in ("x", "n", "r", "top", "ov")]
    m = len(n)
    users = np.arange(m)
    idx = ACTIONS.index
    rng = np.random.default_rng(42)
    diff = {}
    for key in [*ACTIONS, *KEYS, "oldGate"]:
        if key == "oldGate":
            mask = (p.g.batch(x) >= p.g.cut[50]) | (x[:, 5] == 0)
            a = read(w, "DST", s)
            nn, rr, tt = [
                np.where(mask[:, None] if k == "top" else mask, v[:, idx("B")], a[k])
                for v, k in [(n, "n"), (r, "r"), (top, "top")]
            ]
        else:
            chosen = (
                np.repeat(idx(key), m)
                if key in ACTIONS
                else np.array([idx(p.choose(key, u, v)) for u, v in zip(x, ov)])
            )
            nn, rr, tt = [v[users, chosen] for v in [n, r, top]]
            freq = np.bincount(chosen, minlength=len(ACTIONS))
            if key not in ACTIONS:
                print(
                    "CHOICE",
                    w,
                    s,
                    key,
                    *[f"{a}={c}" for a, c in zip(ACTIONS, freq) if c],
                )
                diff[key, "shuffle"] = np.c_[nn - n @ (freq / m), rr - r @ (freq / m)]
        print(
            "RESULT",
            w,
            s,
            key,
            round(nn.mean(), 7),
            round(rr.mean(), 7),
            len(np.unique(tt[tt > 0])),
            sum(tt[:, 0] < 0),
        )
        if key in [
            "split75",
            "guard75",
            "split",
            "guard",
            "joint",
            "late",
            "history",
            "recall",
            "mix",
            "mid",
            "cheap",
            "PS",
            "PB",
            "quota",
            "lateOnly",
            "S",
            "DS",
            "PDS",
            "binary",
            "restricted",
            "free",
            "oldGate",
        ]:
            for base in ("B", "ALS25", "PS"):
                diff[key, base] = np.c_[nn - n[:, idx(base)], rr - r[:, idx(base)]]
        if key in ("joint", "late", "history", "recall", "cheap", "mix") and s == 42:
            for j in range(3):
                u = np.digitize(x[:, 0], [21, 51]) == j
                print(
                    "GROUP",
                    w,
                    key,
                    j,
                    u.sum(),
                    *np.round(diff[key, "B"][u].mean(0), 7),
                    *[f"{a}={c}" for a, c in zip(ACTIONS, np.bincount(chosen[u])) if c],
                )
    mat = np.column_stack(list(diff.values()))
    means = []
    for _ in range(20):
        counts = np.array(
            [np.bincount(z, minlength=m) for z in rng.integers(m, size=(100, m))]
        )
        means.append(counts @ mat / m)
    ci = np.vstack([mat.mean(0), np.quantile(np.vstack(means), [0.025, 0.975], axis=0)])
    for (key, base), values in zip(diff, ci.T.reshape(-1, 6)):
        print("DELTA", w, s, key, base, *np.round(values, 7))


if __name__ == "__main__":
    p = Policy()
    for arg in sys.argv[1:]:
        audit(p, *map(int, arg.split(":")))
