import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch

import numpy as np

import loader_guard as guard
import paired_cost as bench
import test_loader_guard as harness


class WOnly(unittest.TestCase):
    def setUp(self):
        case = harness.Calls()
        case.setUp()
        self.u = case.u
        self.u.digest = lambda path: harness.sha(path.read_bytes())
        self.u.Selector = Mock(return_value=NS(primary=Mock(return_value=(np.array([1]), "native"))))

    def test_library(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            expected = harness.sha(b"ok")
            self.assertEqual(self.u.selectors("w-only", expected, root)[0], "base-missing-selector")
            lib = root / "select100.so"
            lib.write_bytes(b"broken")
            with self.assertRaises(ValueError):
                self.u.selectors("w-only", expected, root)
            lib.write_bytes(b"ok")
            mode, primary, aux = self.u.selectors("w-only", expected, root)
            self.assertEqual(mode, "w-only")
            self.assertIs(aux, self.u.compact)
            self.assertIs(primary, self.u.Selector.return_value.primary)

    def test_invalid_and_masks(self):
        for dtype in ("f4", "f8"):
            for mode in ("base", "all", "w-only"):
                for bad in (np.nan, np.inf):
                    z = np.arange(201, dtype=dtype)
                    z[-1] = bad
                    picker = Mock()
                    with self.assertRaises(ValueError):
                        guard.CheckedTrace(mode).call("W", picker, z)
                    picker.assert_not_called()
            for z in (np.array([], dtype=dtype), np.full(201, -np.inf, dtype)):
                self.assertEqual(guard.CheckedTrace("base").call("W", lambda a: [], z), [])

    def test_balanced(self):
        u = self.u
        u.Stream = lambda path: None
        u.selectors = lambda mode, *args: (mode, (lambda z, report: ([], "native"))
                                            if mode == "w-only" else (lambda z: []), lambda z: [])
        u.lgb = NS(Booster=lambda **kw: NS(num_feature=lambda: 14))
        u.request = lambda e, i, stream, primary_picker: primary_picker(np.ones(4))
        def rank(e, q, pick, model):
            for j in range(3):
                pick(j, np.ones(4))
            return [1], [1], [1]
        u.rank_display = rank
        index = NS(d=NS(uid=np.arange(1, 5)), w=70, version=u.VERSION,
                   store=None, selector_hash="", model_text="")
        ref = dict(uid=index.d.uid, **{k: np.ones((4, 1), "i4") for k in "abc"})
        result = bench.measure(index, u.Worker, ref, 70, u.VERSION, 1, "w-only")
        self.assertEqual(set(result["modes"]), {"base", "w-only"})
        for r in result["rounds"]:
            self.assertEqual(r["routes"]["w-only"], dict(W={"native":4}, D={"base":4},
                                                          S={"base":4}, T={"base":4}))
        with patch.object(guard.CheckedTrace, "call", lambda *a: []):
            with self.assertRaisesRegex(ValueError, "unknown route"):
                bench.measure(index, u.Worker, ref, 70, u.VERSION, 1, "w-only")
