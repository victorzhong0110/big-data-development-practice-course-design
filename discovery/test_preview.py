import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
from preview import View, checked_catalogue
from test_cold import catalogue


class PreviewTest(unittest.TestCase):
    def setUp(self):
        self.result = SimpleNamespace(c=(1, 4), b=(1, 2, 4, 3, 6, 5))
        self.view = View(self.result, catalogue(), np.array([1]))

    def test_no_persistent_changes(self):
        self.assertEqual(self.view.show(1)[0], (1, 3))
        self.assertEqual(self.view.show(2)[0], (3, 6))
        self.assertEqual(self.view.show(1, [3])[0], (1, 6))
        self.assertEqual(self.view.show(2, [1, 3, 6]), ((4,), []))
        self.assertEqual(self.view.show(1, [1, 4]), ((), []))
        self.assertEqual(self.view.show(), ((1, 4), []))

    def test_hidden_missing_from_reason(self):
        out, rows = self.view.show(1, [3, 4])
        self.assertEqual(out, (6,))
        self.assertEqual(
            rows, [{"removed": 1, "added": 6, "shared": ["A"], "unfamiliar": ["C"]}]
        )

    def test_reject_unknown_settings(self):
        for bad in (-1, True, "1", 1.0, 3, 5):
            with self.assertRaises(ValueError):
                self.view.show(bad)
        for bad in (0, -1, True, "1", 1.0, 2**31):
            with self.assertRaises(ValueError):
                self.view.show(0, [bad])

    def test_reject_altered_catalogue(self):
        with (
            patch("preview.digest", return_value="0" * 64),
            self.assertRaises(ValueError),
        ):
            checked_catalogue(Path("."))

    def test_no_profile(self):
        self.assertEqual(
            View(self.result, catalogue(), np.array([], dtype=int)).show(2),
            ((1, 4), []),
        )
