import hashlib
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

import replay_preflight as rp


class Inputs(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.ref = self.root / "work/dispatch/reference70.npz"
        self.ref.parent.mkdir(parents=True)
        self.data = dict(uid=np.array([3, 8], ">i4"),
                         a=np.arange(200).reshape(2, 100),
                         b=np.arange(200, 400).reshape(2, 100),
                         c=np.arange(20).reshape(2, 10))
        np.savez_compressed(self.ref, **self.data)
        raw = b"".join(int(v).to_bytes(8, "little", signed=True)
                       for x in self.data.values() for v in x.flat)
        display = self.root / rp.DISPLAY
        display.parent.mkdir(parents=True)
        display.write_text(json.dumps({"windows": {"70": hashlib.sha256(raw).hexdigest()}}))
        self.opt = self.root / rp.guard.OPTION
        self.opt.write_bytes(b"fixture")
        self.pin = dict(files={rp.DISPLAY: hashlib.sha256(display.read_bytes()).hexdigest()},
                        optional={"select100.so": hashlib.sha256(b"fixture").hexdigest()})

    def result(self):
        return rp.scan(self.root, 70, 2, self.pin)

    def test_selector(self):
        self.assertEqual(self.result()["status"], "matched")
        self.opt.unlink()
        self.assertEqual(self.result()["status"], "base-only")
        self.opt.write_bytes(b"bad")
        self.assertEqual(self.result()["status"], "blocked")

    def test_order(self):
        for key in "abc":
            with self.subTest(key=key):
                np.savez(self.ref, **{**self.data, key: self.data[key][:, ::-1]})
                self.assertEqual(list(self.result()["issues"].values()), ["ordered-digest"])

    def test_invalid(self):
        for uid in ([3, 3], [8, 3], [1., 2.], [1]):
            np.savez(self.ref, **{**self.data, "uid": uid})
            self.assertEqual(list(self.result()["issues"].values()), ["invalid"])
        self.ref.write_bytes(b"bad")
        self.assertEqual(self.result()["status"], "blocked")

    def test_manifest(self):
        (self.root / rp.DISPLAY).write_text("{}")
        self.assertEqual(set(self.result()["issues"].values()), {"digest", "no-trusted-target"})
        self.ref.unlink()
        self.assertIn("missing", self.result()["issues"].values())

    def test_pins(self):
        for window in (70, 80):
            pin = rp.guard.pinned(window)
            self.assertEqual(hashlib.sha256((Path(__file__).resolve().parents[1] /
                             rp.DISPLAY).read_bytes()).hexdigest(), pin["files"][rp.DISPLAY])

    def test_full_size_cli(self):
        import contextlib
        import io
        from unittest.mock import patch

        targets = {}
        for w, n in rp.AUDIENCE.items():
            data = dict(uid=np.arange(1, n + 1, dtype="i4"))
            for k, width in (("a", 100), ("b", 100), ("c", 10)):
                data[k] = np.broadcast_to(np.arange(1, width + 1, dtype="i4"), (n, width))
            np.savez(self.ref.with_name(f"reference{w}.npz"), **data)
            raw = b"".join(x.astype("<i8").tobytes() for x in data.values())
            targets[str(w)] = hashlib.sha256(raw).hexdigest()
        display = self.root / rp.DISPLAY
        display.write_text(json.dumps({"windows": targets}))
        self.pin["files"][rp.DISPLAY] = hashlib.sha256(display.read_bytes()).hexdigest()
        with patch("sys.argv", ["check", str(self.root)]), patch.object(
                rp.guard, "pinned", return_value=self.pin):
            for code in (0, 1, 2):
                if code == 1:
                    self.opt.unlink()
                if code == 2:
                    self.ref.unlink()
                out = io.StringIO()
                with contextlib.redirect_stdout(out):
                    self.assertEqual(rp.main(), code)
                rows = json.loads(out.getvalue())
                self.assertEqual([r["window"] for r in rows], [70, 80])
                if code == 2:
                    self.assertEqual([r["status"] for r in rows], ["blocked", "base-only"])
