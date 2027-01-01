"""Paired, within-window descriptive bootstrap for a private development build."""
import numpy as np
from common import Data
from engine import loc

for w in (70, 80):
    d = Data(loc(w))
    with np.load(f"work/dispatch/reference{w}.npz", allow_pickle=False) as z:
        np.testing.assert_array_equal(d.uid, z["uid"])
        vals = {k: np.asarray(d.metrics(z[k][:, :10])[:2]).T for k in "abc"}
    rng = np.random.default_rng(429 + w)
    delta = np.column_stack([vals["c"] - vals[k] for k in "ab"])
    samples = np.concatenate([
        delta[rng.integers(len(delta), size=(50, len(delta)))].mean(axis=1)
        for _ in range(100)
    ])
    print("window", w, "C-A NDCG Recall, C-B NDCG Recall")
    print(np.vstack([delta.mean(axis=0), np.quantile(samples, [.025, .975], axis=0)]))
