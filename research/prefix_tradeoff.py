"""Explore display-only alternatives. Prefix from learned rank, remainder from fixed fusion."""

import sys
from pathlib import Path

import numpy as np
from compare import delta
from rank_control import Window


def splice(learned, fixed, k):
    prefix = learned[:, :k]
    # Both lists use the same union. Ten fixed items suffice to fill ten positions.
    keep = (fixed > 0) & ~(fixed[:, :, None] == prefix[:, None, :]).any(2)
    out = np.full_like(fixed, -1)
    out[:, :k] = prefix
    row, col = np.where(keep & (keep.cumsum(1) <= 10 - k))
    out[row, k + keep.cumsum(1)[row, col] - 1] = fixed[row, col]
    assert np.array_equal((out > 0).sum(1), (fixed > 0).sum(1))
    s = np.sort(out, axis=1)
    assert not ((s[:, 1:] > 0) & (s[:, 1:] == s[:, :-1])).any()
    return out


def replay(path, seed, model, kstar=None):
    win = Window(path, seed)
    d = win.d
    score = model.predict(win.features, num_threads=3)
    top = win.order(score, win.masks[0])[:, :10]
    with np.load(path / f"arms{seed}.npz") as f:
        np.testing.assert_array_equal(f["uid"], d.uid)
        assert f["names"][21] == "W4DST"
        fixed = f["top"][:, 21]
    np.testing.assert_array_equal(splice(top, fixed, 0), fixed)
    np.testing.assert_array_equal(splice(top, fixed, 10), top)
    ref = d.metrics(top)[0]
    baseline = d.metrics(fixed)[0]
    print("DISPLAY", path.name, seed)
    options = []
    groups = [d.cnt <= 20, (d.cnt > 20) & (d.cnt <= 50), d.cnt > 50]
    feasible = [[], [], []]
    lists = {}
    for k in range(11) if kstar is None else sorted({0, *kstar, 10}):
        out = splice(top, fixed, k)
        n, _, h = d.metrics(out)
        diff = n - ref
        bounds = [
            float(delta(diff[m]).split()[1])
            for m in [d.cnt <= 20, (d.cnt > 20) & (d.cnt <= 50), d.cnt > 50]
        ]
        cov = len(np.unique(out[out > 0]))
        print(
            "PREFIX",
            k,
            round(n.mean(), 7),
            round((h / d.truth).mean(), 7),
            cov,
            delta(diff),
            bounds,
            delta(n - baseline),
        )
        lists[k] = out
        for i, low in enumerate(bounds):
            if low >= -0.005:
                feasible[i].append(k)
        if min(bounds) >= -0.005:
            options.append((cov, k))
    if kstar is None:
        return [max(options)[1]] + [min(v) for v in feasible]
    chosen = np.select(groups, kstar[1:], default=-1)
    assert np.all(chosen >= 0)
    shuffled = np.random.default_rng(42).permutation(chosen)
    routed = np.empty_like(top)
    control = np.empty_like(top)
    mix = np.zeros(d.n)
    for k in np.unique(chosen):
        routed[chosen == k] = lists[k][chosen == k]
        control[shuffled == k] = lists[k][shuffled == k]
        mix += (chosen == k).mean() * d.metrics(lists[k])[0]
    n, _, h = d.metrics(routed)
    print(
        "SEG_PREFIX",
        path.name,
        seed,
        round(n.mean(), 7),
        round((h / d.truth).mean(), 7),
        len(np.unique(routed[routed > 0])),
        "vsLearned",
        delta(n - ref),
        "vsFixed",
        delta(n - baseline),
        "vsShuffle",
        delta(n - d.metrics(control)[0]),
        "vsMix",
        delta(n - mix),
    )
    for m in groups:
        print("SEG_CHECK", m.sum(), delta((n - ref)[m]))


if __name__ == "__main__":
    root = Path(sys.argv[1])
    model = Window(root / "early/50", 42).fit("cross")
    k = replay(root / "60", 42, model)
    print("PREFIX_LOCK", k)
    for seed in [42, 17, 73]:
        for win in ["70", "80"]:
            replay(root / win, seed, model, k)
