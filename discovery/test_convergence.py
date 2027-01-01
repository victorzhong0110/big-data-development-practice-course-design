"""Cross-entry tests. No MovieLens data or model downloads."""
import json
import unittest
from pathlib import Path
from unittest.mock import patch

import movielab
import movie_engine
import p4_archive
import test_local_preview as fixtures
from display_policy import compose


class Unified(unittest.TestCase):
    def test_live_single_rank(self):
        case = fixtures.Preview()
        case.setUp()
        self.addCleanup(case.doCleanups)
        for mode in movie_engine.MODES:
            with movie_engine.session(window=80, mode=mode, installation=case.root,
                                      scratch=case.root, catalogue=case.root) as request:
                before = case.calls
                result = request(101, iter([1, 11]), preview=True)
                self.assertEqual(case.calls, before + 1)
                self.assertEqual(result.source, "live")
                self.assertEqual(result.execution, mode)
                self.assertEqual(result.movies(), tuple(range(2, 11)))
                self.assertNotIn(11, result.b)
                data = fixtures.payload(result.html)
                self.assertEqual(data["execution"], mode)
                self.assertEqual(data["titles"], [f"Film-{i:02}" for i in result.c])
                self.assertEqual(data["swap"]["title"], "Film-12")
                with self.assertRaises(ValueError):
                    request(True)
            with self.assertRaises(RuntimeError):
                request(101)
        self.assertEqual(case.cleanup.call_count, 3)

    def test_cutpoints(self):
        for history, expected in [(20, 10), (21, 6), (50, 6), (51, 7)]:
            result = compose(range(1, 21), range(21, 41), history)
            self.assertEqual(result, tuple(range(21, 21+expected)) + tuple(range(1, 11-expected)))
        self.assertEqual(compose([], [], 3), ())
        self.assertEqual(compose([1, 2], [2], 22), (2, 1))

    def test_archive_consistency(self):
        row = [1, 43, 0, 2, [], [[1, 1, 2]+[0]*7, [2, 2, 1]+[0]*7], [2, 1]]
        self.assertEqual(p4_archive.rebuild(row, {"1": [], "2": []})[1][2], (2, 1))
        row[-1] = [1, 2]
        with self.assertRaisesRegex(ValueError, "drift"):
            p4_archive.rebuild(row, {"1": [], "2": []})
        row[5][0][1] = 2
        with self.assertRaisesRegex(ValueError, "duplicate"):
            p4_archive.rebuild(row, {"1": [], "2": []})

    def test_archive_serving(self):
        rows = {1: ((2,), (3,), (3, 2))}
        with patch.object(p4_archive, "read_all", return_value=rows):
            with movie_engine.session(archive=Path("example")) as request:
                output = []
                commands = [dict(uid=1,hidden=[3]),dict(uid=1,policy="B"),dict(uid=2),
                            dict(uid=1, preview=True), dict(uid=1, hidden=[False]),
                            dict(uid=1,policy="D"),dict(uid=1,other=3)]
                movielab.serve(request, map(json.dumps, commands), output.append)
                self.assertEqual(output[0]["movies"], (2,))
                self.assertEqual(output[1]["movies"], (3,))
                self.assertEqual(output[1]["source"], "archive")
                self.assertEqual([o["error"] for o in output[2:]],
                                 ["unavailable-user", "request-failed"]+["invalid-request"]*3)
        with self.assertRaisesRegex(ValueError, "mixed"):
            with movie_engine.session(archive="file", window=70):
                self.fail()

    def test_failed_model_never_switches_to_archive(self):
        with patch.object(movie_engine, "connect", side_effect=ImportError("sensitive")), \
             patch.object(p4_archive, "load") as load:
            with self.assertRaises(ImportError):
                with movie_engine.session(window=80, installation="/x", scratch="/y"):
                    self.fail()
            load.assert_not_called()
