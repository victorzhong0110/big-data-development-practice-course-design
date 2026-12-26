"""Read the archived offline payload as data, never run its scripts."""

import base64
import gzip
import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from batch_probe import rebuild
from engine import loc
from prefix_tradeoff import splice
from rank_control import Window


def archive(html, refs):
    data = (
        html.read_text()
        .split('<script id="data" type="application/octet-stream">', 1)[1]
        .split("</script>", 1)[0]
    )
    profiles = json.loads(
        gzip.decompress(base64.b64decode(data.strip(), validate=True))
    )["profiles"]
    out = [np.full((len(profiles), n), -1, "i4") for n in (30, 30, 10)]
    np.testing.assert_array_equal([p[0] for p in profiles], refs["uid"])
    for i, p in enumerate(profiles):
        for row in p[-2]:
            for j in range(2):
                rank = row[j + 1]
                if 1 <= rank <= 30:
                    if out[j][i, rank - 1] != -1:
                        raise ValueError("duplicate rank")
                    out[j][i, rank - 1] = row[0]
        out[2][i, : len(p[-1])] = p[-1]
    return out


def compare(label, actual, old):
    for key, z, ref in zip("ABC", actual, old, strict=True):
        for k in sorted({10, ref.shape[1]}):
            a, b = z[:, :k], ref[:, :k]
            print(
                "ARCHIVE",
                label,
                key,
                k,
                len(b),
                int((a != b).any(1).sum()),
                int((np.sort(a) != np.sort(b)).any(1).sum()),
                int((a[:, 0] != b[:, 0]).sum()),
                flush=True,
            )


def predict(v, model):
    d = v.d
    r = v.ranks.astype(float)
    rr = np.where(r <= 100, 1 / (r + 10), 0)
    s = rr[:, 1] + rr[:, 2] + rr[:, 3] + 4 * rr[:, 0]
    a = v.order(s, s > 0)
    b = v.order(model.predict(v.features, num_threads=1), v.masks[0])
    c = np.empty_like(a[:, :10])
    k = np.select([d.cnt <= 20, d.cnt <= 50], [10, 6], default=7)
    for j in (6, 7, 10):
        ix = k == j
        c[ix] = splice(b[ix, :10], a[ix, :10], j)
    return a, b, c


def run(root, html, tmp):
    with np.load(root / "reference80.npz") as refs:
        old = archive(html, refs)
        compare("current", [refs[k] for k in "abc"], old)
    path = tmp / "50"
    path.mkdir()
    for k in (
        "ids.npy",
        "users.npy",
        "u.npy",
        "m.npy",
        "r.npy",
        "t.npy",
        "labels.npz",
        "Signed42.npy",
        "D90.npy",
        "Half365.npy",
    ):
        (path / k).symlink_to((loc(50) / k).resolve())
    np.save(path / "Tags.npy", np.load(root / "unsorted50.npy"))
    m = Window(path, 42).fit("cross")
    m.save_model(str(root / "archive-cross.txt"))
    v = Window(loc(80), 42)
    compare("restored_train", predict(v, m), old)
    del v
    rebuild(80, tmp / "80")
    v = Window(tmp / "80", 42)
    compare("restored_both", predict(v, m), old)


if __name__ == "__main__":
    with TemporaryDirectory(dir=sys.argv[1]) as t:
        run(Path(sys.argv[1]), Path(sys.argv[2]), Path(t))
