import numpy as np
from common import Data
from compare import delta
from engine import ROOT, loc


def run(w):
    p = ROOT / str(w)
    d = Data(loc(w))
    with np.load(p / "local42.npz") as f:
        row, mid, x = f["row"], f["mid"], f["x"]
    for j, name in enumerate(["D90", "Signed42", "Tags"]):
        a = np.load(d.d / (name + ".npy"))[:, :100]
        keys = lambda i, m: (i.astype("i8") << 32) + m
        k = keys(np.arange(len(a))[:, None], a).ravel()
        o = k.argsort()
        q = keys(row, mid)
        ix = o[np.searchsorted(k[o], q).clip(max=len(k) - 1)]
        true = np.where(k[ix] == q, ix % 100 + 1, 101)
        for label, v in [
            ("local", x[:, 13 + j]),
            ("128", np.expm1(x[:, 19 + j])),
            ("1024", np.expm1(x[:, 22 + j])),
        ]:
            hit = v <= 100.0001
            pos = true <= 100
            print(
                "RANK",
                w,
                name,
                label,
                round(abs(v.clip(max=101) - true).mean(), 4),
                round(pos[hit].mean(), 5),
                round(hit[pos].mean(), 5),
            )
    for name in "base D S T DS DT ST DST raw rank z s128 s1024 globalW".split():
        with (
            np.load(p / (name + "42.npz")) as a,
            np.load(p / "full42.npz") as b,
            np.load(p / "DST42.npz") as c,
        ):
            print(
                "DIFF",
                w,
                name,
                delta(a["n"] - b["n"]),
                delta(a["r"] - b["r"]),
                delta(a["n"] - c["n"]),
            )


if __name__ == "__main__":
    for w in (70, 80):
        run(w)
