"""Training rows x histogram reference, no feedback edits or t90 access."""

import re
import time
from pathlib import Path
from tempfile import TemporaryDirectory

import lightgbm as lgb
import numpy as np
from engine import loc
from prefix_tradeoff import splice
from rank_control import Window

ROOT = Path("work/dispatch")
PARAMS = {
    "objective": "lambdarank",
    "num_leaves": 15,
    "min_data_in_leaf": 200,
    "learning_rate": 0.05,
    "lambdarank_truncation_level": 13,
    "num_threads": 3,
    "seed": 42,
    "deterministic": True,
    "force_col_wise": True,
    "verbosity": -1,
}


def inputs():
    src = loc(50)
    a = np.load(src / "Tags.npy")[:, :100].copy()
    b = np.load(ROOT / "unsorted50.npy")
    swap = (np.sort(a) != np.sort(b)).any(1)
    assert swap.sum() == 1 and (a[swap] != b[swap]).sum() == 1
    a[swap] = b[swap]
    x = Window(src, 42)
    with TemporaryDirectory(dir=ROOT) as tmp:
        dest = Path(tmp) / "50"
        dest.mkdir()
        for key in (
            "ids",
            "users",
            "u",
            "m",
            "r",
            "t",
            "Signed42",
            "Half365",
            "D90",
            "labels",
        ):
            name = key + (".npz" if key == "labels" else ".npy")
            (dest / name).symlink_to((src / name).resolve())
        np.save(dest / "Tags.npy", a)
        y = Window(dest, 42)
    assert (len(x.row), len(y.row)) == (1321252, 1321253)
    np.testing.assert_array_equal(x.d.uid, y.d.uid)
    (i,) = np.flatnonzero(swap)
    idx = np.flatnonzero(y.row == i)
    new = idx[~np.isin(y.mid[idx], x.mid[x.row == i])]
    assert len(new) == 1
    keep = np.arange(len(y.row)) != new.item()
    for field in ("row", "mid", "y"):
        np.testing.assert_array_equal(getattr(x, field), getattr(y, field)[keep])
    diff = (x.features != y.features[keep]).any(1)
    assert (x.row[diff] == i).all()
    print(
        "EDIT",
        int(diff.sum()),
        "changed_cols",
        np.flatnonzero((x.features != y.features[keep]).any(0)).tolist(),
        "new_y",
        y.y[new].item(),
        "group_positives",
        x.y[x.row == i].sum(),
        "group_rows",
        len(idx) - 1,
    )
    return x, y


def fit(v, key, ref=None, **overrides):
    g = np.bincount(v.row)
    ds = lgb.Dataset(v.features, label=v.y, group=g[g > 0], reference=ref)
    cpu = time.process_time()
    t = time.perf_counter()
    model = lgb.train({**PARAMS, **overrides}, ds, num_boost_round=60)
    print(
        "FIT60",
        key,
        round(time.process_time() - cpu, 3),
        round(time.perf_counter() - t, 3),
        [ds.feature_num_bin(i) for i in range(v.features.shape[1])],
        flush=True,
    )
    return model, ds


def nodes(t, path="", out=None):
    if out is None:
        out = {}
    if "split_feature" in t:
        out[path] = (t["split_feature"], t["threshold"], t["default_left"])
        for k, ch in (("left_child", "L"), ("right_child", "R")):
            nodes(t[k], path + ch, out)
    else:
        out[path] = ("leaf", t["leaf_value"])
    return out


def compare(m1, m2):
    tr = lambda m: [nodes(t["tree_structure"]) for t in m.dump_model()["tree_info"]]
    trees = 0
    first = None
    leaf = None
    for i, (a, b) in enumerate(zip(tr(m1), tr(m2), strict=True), 1):
        if a != b and leaf is None:
            leaf = i
        diffs = [
            k
            for k in a
            if k in b and a[k] != b[k] and (a[k][0] != "leaf" or b[k][0] != "leaf")
        ]
        if diffs:
            trees += 1
            if first is None:
                k = min(diffs, key=lambda s: (len(s), s))
                first = (i, k or "root", a[k], b[k])
    return trees, leaf, first


