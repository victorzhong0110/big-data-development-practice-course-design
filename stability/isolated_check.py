"""Live smoke test with the optional accelerator removed via a file-not-found simulation."""

from unittest.mock import patch

import numpy as np
from unified import STORE, VERSION, Worker, digest, open_index


def missing(path):
    if path == STORE / "select100.so":
        raise FileNotFoundError
    return digest(path)


def run(w):
    with np.load(STORE / f"reference{w}.npz") as z:
        expected = z["c"][:128]
    with patch(
        "common.Data.__init__", side_effect=AssertionError("runtime data loader")
    ):
        e = open_index(w, VERSION)
        with patch("unified.digest", side_effect=missing):
            worker = Worker(e, "all")
            assert worker.mode == "base-missing-selector"
            for result, ref in zip(worker.batch(e.d.uid[:128]), expected, strict=True):
                assert result.movies() == tuple(ref[ref > 0])
    print("ISOLATION", w, 128, worker.mode)


if __name__ == "__main__":
    for w in (70, 80):
        run(w)
