"""Synthetic cost harness tests. These do not measure production gains."""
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
import paired_cost as bench


class Costs(unittest.TestCase):
    def setUp(self):
        self.calls = []
        self.fault = None
        self.version = "ml32-display-1"
        self.ids = np.arange(100001,100006)
        self.ref = dict(uid=self.ids, **{k:self.ids[:,None] for k in "abc"})

    def factory(self, index, mode):
        counts = Counter()

        def call(uid):
            self.calls.append((uid, mode))
            routes = tuple((k,"base" if mode == "base" else "native") for k in "WDST")
            if self.fault != "counts":
                counts.update(routes)
            if self.fault == "private":
                raise RuntimeError("private")
            def movies(key="C"):
                if self.fault == "late" and len(self.calls)>10 and key=="B":
                    return (0,)
                return (uid,)
            return NS(routes=routes, movies=movies, edition=self.version, window=index.w,
                      execution=mode)
        return NS(mode=mode, recommend=call, route_counts=counts)

    def measure(self):
        return bench.measure(NS(w=70,d=NS(uid=self.ids)), self.factory,
                             self.ref, 70, self.version, 2)

    def test_counterbalanced(self):
        result = self.measure()
        self.assertEqual(result["requests_per_mode"], 20)
        self.assertEqual(len(self.calls),50)
        self.assertEqual([r["first"] for r in result["rounds"]], ["base","all"]*2)
        for uid in self.ids:
            order = [m for u,m in self.calls[10:] if u==uid]
            self.assertEqual(Counter(order[::2]), {"base":2, "all":2})
        self.assertNotIn("uid", json.dumps(result))
        for row in result["rounds"]:
            self.assertEqual(row["routes"]["all"]["D"], {"native":5})

    def test_exact_cost(self):
        a = np.array([[200,500],[400,1000]])
        self.assertEqual(bench.savings(a,a//2),50)
        self.assertEqual(bench.savings(a,2*a),-100)
        self.assertAlmostEqual(bench.metrics(a)["wall_p95_ms"], .000975)
        with self.assertRaises(ValueError):
            bench.savings(a*0,a)

    def test_abort(self):
        for self.fault in ("counts","late"):
            self.calls.clear()
            with self.assertRaises(ValueError):
                self.measure()

    def test_end_to_end(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            @contextmanager
            def checked(w, version, installation, scratch):
                with TemporaryDirectory(dir=scratch) as tmp:
                    store = Path(tmp)/"work/dispatch"
                    store.mkdir(parents=True)
                    (store/"cross.txt").write_bytes(b"fixture")
                    yield NS(w=w, d=NS(uid=self.ids), store=store)
            fake = NS(checked_index=checked, Worker=self.factory, VERSION=self.version)
            pf = bench.replay.pf
            with (patch.dict(sys.modules, unified=fake),
                  patch.object(pf, "scan", return_value=dict(status="matched")) as scan,
                  patch.object(bench.replay, "verified_rows", return_value=self.ref)):
                code, report = bench.run(root,root,1)
                self.assertEqual(code,0)
                self.assertEqual([r["staged_logical_bytes"] for r in report["windows"]],[7,7])
                self.assertNotIn(directory,json.dumps(report))
                self.fault = "private"
                self.assertEqual(bench.run(root,root), (2,dict(status="blocked",stage="measure")))
                self.assertFalse(list(root.iterdir()))
                scan.return_value = dict(status="base-only")
                self.calls.clear()
                self.assertEqual(bench.run(root,root)[0],2)
                self.assertFalse(self.calls)

    def test_full_schedule(self):
        for window,n in bench.replay.pf.AUDIENCE.items():
            ids = np.arange(1,n+1)
            ref = {"uid":ids}
            for k in "abc":
                rows = np.full((n, 10 if k=="c" else 100), -1, dtype="i4")
                rows[:,0] = ids
                ref[k] = rows
            self.calls.clear()
            result = bench.measure(NS(w=window,d=NS(uid=ids)), self.factory,
                                   ref,window,self.version,3)
            self.assertEqual(len(self.calls),14*n)
            first = Counter(self.calls[2*n::2])
            self.assertEqual(len(first),2*n)
            self.assertEqual(set(first.values()),{3})
            self.assertEqual(result["requests_per_mode"],6*n)
            print("synthetic",window,"users",n,"warmup",2*n,"timed",12*n)

    def test_first_position_bias(self):
        # Equal models, deterministic 2:1 penalty for whichever is called first.
        elapsed = 0
        def clock():
            return elapsed
        def factory(index, mode):
            nonlocal elapsed
            worker = self.factory(index, mode)
            original = worker.recommend
            def timed(uid):
                nonlocal elapsed
                elapsed += 2000 if len(self.calls)%2 == 0 else 1000
                return original(uid)
            worker.recommend = timed
            return worker
        with patch.object(bench.time, "process_time_ns", side_effect=clock):
            result = bench.measure(NS(w=70,d=NS(uid=self.ids)), factory,
                                   self.ref,70,self.version,2)
        self.assertEqual(result["cpu_saved_pct"],0)
        self.assertEqual(result["cpu_saved_pct_by_first"],{"base":50,"all":-100})
