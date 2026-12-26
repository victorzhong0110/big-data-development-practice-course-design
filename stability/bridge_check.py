"""Check live display lists against current batch output, including empty and tied lists."""

import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier

import numpy as np
from bridge import DisplayWorker
from dispatch import MODES, freeze
from selector import Run, equal


def check(w, root):
    v = Run(w, root)
    arrays = freeze(v.raw.e)
    d = v.raw.e.d
    with np.load(root / f"reference{w}.npz") as z:
        equal(d.uid, z["uid"])
        ref = [z[k] for k in "abc"]
    order = np.random.default_rng(702).permutation(d.n)
    start = Barrier(4)

    def worker(slot):
        # No shared booster or mutable selector between callers.
        group = [DisplayWorker(v, root, m) for m in MODES]
        count = 0
        start.wait(timeout=60)
        for j, i in enumerate(order[slot::4]):
            # Rotate implementations inside each slot. The same native thread
            # sees changing histories, modes and empty recommendation lists.
            for k in range(4):
                f = group[(slot + j + k) % 4]
                got = f.lists(i)
                for x, y in zip(got, ref, strict=True):
                    equal(x, y[i, y[i] > 0])
                count += 1
        return count

    with ThreadPoolExecutor(4) as ex:
        n = sum(ex.map(worker, range(4)))
    if n != d.n * len(MODES) or any(x.flags.writeable for x in arrays):
        raise AssertionError("coverage or sharing failure")
    print("BRIDGE", w, d.n, n, len(arrays), flush=True)


if __name__ == "__main__":
    for w in (70, 80):
        check(w, Path(sys.argv[1]))
