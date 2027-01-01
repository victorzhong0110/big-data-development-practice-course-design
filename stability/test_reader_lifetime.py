"""Synthetic integration of staging and reader lifetime. Run in stability/."""
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np
import scipy.sparse  # Import before the test harness patches sys.modules.

import test_loader_guard as harness


class ReaderLifetime(unittest.TestCase):
    def test_lifetime(self):
        case = harness.Calls()
        case.setUp()
        for failure, event in (
            ("copy", "load:ValueError"),
            ("index", "load:ValueError"),
            ("worker", "load:OSError"),
            ("score", "score:ArithmeticError"),
            ("caller", None),
            ("ok", None),
        ):
            with self.subTest(stage=failure), TemporaryDirectory() as folder:
                self.exercise(case.u, Path(folder), failure, event)

    def exercise(self, u, root, failure, event):
        rel = Path("data")
        (root / rel).write_bytes(b"x")
        expected = harness.sha(b"y" if failure == "copy" else b"x")
        pin = dict(files={"data": expected}, optional={"select100.so": "missing"})
        events = []
        legacy = Mock(return_value="old")

        def index(window, version, manifest, local):
            self.assertEqual((local / rel).read_bytes(), b"x")
            if failure == "index":
                raise ValueError("bad index")
            return local

        def worker(local, mode):
            self.assertTrue(local.exists())
            if failure == "worker":
                raise OSError("bad worker")
            result = u.Recommendation(u.VERSION, 70, "base", (1,), (2,), (3,), ())
            recommend = Mock(return_value=result)
            if failure == "score":
                recommend.side_effect = ArithmeticError("private")
            return SimpleNamespace(recommend=recommend)

        with (
            patch.object(harness.guard, "pinned", return_value=pin),
            patch.object(u, "required", return_value=[rel]),
            patch.object(u, "Index", index),
            patch.object(u, "Worker", worker),
        ):
            reader = u.local_reader(70, u.VERSION, installation=root, scratch=root,
                                    legacy=legacy, record=events.append)
            try:
                with reader as read:
                    live = failure not in ("copy", "index", "worker")
                    self.assertEqual(len(list(root.glob("ml32-*"))), int(live))
                    for uid in (np.int64(1), True, "1", 2**31):
                        with self.assertRaises(ValueError):
                            read(uid)
                    if failure == "caller":
                        raise LookupError("caller")
                    if failure == "ok":
                        self.assertEqual(read(1)["movies"], (3,))
                    else:
                        self.assertEqual(read(1), "old")
            except LookupError as exc:
                self.assertEqual((failure, exc.args), ("caller", ("caller",)))
            else:
                self.assertNotEqual(failure, "caller")
        with self.assertRaises(RuntimeError):
            read(1)
        self.assertEqual(list(root.glob("ml32-*")), [])
        self.assertEqual((root / rel).read_bytes(), b"x")
        self.assertEqual(events, [event] if event else [])
        if event:
            legacy.assert_called_once_with(1, "C")
        else:
            legacy.assert_not_called()
