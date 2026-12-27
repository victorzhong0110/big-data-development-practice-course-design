"""Small offline consistency tests for the two sets of aggregate evidence."""

import unittest
from pathlib import Path


def rows(name, prefix):
    return [
        s.split()[1:]
        for s in (Path(__file__).parent / "evidence" / "mechanism" / (name + ".log"))
        .read_text()
        .splitlines()
        if s.startswith(prefix + " ")
    ]


class Evidence(unittest.TestCase):
    def test_rebuild(self):
        self.assertEqual(len(rows("rebuild", "PASS")), 3)
        self.assertEqual(
            rows("rebuild", "ORDER"),
            [["0", "7", "4", "1"], ["1", "4", "2", "0"], ["2", "11", "6", "1"]],
        )
        self.assertEqual(
            rows("rebuild", "FROZEN"), [["HOLD", "70-B", "70-C", "80-B", "80-C"]]
        )

    def test_sampling_and_fits(self):
        for _, n, same_index, same_key in rows("trees", "SAMPLE"):
            self.assertTrue(0 < int(same_key) < int(same_index) < int(n) == 200000)
        self.assertEqual(len(rows("trees", "SAMPLE")), 2)
        self.assertEqual(len(rows("trees", "FIT60")), 9)
        self.assertEqual(len(rows("trees", "TREE")), 10)

    def test_comparisons(self):
        levels = {(w, key): float(ndcg) for w, key, _, ndcg in rows("trees", "LEVEL")}
        changes = rows("trees", "CHANGE")
        self.assertEqual(len(changes), 40)
        self.assertEqual(len({tuple(t[:4]) for t in changes}), 40)
        for w, a, b, policy, *values in changes:
            order, swap, first, loss, gain = map(int, values[:5])
            self.assertTrue(
                0 <= loss + gain <= swap <= order <= {"70": 6299, "80": 6542}[w]
            )
            self.assertLessEqual(first, order)
            if policy == "C":
                self.assertEqual(float(values[5]), levels[w, b])
                self.assertAlmostEqual(
                    float(values[-1]), levels[w, b] - levels[w, a], delta=1.1e-8
                )
            if (a, b) in (("AA", "repeat"), ("fullA", "fullB")):
                self.assertEqual([order, swap, first], [0] * 3)

    def test_history(self):
        paired = rows("history", "PAIRED")
        self.assertEqual(len(paired), 16)
        for w, n in (("70", 6299), ("80", 6542)):
            scores = {
                k: (float(v[5]), float(v[-1]))
                for win, k, *v in rows("history", "ACTIVITY")
                if w == win
            }
            self.assertEqual(len(scores), 7)
            for name in ("flat", "perm"):
                parts = {
                    group: (int(size), list(map(float, metrics)))
                    for win, group, mode, size, *metrics in paired
                    if w == win and mode == name
                }
                self.assertEqual(sum(parts[g][0] for g in ["zero", "short", "long"]), n)
                self.assertEqual(parts["all"][0], n)
                self.assertEqual(parts["zero"][1], [0] * 6)
                for i in range(2):
                    vals = (
                        [scores["flat"][i]]
                        if name == "flat"
                        else [x[i] for k, x in scores.items() if k.startswith("s")]
                    )
                    diff = scores["true"][i] - sum(vals) / len(vals)
                    mean, lo, hi = parts["all"][1][3 * i : 3 * i + 3]
                    self.assertAlmostEqual(diff, mean, delta=1.6e-8)
                    self.assertLessEqual(lo, mean)
                    self.assertLessEqual(mean, hi)


if __name__ == "__main__":
    unittest.main()
