import unittest

import numpy as np
from attribution import alternatives
from content import Profile, interests
from tail_policy import choose, explore, prepare
from test_cold import catalogue


class PolicyTest(unittest.TestCase):
    def setUp(self):
        self.cat = catalogue()
        self.p = interests(self.cat, [1])
        self.c = np.array([1, 4, -1])
        self.b = np.array([1, 2, 4, 3, 6, 5, -1])
        self.pool = prepare(self.c, self.b, self.p, self.cat.code)
        self.bands = np.zeros(len(self.cat.code), int)
        self.bands[[2, 3, 6]] = 4

    def test_exclusive_pool(self):
        self.assertEqual(self.pool.rest.tolist(), [2, 3, 6, 5])
        self.assertEqual(self.pool.unfamiliar.tolist(), [2, 3, 6, 5])
        self.assertEqual(self.pool.linked.tolist(), [3, 6])
        self.assertEqual(explore(self.c, self.b, self.p, self.cat), ((1, 4), []))
        ids, changes = explore(self.c, self.b, self.p, self.cat, 1)
        self.assertEqual(ids, (1, 3))
        self.assertEqual(
            changes, [{"removed": 4, "added": 3, "shared": ["A"], "unfamiliar": ["B"]}]
        )
        self.assertEqual(self.c.tolist(), [1, 4, -1])

    def test_zero_evidence(self):
        for p in [
            interests(self.cat, []),
            interests(self.cat, [4]),
            interests(self.cat, [1, 2, 5]),
        ]:
            self.assertEqual(explore(self.c, self.b, p, self.cat, 2), ((1, 4), []))
        self.assertEqual(explore([], self.b, self.p, self.cat, 1), ((), []))

    def test_available_seats(self):
        self.assertEqual(explore(self.c, [6], self.p, self.cat, 5)[0], (1, 6))
        self.assertEqual(explore([4], self.b, self.p, self.cat, 2)[0], (3,))
        with self.assertRaises(ValueError):
            explore(self.c, self.b, self.p, self.cat, -1)

    def test_exact_options(self):
        choices = alternatives(self.pool, self.bands)
        self.assertEqual([a.tolist() for a in choices], [[2], [3], [2, 3, 6], [3, 6]])

    def test_matched_and_singleton(self):
        for seed in range(20):
            ids = choose(
                self.pool,
                "match",
                2,
                self.cat.code,
                self.bands,
                np.random.default_rng(seed),
            )
            self.assertEqual(len(set(ids)), 2)
            self.assertTrue(set(ids) <= {2, 3, 6})
        self.bands[3] = 9
        ids = choose(
            self.pool, "match", 1, self.cat.code, self.bands, np.random.default_rng(0)
        )
        self.assertEqual(ids.tolist(), [1, 3])

    def test_diverse(self):
        self.assertEqual(
            choose(self.pool, "diverse", 1, self.cat.code, None).tolist(), [1, 2]
        )

    def test_dynamic(self):
        for n, k in [(4, 0), (5, 1), (20, 1)]:
            self.assertEqual(
                prepare(self.c, self.b, Profile(1, 0, n), self.cat.code).dynamic, k
            )
        self.assertEqual(
            prepare(np.array([2]), self.b, Profile(1, 0, 21), self.cat.code).dynamic, 0
        )
        self.assertEqual(
            prepare(self.c, self.b, Profile(31, 0, 20), self.cat.code).dynamic, 2
        )

    def test_rare_threshold(self):
        p = interests(self.cat, [1] * 19 + [2])
        self.assertEqual(self.cat.decode(p.rare), ["B", "C"])


if __name__ == "__main__":
    unittest.main()
