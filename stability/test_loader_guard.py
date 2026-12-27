"""Synthetic file, numeric and request checks. No model or shared object is loaded."""
import hashlib
from contextlib import contextmanager
import importlib.util
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch

import numpy as np
import loader_guard as guard


def sha(data):
    return hashlib.sha256(data).hexdigest()


class Files(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.scratch = self.root / "temp"
        self.scratch.mkdir()
        self.src = self.root / "model"
        self.src.write_bytes(b"good")
        self.pin = dict(files={"model": sha(b"good")},
                        optional={"select100.so": sha(b"selector")})

    def stage(self):
        return guard.stage(self.root, self.scratch, self.pin, [Path("model")])

    def test_pinned(self):
        for w in (70, 80):
            self.assertEqual(guard.pinned(w)["window"], w)
        with patch.object(guard, "CATALOG", self.src), self.assertRaises(ValueError):
            guard.pinned(70)

    def test_replace_source(self):
        with self.stage() as local:
            self.src.write_bytes(b"changed")
            self.assertEqual((local/"model").read_bytes(), b"good")
            self.assertFalse((local/guard.OPTION).exists())
        self.assertFalse(local.exists())

    def test_optional(self):
        opt = self.root / guard.OPTION
        opt.parent.mkdir(parents=True)
        opt.write_bytes(b"selector")
        with self.stage() as local:
            self.assertEqual((local/guard.OPTION).read_bytes(), b"selector")
        opt.write_bytes(b"broken")
        with self.assertRaises(ValueError), self.stage():
            self.fail()
        self.assertFalse(list(self.scratch.iterdir()))

    def test_missing_and_corrupt(self):
        self.src.write_bytes(b"wrong")
        with self.assertRaises(ValueError), self.stage():
            self.fail()
        self.src.unlink()
        with self.assertRaises(FileNotFoundError), self.stage():
            self.fail()
        self.assertFalse(list(self.scratch.iterdir()))

    def test_wrong_root_or_set(self):
        with self.assertRaises(ValueError), guard.stage(".", self.scratch, self.pin, []):
            self.fail()
        self.pin["files"]["extra"] = "x"
        with self.assertRaises(ValueError), self.stage():
            self.fail()


class Arrays(unittest.TestCase):
    def test_history(self):
        d = NS(uid=np.array([1]), ids=np.array([2]), m=np.array([0], "i4"),
               t=np.array([3]), seen=NS(indptr=np.array([0,1])))
        x = np.ones((1,4))
        for rating in (.5, 4, 5):
            d.r = np.array([rating])
            guard.history(d, x)
        for rating in (0, -.5, 3.3, 5.5, np.nan, np.inf):
            d.r = np.array([rating])
            with self.assertRaises(ValueError):
                guard.history(d, x)
        d.r = np.array([5])
        d.m = np.array([], "i4")
        with self.assertRaises(ValueError):
            guard.history(d, x)

    def test_neighbors(self):
        guard.neighbors(np.array([[0,-1]]), np.array([[.5,0]]), 1)
        for near, sim in [([-2,-1],[0,0]), ([-1,0],[0,0]), ([1,-1],[0,0]),
                          ([0,-1],[-.1,0]), ([0,-1],[np.nan,0])]:
            with self.assertRaises(ValueError):
                guard.neighbors(np.array([near]), np.array([sim]), 1)

    def test_finite(self):
        for shape in [(129,3), (1048577,)]:
            a = np.full(shape, -1.5)
            guard.finite("signed", a)
            for value in [np.inf, -np.inf, np.nan]:
                a.flat[-1] = value
                with self.assertRaises(ValueError):
                    guard.finite("broken", a)


@contextmanager
def substitute(stubs):
    # Restore only our own names. Imported extension modules must stay cached.
    absent = object()
    saved = {key: sys.modules.get(key, absent) for key in stubs}
    try:
        sys.modules.update(stubs)
        yield
    finally:
        for key, old in saved.items():
            if old is absent:
                sys.modules.pop(key, None)
            else:
                sys.modules[key] = old


class Isolation(unittest.TestCase):
    def test_imports_survive_failure(self):
        sentinel = object()
        with substitute({"_loader_probe": None}):
            with self.assertRaises(RuntimeError):
                with substitute({"loader_guard": None}):
                    sys.modules["_loader_probe"] = sentinel
                    raise RuntimeError()
            self.assertIs(sys.modules["loader_guard"], guard)
            self.assertIs(sys.modules["_loader_probe"], sentinel)


def module(name):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).with_name(name+".py"))
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