def report(d, base, out):
    bn, _, bh = d.metrics(base)
    n, r, h = d.metrics(out)
    return [
        int((base != out).any(1).sum()),
        int((np.sort(base) != np.sort(out)).any(1).sum()),
        int((base[:, 0] != out[:, 0]).sum()),
        int(((bh > 0) & (h == 0)).sum()),
        int(((bh == 0) & (h > 0)).sum()),
        round(n.mean(), 8),
        round(r.mean(), 8),
        len(np.unique(out[out > 0])),
        int((out[:, 0] < 0).sum()),
        round((n - bn).mean(), 8),
    ]


def display(d, top, a):
    out = np.empty_like(a)
    ks = np.select([d.cnt <= 20, d.cnt <= 50], [10, 6], default=7)
    for k in (6, 7, 10):
        sel = ks == k
        out[sel] = splice(top[sel], a[sel], k)
    return out


def sampling(x, y, model):
    # Reconstruct indices with the fitted model's effective config in the same library.
    params = {
        k: int(v)
        for k, v in re.findall(
            r"\[(bin_construct_sample_cnt|data_random_seed): (\d+)\]",
            model.model_to_string(),
        )
    }
    assert len(params) == 2
    sampler = lgb.Dataset(None, params=params)
    a, b = [sampler._create_sample_indices(len(v.row)) for v in (x, y)]
    assert len(a) == len(b) == 200000

    def key(v, idx):
        return v.row[idx].astype("i8") * 2**32 + v.mid[idx]

    print(
        "SAMPLE",
        params["data_random_seed"],
        len(a),
        len(np.intersect1d(a, b)),
        len(np.intersect1d(key(x, a), key(y, b))),
    )


def train():
    x, y = inputs()
    m = {}
    m["AA"], da = fit(x, "AA")
    m["BB"], db = fit(y, "BB")
    m["repeat"], _ = fit(x, "repeat")
    m["BA"], _ = fit(y, "BA", da)
    m["AB"], _ = fit(x, "AB", db)
    for name, v in [("fullA", x), ("fullB", y)]:
        m[name], _ = fit(v, name, bin_construct_sample_cnt=2000000)
    for name, v in [("seedA", x), ("seedB", y)]:
        m[name], _ = fit(v, name, data_random_seed=173)
    for key in ("AA", "seedA"):
        sampling(x, y, m[key])
    return m


PAIRS = [
    ("AA", "repeat"),
    ("AA", "BB"),
    ("AA", "BA"),
    ("AB", "BB"),
    ("AA", "AB"),
    ("BA", "BB"),
    ("fullA", "fullB"),
    ("AA", "fullA"),
    ("seedA", "seedB"),
    ("AA", "seedA"),
]


def run():
    m = train()
    for a, b in PAIRS:
        print("TREE", a, b, *compare(m[a], m[b]))
    assert compare(m["AA"], m["repeat"]) == (0, None, None)
    for w in (70, 80):
        v = Window(loc(w), 42)
        d = v.d
        with np.load(ROOT / f"reference{w}.npz") as z:
            np.testing.assert_array_equal(z["uid"], d.uid)
            fixed = z["a"][:, :10]
            ref = z["b"]
            c = z["c"]
        all_lists = {}
        for key, model in m.items():
            scores = model.predict(v.features, num_threads=3)
            top = v.order(scores, v.masks[0])
            mixed = display(d, top[:, :10], fixed)
            if key in ("AA", "repeat"):
                np.testing.assert_array_equal(top, ref)
                np.testing.assert_array_equal(mixed, c)
            all_lists[key] = (top, mixed)
            print(
                "LEVEL",
                w,
                key,
                round(d.metrics(top)[1].mean(), 8),
                round(d.metrics(mixed)[0].mean(), 8),
            )
        for a, b in PAIRS:
            for name, x, y in zip("BC", all_lists[a], all_lists[b], strict=True):
                result = report(d, x[:, :10], y[:, :10])
                print("CHANGE", w, a, b, name, *result, flush=True)
                if name == "C" and (a, b) == ("AA", "BB"):
                    assert (
                        result[:3] == {70: [5886, 2809, 1002], 80: [5961, 2693, 897]}[w]
                    )
        del v, d


if __name__ == "__main__":
    run()
