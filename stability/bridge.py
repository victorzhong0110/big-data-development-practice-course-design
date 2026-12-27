"""Shadow integration only. Independent A/B/C policies on one shared candidate union."""

from pathlib import Path

import lightgbm as lgb
import numpy as np
from dispatch import Dispatch, features, union
from exact import Stream
from selector import Selector, bind, request


class DisplayWorker:
    """One caller at a time per instance. Share only immutable scoring indexes."""

    def __init__(self, run, root, mode):
        root = Path(root)
        self.flow = Dispatch(run, mode)
        self.flow.stream = Stream(root)
        self.flow.select = Selector(root, verify=False)
        self.flow.prepare = (
            bind(request, best=self.flow.select.primary) if mode == "all" else request
        )
        self.model = lgb.Booster(model_file=str(root / "cross.txt"))

    def lists(self, i):
        f = self.flow
        q = f.prepare(f.e, i, f.stream)
        return rank_display(f.e, q, f.pick, self.model)


def rank_display(index, q, pick, model):
    """Assemble A/B/C once, using one union for all three policies."""
    z = index.aux(q, mask=7)
    ids, r = union([q[5]] + [pick(j, x) for j, x in enumerate(z)])
    if len(ids) == 0:
        empty = index.d.ids[ids]
        return empty, empty, empty
    rr = np.where(r <= 100, 1 / (10 + r.astype(float)), 0)
    a = rr[:, 1] + rr[:, 2] + rr[:, 3] + 4 * rr[:, 0]
    x = features(index.common(q, ids, r[:, 0]), r, None)
    b = model.predict(x, num_threads=1)
    if not np.isfinite(b).all():
        raise ValueError("non-finite display scores")
    mid = index.d.ids[ids]
    fixed = mid[np.lexsort((mid, -a))[:100]]
    learned = mid[np.lexsort((mid, -b))[:100]]
    n = len(q[1])
    front = learned[: 10 if n <= 20 else 6 if n <= 50 else 7]
    tail = fixed[~np.isin(fixed, front, kind="sort")]
    return fixed, learned, np.concatenate([front, tail])[:10]
