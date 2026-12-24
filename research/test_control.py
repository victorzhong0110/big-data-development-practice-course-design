"""Small checks independent of MovieLens or previously fitted models."""

from types import SimpleNamespace

import numpy as np
from rank_control import Window


def test_lists():
    win = Window.__new__(Window)
    win.d = SimpleNamespace(n=4)
    win.row = np.array([0, 0, 0, 2, 3, 3])
    win.mid = np.array([11, 12, 13, 8, 4, 5])
    win.w = np.full((4, 100), -1, dtype="i4")
    win.w[0, :2] = [12, 11]
    win.w[3, :2] = [5, 4]
    win.ranks = np.array([[2], [1], [101], [101], [2], [1]])
    win.inside = win.ranks[:, 0] <= 100
    win.masks = [np.ones(6, dtype=bool), win.inside]
    win.features = np.zeros((6, 14))
    fake = SimpleNamespace(
        num_feature=lambda: 14,
        predict=lambda *args, **kw: np.array([2.0, 2.0, 4.0, 1.0, 3.0, 0.0]),
    )
    out = win.replay({"cross": fake})
    np.testing.assert_array_equal(
        out["crossUnion"][:, :3], [[13, 11, 12], [-1, -1, -1], [8, -1, -1], [4, 5, -1]]
    )
    np.testing.assert_array_equal(
        out["protect"][:, :2], [[11, 12], [-1, -1], [-1, -1], [4, 5]]
    )
    print("PASS tie order, empty user, candidate-only user, top-ten preservation")


if __name__ == "__main__":
    test_lists()
