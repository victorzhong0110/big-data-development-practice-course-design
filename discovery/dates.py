"""Derive private day stamps for the two evaluation windows only. No input to policies."""

import os
from pathlib import Path

import numpy as np
from content import CUT, END
from pyarrow import csv


def run():
    src = Path(os.environ["ML32"]) / "ratings.csv"
    labels = {}
    for w in (70, 80):
        with np.load(Path("work") / str(w) / "labels.npz") as f:
            labels[w] = f["uid"], f["mid"]
    pieces = {w: [] for w in labels}
    for block in csv.open_csv(src, read_options=csv.ReadOptions(block_size=1 << 23)):
        t = block.column(3).to_numpy()
        keep = (t >= CUT[70]) & (t < END[80])
        if not keep.any():
            continue
        u, m, r, t = [block.column(i).to_numpy()[keep] for i in range(4)]
        for w, (uid, _) in labels.items():
            mask = (t >= CUT[w]) & (t < END[w]) & (r >= 4)
            if mask.any():
                idx = np.flatnonzero(mask)
                idx = idx[np.isin(u[idx], uid)]
                pieces[w].append(np.stack([u[idx], m[idx], t[idx] // 86400]))
    for w, (uid, mid) in labels.items():
        u, m, days = np.concatenate(pieces[w], axis=1)
        np.testing.assert_array_equal(u, uid)
        np.testing.assert_array_equal(m, mid)
        np.save(Path("work/dispatch") / f"days{w}.npy", days)
        print("ALIGNED", w, len(days))


if __name__ == "__main__":
    run()
