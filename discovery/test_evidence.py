"""Cross-check the public aggregates with only the Python standard library."""

import unittest
from pathlib import Path

ROOT = Path(__file__).with_name("evidence")


def rows(name, tag, w):
    return [
        v[2:]
        for v in (s.split() for s in (ROOT / (name + ".log")).read_text().splitlines())
        if v[:2] == [tag, str(w)]
    ]


def table(name, tag, w):
    items = rows(name, tag, w)
    out = {line[0]: line[1:] for line in items}
    if len(out) != len(items):
        raise ValueError("duplicate rows")
    return out


class Evidence(unittest.TestCase):
    def test_cold(self):
        for w, n in [(70, 6299), (80, 6542)]:
            (catalog,) = rows("cold", "CATALOG", w)
            self.assertEqual(int(catalog[0]), n)
            self.assertEqual(int(catalog[8]), int(rows("dates", "ALIGNED", w)[0][0]))
            early = table("early", "SCORE", w)
            targets = table("tie", "TARGET", w)
            self.assertEqual(set(targets), {"1", "7", "28"})
            for k, (active, v, p) in targets.items():
                self.assertEqual(active, rows("early", "EARLY", w)[0][1])
                self.assertEqual((v, p), (early[k + "v"][0], early[k + "p"][0]))

    def test_tail(self):
        for w, n in [(70, 6299), (80, 6542)]:
            arms = table("tails", "ARM", w)
            counts = table("tails", "COUNTS", w)
            self.assertEqual(set(arms), set(counts))
            self.assertEqual(len(arms), 10)
            for key, v in arms.items():
                for j, idx in enumerate([4, 5, 7, 8, 9, 10, 11, 12, 13]):
                    self.assertAlmostEqual(
                        float(v[idx]) * n, float(counts[key][j]), delta=0.0001
                    )
                self.assertAlmostEqual(
                    (float(v[2]) - float(arms["C"][2])) * n,
                    float(counts[key][7]) - float(counts[key][6]),
                    delta=0.0001,
                )
            (valid,) = rows("preview", "VALID", w)
            self.assertEqual(
                list(map(int, valid)),
                [
                    n,
                    int(float(counts["link1"][2])),
                    int(float(counts["link2"][3]) - float(counts["link1"][3])),
                ],
            )
            gates = table("tails", "PAIRED", w)
            for key, v in gates.items():
                quality = table("tails", "VS_C", w)[key]
                self.assertEqual(
                    int(v[-1]), int(float(quality[1]) >= -0.005 and float(v[5]) > 0)
                )
                self.assertAlmostEqual(
                    float(v[4]), float(arms[key][4]) - float(arms[v[0]][4]), places=7
                )
            self.assertEqual(gates["link1"][-1], "1")
            self.assertEqual(gates["dyn"][-1], str(int(w == 70)))

    def test_decomposition(self):
        for w, n in [(70, 6299), (80, 6542)]:
            s = table("attribution", "SOURCE", w)
            e = table("attribution", "EFFECT", w)
            for j in (0, 3):
                self.assertAlmostEqual(
                    float(s["total"][j]),
                    float(s["filter"][j]) + float(s["order"][j]),
                    places=7,
                )
            self.assertAlmostEqual(
                (float(e["firstLinked"][0]) - float(e["anyU"][0])) / n,
                float(s["total"][0]),
                places=7,
            )

    def test_stability(self):
        for w in (70, 80):
            arms = table("drift", "ARM", w)
            self.assertEqual(len(arms), 6)
            self.assertEqual(arms["AA"][2:4], table("tails", "ARM", w)["link1"][:2])
            comparisons = rows("drift", "DRIFT", w)
            self.assertEqual(len(comparisons), 5)
            for a, b, *nums in comparisons:
                v = list(map(int, nums[:14]))
                self.assertEqual(v[1] - v[0], v[2] - v[3])
                self.assertEqual(int(arms[b][1]) - int(arms[a][1]), v[11] - v[10])
                self.assertTrue(v[6] <= v[7] <= v[4])
                if (a, b) == ("fullA", "fullB"):
                    self.assertFalse(any(v))


if __name__ == "__main__":
    unittest.main()
