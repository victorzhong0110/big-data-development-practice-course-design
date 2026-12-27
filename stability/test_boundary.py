"""Audit aggregate counts without training artifacts."""

import unittest
from pathlib import Path


class Boundary(unittest.TestCase):
    def setUp(self):
        self.lines = (
            (Path(__file__).parent / "evidence/boundary/stress.log")
            .read_text()
            .splitlines()
        )

    def rows(self, prefix):
        return [x.split()[1:] for x in self.lines if x.startswith(prefix + " ")]

    def test_training(self):
        self.assertEqual(self.rows("ELIGIBLE"), [["3781"]])
        self.assertEqual(len(self.rows("FIT60")), 11)
        self.assertEqual([int(a[-1]) for a in self.rows("DROP")], [15, 0, 0])
        self.assertTrue(
            all(x[2] == "1321251" and x[4] == "0" for x in self.rows("DROP"))
        )
        counts = {name: int(n) for name, n, *_ in self.rows("SHAPE")}
        self.assertEqual(
            counts,
            {
                f"{key}{p}": 60
                if key == "base"
                else 50
                if key == "fixed" and p == 10
                else 0
                for key in ("base", "fixed", "full")
                for p in (10, 50, 90)
            },
        )

    def test_full_audience(self):
        results = self.rows("IMPACT")
        self.assertEqual(len(results), 18)
        self.assertEqual(
            {(w, k) for w, k, *_ in results},
            {(w, k) for w in ("70", "80") for k, *_ in self.rows("SHAPE")},
        )
        for w, k, *values in results:
            order, swap, first, loss, gain = map(int, values[:5])
            self.assertTrue(
                0 <= loss + gain <= swap <= order <= {"70": 6299, "80": 6542}[w]
            )
            self.assertLessEqual(first, order)
            if k in ("full50", "full90", "fixed50", "fixed90"):
                self.assertEqual(order, 0)
            if k in ("base50", "base90"):
                self.assertGreater(swap, 0)


if __name__ == "__main__":
    unittest.main()