class Calls(unittest.TestCase):
    def setUp(self):
        fallback = lambda z: np.array([2])
        stubs = dict(engine=NS(best=fallback, Engine=NS(aux=None, common=None),
                               ROOT=Path("work/ad"), ptr=None),
                     pools=NS(compact=fallback), lightgbm=NS(), bridge=NS(rank_display=None),
                     exact=NS(Live=None, Stream=None, equal=None, request=None, vector=None),
                     dispatch=NS(freeze=None), display_guard=NS(digest=None))
        with substitute(dict(stubs, selector=None)):
            sys.modules["selector"] = module("selector")
            self.u = module("unified")
        self.s = object.__new__(self.u.Selector)
        self.s.verify = False
        self.s.fns = {np.dtype("f4"): lambda *args: -1, np.dtype("f8"): lambda *args: 0}

    def test_actual_routes(self):
        u = self.u
        w = object.__new__(u.Worker)
        w.index = NS(d=NS(uid=np.array([1])), version=u.VERSION, w=70)
        w.mode, w.primary, w.aux = "all", self.s.primary, self.s.aux
        w.lock, w.stream, w.model, w.route_counts = Lock(), None, None, u.Counter()
        def rank(e, q, pick, model):
            for j, dt in enumerate(("f4","f8","i4")):
                pick(j, np.ones(3, dt))
            return ([2], [3], [4])
        u.rank_display = rank
        u.request = lambda *args, primary_picker: None
        result = w.recommend(1)
        self.assertEqual(result.movies(), (4,))
        self.assertEqual(dict(result.routes), dict(W="skipped", D="native-fallback",
                                                    S="native", T="layout-fallback"))
        u.request = lambda *args, primary_picker: primary_picker(np.ones(3,"f4"))
        self.assertEqual(dict(w.recommend(1).routes)["W"], "native-fallback")
        self.assertEqual(w.route_counts["D","native-fallback"], 2)
        self.assertEqual(w.route_counts["W","skipped"], 1)
        self.assertEqual(list(self.s.primary(np.ones(3,"f4"))), [2])

    def test_default_and_degraded(self):
        for mode in ("base", "base-missing-selector"):
            t = guard.Trace(mode)
            self.assertEqual(t.call("S", lambda x: x, 42), 42)
            self.assertEqual(t.paths["S"], mode)

    def test_snapshot(self):
        u = self.u
        for w in (70,80):
            self.assertEqual(set(guard.pinned(w)["files"]), set(map(str,u.required(w))))
        for w, edition in [(70.0,u.VERSION),(90,u.VERSION),(80,"unknown")]:
            with self.assertRaises(ValueError), u.checked_index(w, edition, installation="/", scratch="/"):
                self.fail()

    def test_selector_missing_vs_loader_failure(self):
        u = self.u
        u.digest = Mock(side_effect=FileNotFoundError)
        self.assertEqual(u.selectors("all","ok")[0], "base-missing-selector")
        u.digest = lambda p: "ok"
        with self.assertRaises(ValueError):
            u.selectors("all","bad")
        u.Selector = Mock(side_effect=FileNotFoundError)
        with self.assertRaises(FileNotFoundError):
            u.selectors("all","ok")

    def test_reader_load_failure_and_validation(self):
        events = []
        old = Mock(return_value="old")
        with self.u.local_reader(90, "unknown", installation=".", scratch=".",
                                 legacy=old, record=events.append) as read:
            for value in [True, 0, -1, "1", np.int64(1), 2**31]:
                with self.assertRaises(ValueError):
                    read(value)
            self.assertEqual(read(5), "old")
        old.assert_called_once_with(5, "C")
        self.assertEqual(events, ["load:ValueError"])

    def test_reader_routes_and_legacy_errors(self):
        from contextlib import nullcontext
        u = self.u
        events = []
        old = Mock(side_effect=["old", RuntimeError("legacy error")])
        u.checked_index = lambda *args, **kw: nullcontext(None)
        result = u.Recommendation(u.VERSION, 80, "base", (1,), (2,), (3,), (("S","base"),))
        worker = Mock()
        worker.recommend.side_effect = [result, KeyError("unknown snapshot user"), ValueError("private")]
        u.Worker = Mock(return_value=worker)
        with u.local_reader(80, u.VERSION, installation=".", scratch=".",
                            legacy=old, record=events.append) as read:
            self.assertEqual(read(3), dict(edition=u.VERSION, window=80, execution="base",
                                           policy="C", movies=(3,), routes={"S":"base"}))
            self.assertEqual(read(7,"A"), "old")
            with self.assertRaisesRegex(RuntimeError, "legacy error"):
                read(7)
        self.assertEqual(events, ["unavailable-user","score:ValueError"])
        self.assertEqual(old.call_count, 2)

    def test_closed_reader(self):
        old = Mock()
        with self.u.local_reader(90, "unknown", installation=".", scratch=".",
                                 legacy=old, record=Mock()) as read:
            pass
        with self.assertRaisesRegex(RuntimeError, "closed reader"):
            read(1)
        old.assert_not_called()

    def test_scoped_index(self):
        u = self.u
        with TemporaryDirectory() as folder:
            root = Path(folder)
            name = Path("work/dispatch/cross.txt")
            (root/name).parent.mkdir(parents=True)
            (root/name).write_bytes(b"snapshot")
            pin = dict(files={str(name):sha(b"snapshot")}, optional={"select100.so":"missing"})
            u.required = lambda w: [name]
            u.Index = lambda w, version, pin, directory: directory
            with patch.object(guard, "pinned", return_value=pin):
                with u.checked_index(70, u.VERSION, installation=root, scratch=root) as local:
                    self.assertNotEqual(local, root)
                    self.assertEqual((local/name).read_bytes(), b"snapshot")
                self.assertFalse(local.exists())
