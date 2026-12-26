import unittest

import numpy as np
from archive_guard import require_match, signature


class Agreement(unittest.TestCase):
    def setUp(self):
        self.uid = np.arange(6542)
        self.lists = [
            np.broadcast_to(np.arange(1, k + 1), (6542, k)).copy()
            for k in (100, 100, 10)
        ]
        self.expected = signature(self.uid, self.lists)

    def check_lists(self):
        require_match(self.uid, self.lists, self.expected)

    def test_hidden(self):
        self.lists[0][0, 30] = 0
        self.check_lists()

    def test_visible(self):
        self.lists[0][0, 29] = -1
        with self.assertRaisesRegex(ValueError, "mismatch A"):
            self.check_lists()

    def test_swap(self):
        self.lists[2][5, :2] = [2, 1]
        with self.assertRaisesRegex(ValueError, "mismatch C"):
            self.check_lists()

    def test_stale_uid(self):
        self.uid += 1
        with self.assertRaisesRegex(ValueError, "mismatch A B C"):
            self.check_lists()

    def test_truncated(self):
        self.lists[1] = self.lists[1][:, :10]
        with self.assertRaises(ValueError):
            self.check_lists()


if __name__ == "__main__":
    unittest.main()
