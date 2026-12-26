import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from display_guard import FROZEN, check, frozen_status


class Guard(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.p = Path(tmp.name) / "log"
        self.rows = [
            f"REFERENCE {w} {key} {6299 if w == 70 else 6542} {s}"
            for w in FROZEN
            for key, s in zip("ABC", FROZEN[w], strict=True)
        ]

    def status(self, rows):
        self.p.write_text("\n".join(rows))
        return frozen_status(self.p)

    def test_match(self):
        self.assertEqual(self.status(self.rows), [])

    def test_missing(self):
        with self.assertRaises(ValueError):
            self.status(self.rows[:-1])

    def test_duplicate(self):
        with self.assertRaises(ValueError):
            self.status(self.rows + self.rows[:1])

    def test_nan(self):
        self.rows[-1] = "REFERENCE 80 C 6542 nan"
        self.assertEqual(self.status(self.rows), ["80-C"])

    def test_shape(self):
        self.rows[-1] = "REFERENCE 80 C 6299 0.1801586"
        with self.assertRaises(ValueError):
            self.status(self.rows)

    def test_hash(self):
        with self.assertRaises(ValueError):
            check({"windows": {"70": "stale"}}, {"windows": {"70": "expected"}})


if __name__ == "__main__":
    unittest.main()
