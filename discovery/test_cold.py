import unittest
from types import SimpleNamespace

import numpy as np
import pandas as pd
from cold import cold_catalogue, profile
from content import CUT, Catalogue, ColdIndex, dense_profile, interests
from early import counts, rerank


def catalogue():
    return Catalogue(
        pd.DataFrame(
            {
                "movieId": range(1, 9),
                "title": ["X (2002)"] * 8,
                "genres": [
                    "A",
                    "B",
                    "A|B",
                    "(no genres listed)",
                    "C",
                    "A|C",
                    "A|C",
                    "B|C",
                ],
            }
        )
    )


class ColdTest(unittest.TestCase):
    def setUp(self):
        self.cat = catalogue()
        self.index = ColdIndex(
            self.cat, [1, 2, 4], self.cat.code[[1, 2, 4]], np.array([1.0, 0.0, 0.0])
        )

    def test_zero_interactions(self):
        u = np.array([0.0, 0.0, 1.0])
        before = self.index.rank(u, [])
        self.index.append(600000, ["C"])
        now = self.index.rank(u, [])
        self.assertEqual(now[0], 600000)
        np.testing.assert_array_equal(now[1:], before)
        np.testing.assert_array_equal(self.index.rank(u, [600000]), before)

    def test_invalid_id(self):
        for mid in (True, "x", 0, -3, 1, 2**31):
            with self.assertRaises(ValueError):
                self.index.append(mid, ["C"])
        self.assertEqual(len(self.index.ids), 3)

    def test_malformed_metadata_does_not_reserve_id(self):
        before = self.index.rank(None, [])
        for genres in (None, "A|B", [None], [["A"]]):
            with self.assertRaises(ValueError):
                self.index.append(500, genres)
            np.testing.assert_array_equal(self.index.rank(None, []), before)
        self.index.append(500, [])
        self.assertEqual(len(self.index.rank(None, [])), 4)

    def test_empty(self):
        self.assertEqual(self.index.rank(None, [])[0], 1)
        self.assertEqual(self.index.rank(np.zeros(3), [])[0], 1)
        self.assertEqual(len(self.index.rank(None, [1, 2, 4])), 0)
        self.assertEqual(interests(self.cat, [4]).n, 0)
        self.assertEqual(self.cat.encode(["unknown"]), 0)

    def test_recency(self):
        v = self.cat.vectors(self.cat.code[[1, 2]])
        x = dense_profile(v, [0, 365 * 86400])
        self.assertAlmostEqual(x[1] / x[0], 2)
        self.assertFalse(dense_profile(v[:0], []).any())

    def example(self):
        return SimpleNamespace(
            ids=np.array([1, 2, 3]),
            m=np.array([0, 1, 2, 1, 1, 1]),
            r=np.array([4, 5, 5, 4, 4, 5]),
            t=CUT[70] - 86400 * np.array([91, 90, 27, 89, 83, 62]),
            eval=[0],
            seen=SimpleNamespace(indptr=[0, 3]),
        )

    def test_mask_all_new_candidates(self):
        d = self.example()
        cold, vec, index, count = cold_catalogue(d, self.cat, 70)
        self.assertEqual(index.ids.tolist(), [2, 3])
        self.assertEqual(count.tolist(), [4, 1])
        seen, p, r = profile(d, cold, vec, 0)
        self.assertEqual(seen.tolist(), [2, 3])
        for v in (index.prior, p, r):
            np.testing.assert_array_equal(v, [1, 0, 0])
        d.t[-1] = CUT[70]
        with self.assertRaises(ValueError):
            cold_catalogue(d, self.cat, 70)

    def test_age_boundaries(self):
        d = self.example()
        selected, c = counts(d, 70, np.array([False, True, True]))
        self.assertEqual(selected.tolist(), [False, True, False])
        self.assertEqual([c[k].item() for k in (1, 7, 28)], [1, 2, 3])

    def test_only_ties(self):
        u = np.array([0.0, 1.0, 0.0])
        for values, first in [([2, 1, 1], 1), ([1, 1, 1], 2)]:
            self.assertEqual(
                rerank(self.index, [], u, 1, {1: np.array(values)}, True)[0], first
            )


if __name__ == "__main__":
    unittest.main()
