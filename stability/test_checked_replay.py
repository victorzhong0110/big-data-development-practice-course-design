"""Exercise real input checks, staging and aggregate comparison on synthetic data."""
import hashlib
import json
import sys
import unittest
from collections import Counter
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
from unittest.mock import patch

import numpy as np

import checked_replay as runner

pf = runner.pf


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class Replay(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.scratch = self.root / "private"
        self.scratch.mkdir()
        self.opt = self.root / pf.guard.OPTION
        self.opt.parent.mkdir(parents=True)
        self.opt.write_bytes(b"optional")
        self.display = self.root / pf.DISPLAY
        self.display.parent.mkdir(parents=True)
        self.opened = []
        self.calls = []
        self.fault = None

    def prepare(self, sizes):
        self.sizes = sizes
        self.pins = {w: pf.guard.pinned(w) for w in sizes}
        targets = {}
        for w, n in sizes.items():
            ref = self.root / f"work/dispatch/reference{w}.npz"
            arrays = {"uid": np.arange(1, n + 1)}
            for j, key in enumerate("abc"):
                x = np.full((n, 10 if key == "c" else 100), -1, dtype="i4")
                x[:, 0] = arrays["uid"] + 100 * j
                x[:, 1] = 20000
                arrays[key] = x
            np.savez(ref, **arrays)
            targets[str(w)] = pf.reference(ref, n)
        self.display.write_text(json.dumps({"windows": targets}))
        for pin in self.pins.values():
            pin["optional"]["select100.so"] = digest(self.opt)
            for name in pin["files"]:
                path = self.root / name
                if path != self.display:
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(name.encode())
                pin["files"][name] = digest(path)

    @contextmanager
    def checked(self, w, version, installation, scratch):
        self.opened.append(w)
        pin = self.pins[w]
        with pf.guard.stage(installation, scratch, pin, list(map(Path, pin["files"]))):
            ids = np.arange(1, self.sizes[w] + 1)
            if self.fault == "audience":
                ids = ids[::-1]
            yield NS(w=w, d=NS(uid=ids))

    def worker(self, index, mode):
        counts = Counter()

        def recommend(uid):
            self.calls.append((index.w, uid, mode))
            if self.fault == "exception":
                raise RuntimeError("private history")
            route = "native" if mode == "all" else "base"
            paths = (("W", "skipped"),) + tuple((k, route) for k in "DST")
            if self.fault != "counts":
                counts.update(paths)

            def movies(key="C"):
                pair = (uid + 100 * "ABC".index(key), 20000)
                return pair[::-1] if key == self.fault and mode == "all" else pair

            return NS(window=index.w, edition="ml32-display-1", execution=mode,
                      routes=paths, movies=movies)
        return NS(mode=mode, recommend=recommend, route_counts=counts)

    def replay(self):
        fake = NS(checked_index=self.checked, Worker=self.worker, VERSION="ml32-display-1")
        with (patch.dict(sys.modules, unified=fake), patch.object(pf, "AUDIENCE", self.sizes),
              patch.object(pf.guard, "pinned", side_effect=self.pins.__getitem__)):
            code, report = runner.run(self.root, self.scratch)
        self.assertEqual(list(self.scratch.iterdir()), [])
        self.assertNotIn("private", json.dumps(report))
        self.assertNotIn(str(self.root), json.dumps(report))
        return code, report

    def test_full(self):
        self.prepare(pf.AUDIENCE)
        code, report = self.replay()
        self.assertEqual((code, report["status"]), (0, "matched"))
        self.assertEqual(len(set(self.calls)), 25682)
        self.assertEqual(len(self.calls), 25682)
        self.assertEqual([m for w, u, m in self.calls[:4]], ["base", "all", "all", "base"])
        for window in report["windows"]:
            for row in window["results"]:
                self.assertEqual(row["routes"]["W"], {"skipped": row["requests"]})
                self.assertGreater(row["wall_p95_ms"], 0)

    def test_base_only(self):
        self.prepare({70: 3, 80: 4})
        self.opt.unlink()
        code, report = self.replay()
        self.assertEqual((code, report["status"]), (1, "base-only"))
        self.assertEqual([m for w, u, m in self.calls], ["base"] * 7)

    def test_late_window_blocks_both(self):
        self.prepare({70: 3, 80: 4})
        (self.root / "work/dispatch/history80.npz").unlink()
        self.assertEqual(self.replay()[0], 2)
        self.assertFalse(self.opened)

    def test_reordering(self):
        self.prepare({70: 3, 80: 4})
        for key in "ABC":
            self.fault = key
            code, report = self.replay()
            self.assertEqual((code, report["status"]), (2, "mismatch"))
            self.assertEqual(report["windows"][0]["results"][1]["mismatches"][key], 3)

    def test_abort(self):
        self.prepare({70: 3, 80: 4})
        for self.fault in ("counts", "audience", "exception"):
            self.assertEqual(self.replay(), (2, dict(status="blocked", stage="compare")))

    def test_changed_reference(self):
        self.prepare({70: 3, 80: 4})
        original = pf.scan
        def swap(*args):
            status = original(*args)
            if args[1] == 80:
                (self.root / "work/dispatch/reference70.npz").write_bytes(b"changed")
            return status
        with patch.object(pf, "scan", side_effect=swap):
            self.assertEqual(self.replay(), (2, dict(status="blocked", stage="reference")))
        self.assertFalse(self.opened)
