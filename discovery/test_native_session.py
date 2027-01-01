"""Integration with compiled scoring stream and selectors. Synthetic model inputs."""
import hashlib
import json
import subprocess
from contextlib import nullcontext
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch

import numpy as np
import unified
import preview
from movie_engine import session


class NativeSession(unittest.TestCase):
    def test_worker_to_html(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            for name in ("stream", "select100"):
                src = Path(unified.__file__).with_name(name + ".cpp")
                subprocess.run(["g++", "-std=c++17", "-O2", "-ffp-contract=off",
                                "-shared", "-fPIC", str(src), "-o", str(root/(name+".so"))], check=True)
            raw = ("movieId,title,genres\n" + "".join(
                f"{i},Film-{i},Drama{'|Mystery' if i == 2 else ''}\n"
                for i in range(1, 16))).encode()
            (root/"movies.csv").write_bytes(raw)
            # A 10k-wide table activates the real streaming kernel. Only row zero is read.
            ease = np.zeros((1, 10000), "f4")
            ease[0, 1:15] = np.arange(14, 0, -1)
            d = NS(ids=np.arange(1, 16), uid=np.array([8]), eval=[0],
                   seen=NS(indptr=np.array([0, 1])), m=np.array([0], "i4"),
                   t=np.array([1]), r=np.array([5.]))
            def aux(q, mask):
                np.testing.assert_array_equal(q[5], np.arange(1, 15))
                return [np.r_[-np.inf, np.arange(14.)] for _ in range(3)]
            index = NS(store=root, w=80, version=unified.VERSION, d=d, model_text="",
                       selector_hash=unified.digest(root/"select100.so"), ease=ease, cut=2,
                       inv=np.array([0], "i4"), pick=np.arange(15), aux=aux,
                       common=lambda q, ids, r: np.zeros((len(ids), 10)))
            model = NS(num_feature=lambda: 14, predict=lambda x, **kw: np.arange(len(x)))
            expected = None
            with (patch.object(unified, "checked_index", return_value=nullcontext(index)),
                  patch.object(unified, "lgb", NS(Booster=lambda **kw: model)),
                  patch.object(preview, "MOVIES", hashlib.sha256(raw).hexdigest())):
                for mode in ("base", "w-only", "all"):
                    with session(window=80, installation=root, scratch=root,
                                 catalogue=root, mode=mode) as ask:
                        out = ask(8, preview=True)
                        self.assertEqual(out.c, tuple(range(15, 5, -1)))
                        self.assertEqual(out.b, tuple(range(15, 1, -1)))
                        self.assertEqual(out.a[0], 2)
                        self.assertEqual(dict(out.routes), {k:"native" if mode == "all" or
                            (mode=="w-only" and k=="W") else "base" for k in "WDST"})
                        data = json.loads(out.html.split('id="data">')[1].split("</script>")[0])
                        self.assertEqual(data["swap"]["title"], "Film-2")
                        self.assertEqual(data["execution"], mode)
                        triple = out.a, out.b, out.c
                        if expected is None:
                            expected = triple
                        self.assertEqual(triple, expected)
                        masked = ask(8, [2, 15], preview=True)
                        self.assertNotIn("Film-15", masked.html)
                        self.assertNotIn(2, masked.a)
                        self.assertNotIn(15, masked.c)
