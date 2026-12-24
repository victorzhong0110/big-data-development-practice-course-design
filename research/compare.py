"""User-paired audit. No ranking fits on validation. Counts refer to user/movie pairs."""

import sys
from pathlib import Path

import numpy as np
from common import Data


def delta(x):
    rng = np.random.default_rng(42)
    means = np.concatenate(
        [x[rng.integers(len(x), size=(100, len(x)))].mean(1) for _ in range(20)]
    )
    return " ".join(f"{v:.7f}" for v in [x.mean(), *np.quantile(means, [0.025, 0.975])])


def audit(d):
    print("WINDOW", d.d.name, flush=True)

    def load(key):
        return np.load(d.d / (key + ".npy"))

    base = load("I")
    n0, r0, _ = d.metrics(base)
    latest = "latest" in d.d.name
    keys = ["I", "D90", "D365"]
    if not latest:
        keys += ["Tags", "Implicit42", "Signed42", "BPR42", "Low42", "EASE"]
    for key in keys:
        v = load(key)
        n, r, h = d.metrics(v)
        print(
            "SINGLE",
            key,
            round(n.mean(), 7),
            round(r.mean(), 7),
            h.sum(),
            (v[:, 9] > 0).sum(),
            delta(n - n0),
            delta(r - r0),
        )
    sub = [
        ("1-5", 1, 5),
        ("6-19", 6, 19),
        ("20", 20, 20),
        ("21-50", 21, 50),
        ("51+", 51, 10**7),
        ("1-20", 1, 20),
    ]
    nd = d.metrics(load("D90"))[0]
    for name, lo, hi in sub:
        mask = (d.cnt >= lo) & (d.cnt <= hi)
        print(
            "GROUP",
            name,
            mask.sum(),
            round(n0[mask].mean(), 7),
            round(nd[mask].mean(), 7),
            delta((nd - n0)[mask]),
            int((nd[mask] > n0[mask]).sum()),
            int((nd[mask] < n0[mask]).sum()),
        )
    if latest:
        return
    active = load("Low42")[:, 0] >= 0
    print(
        "PAIRED_NEG",
        active.sum(),
        delta((d.metrics(load("Low42"))[0] - d.metrics(load("BPR42"))[0])[active]),
    )
    for ref in ["I", "D90"]:
        a = load(ref)[:, :100]
        old = d.hits(a)
        for key in keys:
            if key == ref:
                continue
            b = load(key)[:, :100]
            new = d.hits(b)
            ids = np.arange(d.n, dtype=np.int64)[:, None] * (d.y.shape[1] + 1)
            # Membership by (user,movie), not by movie across the population.
            ai = ids + a
            bi = ids + b
            ov = np.isin(bi, ai) & (b >= 0)
            unique = (new * ~ov).sum(1)
            print(
                "UNION",
                ref,
                key,
                int(unique.sum()),
                int((unique > 0).sum()),
                round(ov.sum(1).mean(), 3),
            )
            for q in (5, 10, 20):
                keep = 100 - q
                # A removed hit may be restored by B, do not count it as a gain.
                gain = (new[:, :q] * ~ov[:, :q]).sum(1)
                restored = np.isin(ai[:, keep:], bi[:, :q])
                loss = (old[:, keep:] * ~restored).sum(1)
                diff = (gain - loss) / d.truth
                out = np.column_stack([a[:, :keep], b[:, :q]])
                first = np.sort(out, axis=1)
                first[:, 1:] = np.where(np.diff(first, axis=1) == 0, -1, first[:, 1:])
                assert np.array_equal(d.hits(first).sum(1) - old.sum(1), gain - loss)
                # Fill with I up to rank 200, then leave short lists unfilled.
                tail = load(ref)[:, keep:200]
                absent = (tail >= 0) & ~np.isin(ids + tail, bi[:, :q])
                need = 100 - (first > 0).sum(1)
                fill = absent & (absent.cumsum(1) <= need[:, None])
                extra = (d.hits(tail) * fill).sum(1)
                print(
                    "BUDGET",
                    ref,
                    key,
                    q,
                    gain.sum(),
                    loss.sum(),
                    delta(diff),
                    round((diff + extra / d.truth).mean(), 7),
                    int(need.sum() - fill.sum()),
                )
    if (d.d / "EASE10k.npy").exists():
        allowed = load("limited")
        positive = d.y[:, allowed].getnnz(1)
        ok = positive > 0
        for key in ["I10k", "EASE10k"]:
            v = load(key)
            assert np.isin(v[v >= 0], allowed).all()
            n, r, h = d.metrics(v)
            disc = (1 / np.log2(np.arange(2, 12))).cumsum()
            reachable = (
                n[ok]
                * disc[d.truth[ok].clip(max=10) - 1]
                / disc[positive[ok].clip(max=10) - 1]
            )
            print(
                "LIMIT",
                key,
                ok.sum(),
                positive.sum(),
                round(n.mean(), 7),
                round(r.mean(), 7),
                round(reachable.mean(), 7),
                round((r[ok] * d.truth[ok] / positive[ok]).mean(), 7),
            )
        print(
            "LIMIT_DIFF",
            delta(d.metrics(load("EASE10k"))[0] - d.metrics(load("I10k"))[0]),
        )
    for kind in ["Implicit", "Signed", "BPR", "Low"]:
        for seed in [42, 17, 73]:
            key = kind + str(seed)
            if (d.d / (key + ".npy")).exists():
                n, r, h = d.metrics(load(key))
                print("SEED", key, round(n.mean(), 7), round(r.mean(), 7), h.sum())


if __name__ == "__main__":
    for path in sys.argv[1:]:
        audit(Data(Path(path)))
