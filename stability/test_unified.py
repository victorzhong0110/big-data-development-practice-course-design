"""Unit tests without private data. Optional full run in unified_check.py."""

import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np
import unified as u
from bridge import rank_display
from exact import request


class Tests(unittest.TestCase):
    def setUp(self):
        self.pin = {
            "edition": u.VERSION,
            "window": 70,
            "cut": u.CUT[70],
            "seed": 42,
            "default": "C",
            "optional": {"select100.so": "expected"},
            "files": {str(p): "x" for p in u.required(70)},
        }

    def test_pin(self):
        with patch("unified.digest", return_value="x"):
            u.verify(70, u.VERSION, self.pin)

    def test_unknown(self):
        for w, v in [(90, u.VERSION), (80, u.VERSION), (70, "P4"), (70, "")]:
            with self.subTest(w=w, v=v), self.assertRaises(ValueError):
                u.verify(w, v, self.pin)

    def test_mutated(self):
        with patch("unified.digest", return_value="x"):
            for k in self.pin["files"]:
                bad = {**self.pin, "files": {**self.pin["files"], k: "changed"}}
                with self.subTest(path=k), self.assertRaises(ValueError):
                    u.verify(70, u.VERSION, bad)

    def test_missing_pin(self):
        with patch("unified.digest", return_value="x"), self.assertRaises(ValueError):
            u.verify(70, u.VERSION, {**self.pin, "optional": {}})

    def test_missing_optional(self):
        with patch("unified.digest", side_effect=FileNotFoundError):
            self.assertEqual(
                u.selectors("all", "expected"),
                ("base-missing-selector", u.best, u.compact),
            )

    def test_corrupt_optional(self):
        with patch("unified.digest", return_value="bad"), self.assertRaises(ValueError):
            u.selectors("all", "expected")

    def test_mode(self):
        with self.assertRaises(ValueError):
            u.selectors("sticky", "expected")

    def test_policy(self):
        r = u.Recommendation(u.VERSION, 70, "all", (1,), (2,), (3,))
        self.assertEqual(r.movies(), (3,))
        self.assertEqual(r.movies("A"), (1,))
        self.assertEqual(r.movies("B"), (2,))
        with self.assertRaises(ValueError):
            r.movies("D")

    def test_unknown_user(self):
        wk = SimpleNamespace(
            index=SimpleNamespace(d=SimpleNamespace(uid=np.array([20, 40])))
        )
        for uid in [19, 21, 41]:
            with self.assertRaises(KeyError):
                u.Worker.recommend(wk, uid)
        for uid in [True, "20", 20.0]:
            with self.assertRaises(TypeError):
                u.Worker.recommend(wk, uid)

    def test_no_anchor_skips_primary(self):
        d = SimpleNamespace(
            seen=SimpleNamespace(indptr=np.array([0, 1])),
            eval=[0],
            m=np.array([0], "i4"),
            r=np.array([5.0]),
            t=np.array([7]),
        )
        e = SimpleNamespace(d=d, inv=np.array([-1]), cut=9)
        func = Mock(side_effect=AssertionError("unexpected selection"))
        q = request(e, 0, func, primary_picker=func)
        self.assertEqual(len(q[5]), 0)
        func.assert_not_called()

    def test_empty(self):
        empty = np.empty(0, "i4")
        e = SimpleNamespace(
            d=SimpleNamespace(ids=empty), aux=lambda q, mask: [empty] * 3
        )
        model = Mock()
        lists = rank_display(e, [empty] * 6, lambda j, z: z, model)
        self.assertEqual([len(x) for x in lists], [0] * 3)
        model.predict.assert_not_called()

    def test_quota_and_ties(self):
        e = SimpleNamespace(
            d=SimpleNamespace(ids=np.arange(1, 15)),
            aux=lambda q, mask: [np.arange(14)] * 3,
            common=lambda *args: np.ones((14, 10)),
        )
        m = Mock()
        m.predict.return_value = np.zeros(14)
        for n, k in [(1, 10), (20, 10), (21, 6), (50, 6), (51, 7)]:
            a, b, c = rank_display(
                e, [0, range(n), 0, 0, 0, np.arange(13, -1, -1)], lambda j, x: x, m
            )
            self.assertEqual(list(b), list(range(1, 15)))
            self.assertEqual(
                list(c), list(b[:k]) + [x for x in a if x not in b[:k]][: 10 - k]
            )
        m.predict.return_value = np.full(14, np.nan)
        with self.assertRaises(ValueError):
            rank_display(e, [0, [], 0, 0, 0, np.arange(14)], lambda j, x: x, m)


if __name__ == "__main__":
    unittest.main()
