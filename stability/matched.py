"""Conditional diagnostic only. Match the realized count in the partially filled group."""

import numpy as np
from fraction import Data, Fraction, bucket, load, loc, locked, node


def run(w):
    p = Fraction(w)
    d = load(w)
    uid = Data(loc(w)).uid
    assert len(uid) == len(d["x"]) == len(set(uid))
    for key in ("target", "sticky"):
        for x, u in zip(d["x"], uid, strict=True):
            out = p.pick_user(key, x, u)
            assert out == p.pick_user(key, x, u)
            assert out in (locked(x), p.pick("free_margin", x))
            if p.part is None:
                assert out == p.pick("budget", x)
    if p.part is None:
        print("NO_PART", w)
        return
    j, o = p.part
    a = p.r[j]
    ix = np.array(
        [i for i, x in enumerate(d["x"]) if (node(p.t, x), locked(x)) == p.part]
    )
    delta = np.column_stack(
        [d[k][ix, a] - d[k][ix, o] for k in ["n", "r"]]
        + [((d["n"][ix, a] == 0) & (d["n"][ix, o] > 0)).astype(float)]
    )
    rng = np.random.default_rng(74)
    for key in ("sticky", "target"):
        mask = np.array([p.pick_user(key, d["x"][i], uid[i]) == a for i in ix])
        n = mask.sum()
        if key == "sticky":
            assert n == sum(bucket(uid[i], 42) < int(p.rate * (1 << 64)) for i in ix)
        observed = delta[mask].sum(0)
        expected = delta.sum(0) * n / len(ix)
        draws = np.array(
            [delta[rng.choice(len(ix), n, replace=False)].sum(0) for _ in range(10000)]
        )
        scale = np.array([len(uid), len(uid), 1])
        stats = (
            np.vstack(
                (
                    observed,
                    expected,
                    observed - expected,
                    np.quantile(draws, [0.025, 0.975], axis=0),
                )
            )
            / scale
        )
        print("MATCH", w, key, len(ix), n, *np.round(stats.T.ravel(), 8))


if __name__ == "__main__":
    for w in (70, 80):
        run(w)
