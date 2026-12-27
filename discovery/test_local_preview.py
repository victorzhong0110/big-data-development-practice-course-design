"""Run with PYTHONPATH=discovery:stability. Synthetic histories, no private inputs."""
import hashlib
import json
import unittest
import subprocess
import sys
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch

import numpy as np
from local_preview import local_preview
from test_loader_guard import module, substitute


def payload(html):
    return json.loads(html.split('id="data">')[1].split('</script>')[0])


class Preview(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.events = []
        self.old = Mock(return_value="legacy")
        self.params = dict(installation=self.root, catalogue=self.root,
                           scratch=self.root, legacy=self.old, record=self.events.append)
        genres = ["Drama"]*10 + ["Drama|Sci-Fi", "Comedy|Drama", "Comedy", "Drama"]
        data = "movieId,title,genres\n" + "".join(
            f"{i},Film-{i:02},{g}\n" for i, g in enumerate(genres, 1))
        self.csv = self.root/"movies.csv"
        self.csv.write_bytes(data.encode())
        self.history = NS(uid=np.array([101, 999]), ids=np.arange(1,15),
                          m=np.array([13,13]), r=np.array([4.,3.5]),
                          seen=NS(indptr=np.array([0,1,2])))
        self.cleanup = Mock()
        self.calls = 0
        self.length = 10

        @contextmanager
        def checked(w, version, **paths):
            try:
                yield NS(d=self.history, w=w, version=version, store=self.root,
                         selector_hash="", model_text="")
            finally:
                self.cleanup()

        def ranks(*args):
            self.calls += 1
            return (), range(1,14), range(1,self.length+1)

        # Keep the repository Worker, request lock, uid lookup, Recommendation,
        # history slicing, catalogue, View, policy and HTML renderer.
        with substitute(dict(engine=NS(best=None, Engine=NS(aux=None, common=None),
                                       ROOT=Path("work/ad"), ptr=None),
                             pools=NS(compact=None), selector=NS(Selector=None),
                             lightgbm=NS(Booster=lambda **kw: NS(num_feature=lambda:14)),
                             bridge=NS(rank_display=ranks), dispatch=NS(freeze=None),
                             exact=NS(Stream=lambda p: None, request=lambda *a, **k: None),
                             display_guard=NS(digest=None))):
            self.u = module("unified")
        self.u.checked_index = checked
        self.real_selectors = self.u.selectors
        self.u.selectors = lambda mode, *args: (mode, None, None)
        self.mods = substitute(dict(unified=self.u, preview=None))
        self.mods.__enter__()
        self.addCleanup(self.mods.__exit__, None, None, None)
        del sys.modules["preview"]
        import preview
        preview.MOVIES = hashlib.sha256(data.encode()).hexdigest()

    def open(self, window=70, edition="ml32-display-1", mode="base"):
        return local_preview(window, edition, mode=mode, **self.params)

    def test_matrix(self):
        total = swaps = empty = 0
        pages = []
        for window in (70,80):
            for mode in ("base","all"):
                with self.open(window, mode=mode) as page:
                    for self.length in range(11):
                        for uid in (101,999):
                            for mask in range(16):
                                hidden = {x for j,x in enumerate((1,10,11,12)) if mask & (1<<j)}
                                films = [f"Film-{i:02}" for i in range(1,self.length+1) if i not in hidden]
                                candidate = next((x for x in (11,12) if x not in hidden), None)
                                swap = None
                                if films and uid == 101 and candidate:
                                    swap = dict(title=f"Film-{candidate}", shared=["Drama"],
                                                unfamiliar=["Sci-Fi" if candidate==11 else "Comedy"])
                                html = page(uid, iter(hidden))
                                expected = dict(demo=False, edition="ml32-display-1",
                                    window=window, execution=mode, titles=films, swap=swap)
                                self.assertEqual(payload(html), expected)
                                pages.append(json.dumps(dict(html=html, expected=expected)))
                                total += 1
                                swaps += swap is not None
                                empty += not films
        subprocess.run(["node", str(Path(__file__).with_name("check_preview_script.cjs"))],
                       input="\n".join(pages), text=True, check=True)
        self.assertEqual(total, self.calls)
        self.assertEqual(self.cleanup.call_count, 4)
        self.assertEqual(self.events, [])
        self.old.assert_not_called()
        print("PROJECTIONS", total, "SWAPS", swaps, "EMPTY", empty, "RANKS", self.calls)

    def test_unavailable_and_recovery(self):
        with self.open() as page:
            self.assertEqual(page(102, [11,11]), "legacy")
            self.old.assert_called_once_with(102, frozenset({11}))
            self.assertIsNotNone(payload(page(101))["swap"])
        self.assertEqual(self.events, ["unavailable-user"])
        with self.assertRaises(RuntimeError):
            page(101)

    def test_bad_catalogue(self):
        self.csv.write_bytes(b"changed")
        with self.open() as page:
            self.assertEqual(page(101,[1]), "legacy")
        self.old.assert_called_once_with(101, frozenset({1}))
        self.assertEqual(self.events, ["load:ValueError"])
        self.assertEqual(self.calls, 0)

    def test_snapshot_and_bad_request(self):
        for args in [(90,), (70.0,), (70,"other"), (80,"ml32-display-1","unknown")]:
            with self.open(*args) as page:
                self.assertEqual(page(101), "legacy")
                for uid, hidden in [(True,()),(1,[False]),(0,()),(2**31,())]:
                    with self.assertRaises(ValueError):
                        page(uid, hidden)
        self.assertEqual(self.old.call_count, 4)
        self.assertEqual(self.calls, 0)

    def test_missing_model(self):
        with patch("local_preview._connect", side_effect=ImportError("private")):
            with self.open() as page:
                self.assertEqual(page(101), "legacy")
        self.assertEqual(self.events, ["load:ImportError"])

    def test_cleanup_and_legacy_error(self):
        self.old.side_effect = RuntimeError("legacy failure")
        with self.assertRaisesRegex(RuntimeError, "legacy failure"):
            with self.open() as page:
                self.history.seen.indptr[1] = 0
                page(101)
        self.cleanup.assert_called_once()
        self.old.assert_called_once()
        self.assertEqual(self.events, ["preview:ValueError"])

    def test_wrong_result_and_missing_title(self):
        for override in (dict(window=80), dict(c=(9999,))):
            fields = dict(edition=self.u.VERSION, window=70, execution="base",
                          b=(1,2,11), c=(1,2))
            fields.update(override)
            with patch.object(self.u.Worker, "recommend", return_value=NS(**fields)):
                with self.open() as page:
                    self.assertEqual(page(101,[11]), "legacy")
        self.assertEqual(self.old.call_count, 2)
        self.assertEqual(self.old.call_args.args, (101, frozenset({11})))
        self.assertTrue(all(e.startswith("preview:") for e in self.events))

    def test_verified_bytes_and_hidden_history(self):
        with self.open() as page:
            self.csv.write_bytes(b"replaced")
            original = payload(page(101))
            self.assertEqual(payload(page(101, [14])), original)
            self.assertEqual(payload(page(101, [11]))["swap"]["title"], "Film-12")
            self.assertEqual(payload(page(101)), original)
        self.assertEqual(self.events, [])

    def test_real_selector_resolution(self):
        self.u.selectors = self.real_selectors
        self.u.digest = lambda path: hashlib.sha256(path.read_bytes()).hexdigest()
        self.u.Selector = Mock(side_effect=AssertionError("unexpected native load"))
        for window in (70, 80):
            with self.open(window, mode="all") as page:
                html = page(101, [1, 11])
                got = payload(html)
                self.assertEqual(got["execution"], "base-missing-selector")
                self.assertEqual(got["window"], window)
                self.assertEqual(got["swap"]["title"], "Film-12")
                self.assertNotIn("Film-01", html)
                self.assertNotIn("Film-11", html)
            with self.open(window) as page:
                self.assertEqual(payload(page(101, [1,11])),
                                 dict(got, execution="base"))
        self.old.assert_not_called()
        self.assertEqual(self.events, [])
        (self.root/"select100.so").write_bytes(b"wrong")
        with self.open(mode="all") as page:
            self.assertEqual(page(101, [1,11]), "legacy")
        self.old.assert_called_once_with(101, frozenset({1,11}))
        self.assertEqual(self.events, ["load:ValueError"])
        self.assertEqual(self.calls, 4)
        self.u.Selector.assert_not_called()
