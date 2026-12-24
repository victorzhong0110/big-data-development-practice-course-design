"""Check the compact algebra and seen-item exclusion against dense EASE."""

import numpy as np
from scipy.linalg.lapack import spotrf, spotri


def test_compact():
    rng = np.random.default_rng(42)
    x = (rng.random((51, 39)) < 0.25).astype(np.float64)
    x[:, ::5] = 0
    x[0] = 0
    p = np.linalg.inv(x.T @ x + 500 * np.eye(x.shape[1]))
    b = -p / np.diag(p)
    np.fill_diagonal(b, 0)
    dense = x @ b
    pick = x.any(0)
    y = x[:, pick].astype(np.float32)
    g = np.asfortranarray(y.T @ y + 500 * np.eye(y.shape[1], dtype=np.float32))
    g, info = spotrf(g, lower=True, clean=False, overwrite_a=True)
    assert info == 0
    g, info = spotri(g, lower=True, overwrite_c=True)
    assert info == 0
    a, c = np.triu_indices(len(g), 1)
    g[a, c] = g[c, a]
    got = np.zeros_like(x)
    got[:, pick] = (y @ g.T) * (-1 / np.diag(g))
    np.testing.assert_allclose(got[x == 0], dense[x == 0], atol=1e-6)
    print("PASS compact EASE zero columns, unseen scores and empty history")


if __name__ == "__main__":
    test_compact()
