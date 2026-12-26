"""Aggregate rank differences only, over items captured in the archived A/B union."""

import base64
import gzip
import json
import sys
from pathlib import Path

import lightgbm as lgb
import numpy as np
from archive_check import archive, compare, predict
from batch_probe import KEYS
from rank_control import Window


def run(root, html):
    raw = (
        html.read_text()
        .split('<script id="data" type="application/octet-stream">', 1)[1]
        .split("</script>", 1)[0]
    )
    rows = json.loads(gzip.decompress(base64.b64decode(raw.strip(), validate=True)))[
        "profiles"
    ]
    ref = Window(root / "replay/80", 42)
    old = archive(html, {"uid": ref.d.uid})
    model = lgb.Booster(model_file=str(root / "archive-cross.txt"))
    a, b, c = predict(ref, model)
    compare("legacy", (a, b, c), old)
    changed = np.column_stack(
        [(a[:, :30] != old[0]).any(1), (b[:, :30] != old[1]).any(1)]
    )
    starts = np.r_[0, np.bincount(ref.row, minlength=ref.d.n).cumsum()]
    delta = np.zeros((len(rows), 4), int)
    missing = 0
    for i, row in enumerate(rows):
        span = slice(starts[i], starts[i + 1])
        mids = ref.mid[span]
        ids = np.array([r[0] for r in row[-2]], dtype=int)
        j = np.searchsorted(mids, ids)
        ok = np.isin(ids, mids)
        missing += int((~ok).sum())
        ranks = np.full((len(ids), 4), 101)
        ranks[ok] = ref.ranks[span][j[ok]]
        before = np.array([r[3:7] for r in row[-2]], dtype=int).reshape(-1, 4)
        delta[i] = (before != ranks).sum(0)
    print("VISIBLE", len(rows), sum(len(p[-2]) for p in rows), missing)
    for j, key in enumerate(KEYS):
        print(
            "CHANNEL",
            key,
            delta[:, j].sum(),
            int((delta[:, j] > 0).sum()),
            *((delta[:, j, None] > 0) & changed).sum(0),
        )
    print("UNEXPLAINED", *((delta.sum(1)[:, None] == 0) & changed).sum(0))


if __name__ == "__main__":
    run(Path(sys.argv[1]), Path(sys.argv[2]))
