"""Replay the original training disturbance without shifting any viewer's history."""

import os
from pathlib import Path

import numpy as np
from content import interests, load_catalogue
from evaluation import ci
from mechanism import ROOT, Window, display, fit, inputs, loc
from tail_policy import choose, prepare


def train():
    a, b = inputs()
    m = {}
    m["AA"], da = fit(a, "AA")
    m["BB"], db = fit(b, "BB")
    m["BA"], _ = fit(b, "BA", da)
    m["AB"], _ = fit(a, "AB", db)
    m["fullA"], _ = fit(a, "fullA", bin_construct_sample_cnt=2000000)
    m["fullB"], _ = fit(b, "fullB", bin_construct_sample_cnt=2000000)
    return m


def render(c, b, profiles, code):
    new = np.full(len(c), -1, "i4")
    out = c.copy()
    for i, p in enumerate(profiles):
        pool = prepare(c[i], b[i], p, code)
        if len(pool.original) and len(pool.linked):
            ids = choose(pool, "linked", 1, code, None)
            new[i] = ids[-1]
            out[i, : len(ids)] = ids
    return new, out


def set_delta(a, b):
    return np.any(np.sort(a) != np.sort(b), axis=1)


def run(w, models):
    v = Window(loc(w), 42)
    d = v.d
    cat = load_catalogue(Path(os.environ["ML32"]))
    with np.load(ROOT / f"reference{w}.npz") as z:
        np.testing.assert_array_equal(z["uid"], d.uid)
        fixed = z["a"][:, :10]
        reference = z["b"], z["c"]
    profiles = []
    for u in d.eval:
        sl = slice(*d.seen.indptr[u : u + 2])
        profiles.append(interests(cat, d.ids[d.m[sl][d.r[sl] >= 4]]))
    known = np.array([p.known for p in profiles], "u4")
    arms = {}
    for name, model in models.items():
        b = v.order(model.predict(v.features, num_threads=3), v.masks[0])
        c = display(d, b[:, :10], fixed)
        if name == "AA":
            np.testing.assert_array_equal(b, reference[0])
            np.testing.assert_array_equal(c, reference[1])
        choice, out = render(c, b, profiles, cat.code)
        discovery = (
            (d.hits(out) > 0)
            & ((cat.code[out] & ~known[:, None]) > 0)
            & (known[:, None] > 0)
        ).any(1)
        n, r, h = d.metrics(out)
        print(
            "ARM",
            w,
            name,
            int((choice > 0).sum()),
            int(discovery.sum()),
            round(n.mean(), 8),
            round(r.mean(), 8),
            round(d.metrics(b)[1].mean(), 8),
            len(np.unique(out[out > 0])),
            flush=True,
        )
        arms[name] = (b, c, choice, out, discovery, n, h)
    for left, right in [
        ("AA", "BB"),
        ("AA", "BA"),
        ("AB", "BB"),
        ("fullA", "fullB"),
        ("AA", "fullA"),
    ]:
        b, c, p, o, f, n, h = arms[left]
        bb, cc, pp, oo, ff, nn, hh = arms[right]
        base = set_delta(c, cc)
        preview = set_delta(o, oo)
        changed = p != pp
        stable_order = (c == cc).all(1)
        if (left, right) == ("AA", "BB"):
            assert base.sum() == {70: 2809, 80: 2693}[w]
        # Cross the new ranking with the old display, and vice versa.
        by_rank = render(c, bb, profiles, cat.code)[0] != p
        by_display = render(cc, b, profiles, cat.code)[0] != p
        assert np.all(~changed | base | by_rank)
        print(
            "DRIFT",
            w,
            left,
            right,
            int(base.sum()),
            int(preview.sum()),
            int((~base & preview).sum()),
            int((base & ~preview).sum()),
            int(changed.sum()),
            int(((p > 0) != (pp > 0)).sum()),
            int((changed & stable_order).sum()),
            int((changed & ~base).sum()),
            int(by_rank.sum()),
            int(by_display.sum()),
            int((f & ~ff).sum()),
            int((ff & ~f).sum()),
            int(((h > 0) & (hh == 0)).sum()),
            int(((hh > 0) & (h == 0)).sum()),
            *ci(nn - n),
            flush=True,
        )


if __name__ == "__main__":
    models = train()
    for w in (70, 80):
        run(w, models)
