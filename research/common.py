import numpy as np
from scipy.sparse import csr_matrix


class Data:
    def __init__(self, d):
        self.d = d
        self.users, self.ids, self.u, self.m, self.r, self.t = [
            np.load(d / (s + ".npy"), mmap_mode="r")
            for s in ("users", "ids", "u", "m", "r", "t")
        ]
        labels = np.load(d / "labels.npz")
        self.uid = np.unique(labels["uid"])
        self.eval = np.searchsorted(self.users, self.uid)
        self.n = len(self.uid)
        self.y = csr_matrix(
            (
                np.ones(len(labels["mid"]), np.int8),
                (np.searchsorted(self.uid, labels["uid"]), labels["mid"]),
            ),
            shape=(self.n, int(max(self.ids.max(), labels["mid"].max())) + 1),
        )
        self.truth = self.y.getnnz(1)
        self.seen = csr_matrix(
            (
                np.ones(len(self.u), np.int8),
                self.m,
                np.r_[0, np.bincount(self.u).cumsum()],
            ),
            shape=(len(self.users), len(self.ids)),
        )
        self.q = self.seen[self.eval]
        self.cnt = self.q.getnnz(1)

    def save(self, key, local):
        assert local.shape == (self.n, 200)
        row, col = np.where(local >= 0)
        assert not np.asarray(self.q[row, local[row, col]]).any()
        assert not (
            (np.diff(np.sort(local), axis=1) == 0) & (np.sort(local)[:, 1:] >= 0)
        ).any()
        ids = np.where(local >= 0, self.ids[local], -1)
        np.save(self.d / (key + ".npy"), ids)
        n, rc, h = self.metrics(ids)
        print(
            self.d.name,
            key,
            "ndcg10 %.8f recall100 %.8f hits10 %d" % (n.mean(), rc.mean(), h.sum()),
            flush=True,
        )
        if key == "I" and self.d.name in ("70", "80"):
            assert (
                abs(n.mean() - {"70": 0.1186231, "80": 0.1174904}[self.d.name]) < 1e-7
            )

    def hits(self, ids):
        return np.asarray(
            self.y[np.repeat(np.arange(self.n), ids.shape[1]), ids.clip(0).ravel()]
        ).reshape(ids.shape) * (ids >= 0)

    def metrics(self, ids):
        disc = 1 / np.log2(np.arange(2, 12))
        h = self.hits(ids[:, :100])
        return (
            h[:, :10] @ disc / disc.cumsum()[self.truth.clip(max=10) - 1],
            h.sum(1) / self.truth,
            h[:, :10].sum(1),
        )

    def factors(self, key, a, b, valid=None):
        result = np.full((self.n, 200), -1, np.int32)
        for lo in range(0, self.n, 128):
            hi = min(lo + 128, self.n)
            z = a[lo:hi] @ b.T
            assert np.isfinite(z).all()
            if valid is not None:
                z[:, ~valid] = -np.inf
            z[self.q[lo:hi].nonzero()] = -np.inf
            for i, row in enumerate(z, lo):
                if not np.any(a[i]):
                    continue
                top = np.argpartition(-row, 199)[:200]
                edge = row[top].min()
                top = np.flatnonzero((row >= edge) & np.isfinite(row))
                top = top[np.argsort(-row[top], kind="stable")[:200]]
                result[i, : len(top)] = top
        self.save(key, result)
