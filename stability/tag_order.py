"""Paired t50 tag replay. Same weights, change CSR traversal only."""

import sys
from pathlib import Path

import numpy as np
from engine import Engine, loc
from pools import compact
from sklearn.preprocessing import normalize


def run(root):
    e = Engine(50)
    d = e.d
    x = d.seen.astype("f4")
    x.data[:] = d.r >= 4
    x.eliminate_zeros()
    source = normalize(x[d.eval] @ e.tag)
    ordered = source.copy()
    ordered.sort_indices()
    for key in ("data", "indices", "indptr"):
        np.testing.assert_array_equal(getattr(ordered, key), getattr(e.prof, key))
    print("PROFILE", d.n, source.has_sorted_indices, ordered.has_sorted_indices)
    live = np.load(loc(50) / "Tags.npy")[:, :100]
    scores = []
    for p in (source, ordered):
        out = np.full_like(live, -1)
        for s in range(0, d.n, 64):
            z = (p[s : s + 64] @ e.post).toarray()
            z[d.q[s : s + 64].nonzero()] = 0
            for j, row in enumerate(z, s):
                row[row <= 0] = -np.inf
                ids = compact(row)
                out[j, : len(ids)] = d.ids[ids]
        scores.append(out)
    for k, (a, b) in enumerate(
        [(scores[0], scores[1]), (scores[1], live), (scores[0], live)]
    ):
        changed = (a != b).any(1)
        membership = (np.sort(a) != np.sort(b)).any(1)
        print(
            "ORDER", k, int((a != b).sum()), int(changed.sum()), int(membership.sum())
        )
    # Save private variant only for the controlled training substitution.
    np.save(root / "unsorted50.npy", scores[0])


if __name__ == "__main__":
    run(Path(sys.argv[1]))
