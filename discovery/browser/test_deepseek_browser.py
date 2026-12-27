"""Independent stdlib review tests for discovery/browser-preview-30 renderer.

Run from repository root:
    python3 discovery/browser/test_deepseek_browser.py

Only stdlib and synthetic fixtures; no browser binary, private snapshot, network,
Playwright, or user data. This complements (does not replace) test_browser.py.
Checks the adapter's minimum data projection, single reversible seat, empty /
no-candidate boards, hidden filtering, escaping and rejection cases.
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

import render

HERE = Path(__file__).resolve().parent


class Result:
    def __init__(self, edition="ml32-display-1", window=80,
                 execution="base", c=(1, 2, 3), b=(1, 2, 3, 4, 5)):
        self.edition = edition
        self.window = window
        self.execution = execution
        self.c = c
        self.b = b


class View:
    """Minimal synthetic View matching discovery/preview.py's show contract."""

    def __init__(self, result, trial=None, changes=None, shared=None,
                 unfamiliar=None):
        self._result = result
        self.trial = trial
        self.changes = changes
        self.shared = ["剧情"] if shared is None else shared
        self.unfamiliar = ["科幻"] if unfamiliar is None else unfamiliar
        self.calls = []

    def show(self, limit=0, hidden=()):
        self.calls.append((limit, tuple(hidden)))
        blocked = set(hidden)
        c = tuple(i for i in self._result.c if i not in blocked)
        if not limit:
            return c, []
        if self.trial is not None:
            trial = tuple(self.trial)
        else:
            b = tuple(i for i in self._result.b if i not in blocked)
            candidates = [i for i in b if i not in c]
            if not c or not candidates:
                return c, []
            trial = c[:-1] + (candidates[0],)
        if trial == c:
            return c, []
        changes = self.changes
        if changes is None:
            changes = [dict(added=trial[-1], removed=c[-1],
                            shared=list(self.shared),
                            unfamiliar=list(self.unfamiliar))]
        return trial, changes


def payload_of(html):
    start = html.index('id="data">') + len('id="data">')
    end = html.index("</script>", start)
    return json.loads(html[start:end]), html[start:end]


def titles_for(ids, suffix="〈片〉"):
    return {i: f"片{i}{suffix}" for i in ids}


class TestProjection(unittest.TestCase):
    def test_payload_is_minimal_and_rejects_hidden(self):
        result = Result(c=(1, 2, 3), b=(1, 2, 3, 4, 5))
        view = View(result)
        titles = titles_for((1, 2, 3, 4, 5))
        titles[5] = "不该出现的B片"
        html = render.render(view, titles)
        data, raw = payload_of(html)
        self.assertEqual(
            set(data),
            {"demo", "edition", "window", "execution", "titles", "swap"},
        )
        self.assertFalse(data["demo"])
        self.assertEqual(data["edition"], "ml32-display-1")
        self.assertEqual(data["window"], 80)
        self.assertEqual(data["execution"], "base")
        self.assertEqual(data["titles"], ["片1〈片〉", "片2〈片〉", "片3〈片〉"])
        self.assertEqual(
            data["swap"],
            {"title": "片4〈片〉", "shared": ["剧情"], "unfamiliar": ["科幻"]},
        )
        self.assertNotIn("不该出现的B片", raw)
        self.assertNotIn("片5", raw)
        self.assertNotIn("<", raw)
        # same View and same hidden tuple used for both shows (one seat only)
        self.assertEqual(view.calls, [(0, ()), (1, ())])

    def test_hidden_removes_title_and_still_single_last_seat(self):
        result = Result(c=(1, 2, 3), b=(1, 2, 3, 4, 5))
        view = View(result)
        titles = titles_for((1, 2, 3, 4, 5))
        html = render.render(view, titles, hidden=iter([1]))
        data, raw = payload_of(html)
        self.assertEqual(data["titles"], ["片2〈片〉", "片3〈片〉"])
        self.assertEqual(data["swap"]["title"], "片4〈片〉")
        self.assertNotIn("片1〈片〉", raw)
        self.assertEqual(view.calls, [(0, (1,)), (1, (1,))])

    def test_empty_board_and_no_candidate(self):
        for result in (
            Result(c=(), b=(4, 5)),
            Result(c=(2,), b=(2,)),
        ):
            view = View(result)
            titles = titles_for((2, 4, 5))
            html = render.render(view, titles)
            data, raw = payload_of(html)
            self.assertIsNone(data["swap"])
            self.assertIn('"swap": null', raw)
            if not result.c:
                self.assertEqual(data["titles"], [])
            else:
                self.assertEqual(data["titles"], ["片2〈片〉"])
            # empty / no-candidate still calls show(1) with same hidden
            self.assertEqual(view.calls, [(0, ()), (1, ())])

    def test_titles_escape_and_json_roundtrip(self):
        nasty = '</script><b>片名</b> & "引号" \\ 反斜杠'
        result = Result(c=(1, 2), b=(1, 2, 3))
        view = View(result)
        titles = {1: "#隐藏", 2: "正常", 3: nasty}
        html = render.render(view, titles, hidden=[1])
        data, raw = payload_of(html)
        self.assertEqual(data["titles"], ["正常"])
        self.assertEqual(data["swap"]["title"], nasty)
        self.assertEqual(html.count("</script>"), 2)
        self.assertNotIn("<", raw)
        self.assertNotIn("</script>", raw)
        self.assertEqual(raw.count("片名"), 1)

    def test_render_preserves_workbench_markers(self):
        html = render.render(View(Result(c=(1,), b=(1, 2))),
                             {1: "一", 2: "二"})
        self.assertTrue(html.startswith("<!doctype html>"))
        self.assertIn('id="toggle"', html)
        self.assertIn('aria-live="polite"', html)
        self.assertIn("仅本页预览 · 不保存选择", html)
        self.assertIn("default-src 'none'", html)
        self.assertIn("form-action 'none'", html)
        self.assertIn("base-uri 'none'", html)


class TestRejections(unittest.TestCase):
    def setUp(self):
        self.titles = titles_for((1, 2, 3, 4, 5))

    def test_bad_metadata_rejected(self):
        for kwargs in (
            dict(edition="other"),
            dict(window=70.0),
            dict(window=90),
            dict(window=True),
            dict(execution="other"),
        ):
            view = View(Result(**kwargs))
            with self.assertRaises(ValueError, msg=str(kwargs)):
                render.render(view, self.titles)

    def test_bad_seat_shape_rejected(self):
        # changing more than the last position
        with self.assertRaises(ValueError):
            render.render(View(Result(), trial=(1, 4, 2)), self.titles)
        # more than one change record
        changes = [
            dict(added=4, removed=3, shared=["剧情"], unfamiliar=["科幻"]),
            dict(added=5, removed=2, shared=["剧情"], unfamiliar=["科幻"]),
        ]
        with self.assertRaises(ValueError):
            render.render(View(Result(), trial=(1, 2, 4), changes=changes),
                          self.titles)
        # added/removed mismatch
        changes = [dict(added=5, removed=3, shared=["剧情"],
                        unfamiliar=["科幻"])]
        with self.assertRaises(ValueError):
            render.render(View(Result(), trial=(1, 2, 4), changes=changes),
                          self.titles)
        # duplicate item / wrong length / hidden still present
        for trial in ((1, 1, 3), (1, 2), (1, 2, 3, 4)):
            with self.assertRaises(ValueError):
                render.render(View(Result(), trial=trial), self.titles)
        result = Result(c=(1, 2, 3), b=(1, 2, 3, 4))
        # hidden item may not reappear in the trial list
        view = View(result, trial=(2, 1),
                    changes=[dict(added=1, removed=3,
                                  shared=["剧情"], unfamiliar=["科幻"])])
        with self.assertRaises(ValueError):
            render.render(view, self.titles, hidden=[1])
        # original must equal filtered result.c
        class BadC(View):
            def show(self, limit=0, hidden=()):
                self.calls.append((limit, tuple(hidden)))
                if not limit:
                    return (2, 3), []
                return (2, 4), [dict(added=4, removed=3,
                                     shared=["剧情"], unfamiliar=["科幻"])]
        with self.assertRaises(ValueError):
            render.render(BadC(Result(c=(1, 2, 3), b=(1, 2, 3, 4))),
                          self.titles)

    def test_bad_ids_rejected(self):
        for bad in (0, -1, 2**31, True, "1", 1.0):
            result = Result(c=(1, 2), b=(1, 2, bad))
            view = View(result, trial=(1, bad),
                        changes=[dict(added=bad, removed=2,
                                      shared=["剧情"], unfamiliar=["科幻"])])
            with self.assertRaises(ValueError, msg=repr(bad)):
                render.render(view, self.titles)

    def test_bad_reason_labels_rejected(self):
        cases = [
            dict(shared=[], unfamiliar=["科幻"]),
            dict(shared=["剧情"], unfamiliar=[]),
            dict(shared=[" "], unfamiliar=["科幻"]),
            dict(shared=["剧情"], unfamiliar=["科幻", 3]),
            dict(shared="剧情", unfamiliar=["科幻"]),
            dict(shared=["剧情"], unfamiliar=[None]),
        ]
        for kwargs in cases:
            view = View(Result(), trial=(1, 2, 4),
                        changes=[dict(added=4, removed=3, **kwargs)])
            with self.assertRaises(ValueError, msg=str(kwargs)):
                render.render(view, self.titles)
        # shared and unfamiliar must be disjoint
        view = View(Result(), trial=(1, 2, 4),
                    changes=[dict(added=4, removed=3, shared=["剧情"],
                                  unfamiliar=["剧情"])])
        with self.assertRaises(ValueError):
            render.render(view, self.titles)

    def test_missing_title_does_not_render(self):
        # missing title for a visible or added movie refuses generation.
        # Current adapter raises KeyError (not the ValueError used elsewhere);
        # recorded as a minor robustness finding in DEEPSEEK_BROWSER.md.
        res = Result(c=(1, 2), b=(1, 2, 3))
        with self.assertRaises((KeyError, ValueError)):
            render.render(View(res, trial=(1, 3)), {2: "二", 3: "三"})
        with self.assertRaises((KeyError, ValueError)):
            render.render(View(res, trial=(1, 3)), {1: "一", 2: "二"})

    def test_static_no_network_or_storage_api(self):
        text = (HERE / "index.html").read_text(encoding="utf-8")
        script = text.split("<script>", 1)[1]
        for banned in (
            "fetch(",
            "XMLHttpRequest",
            "WebSocket",
            "localStorage",
            "sessionStorage",
            "document.cookie",
            "indexedDB",
            "navigator.sendBeacon",
            "http://",
            "https://",
        ):
            self.assertNotIn(banned, script, banned)
        # CSP blocks all non-inline resources by default
        self.assertIn("default-src 'none'", text)
        self.assertIn("script-src 'unsafe-inline'", text)
        self.assertIn("style-src 'unsafe-inline'", text)
        # demo data is valid JSON and carries no user identifiers
        demo = json.loads(text.split('id="data">', 1)[1].split("</script>", 1)[0])
        self.assertEqual(
            set(demo), {"demo", "edition", "window", "execution", "titles", "swap"}
        )
        self.assertTrue(demo["demo"])
        self.assertEqual(len(demo["titles"]), 10)
        self.assertEqual(set(demo["swap"]), {"title", "shared", "unfamiliar"})
        # source of preview.View.show matches adapter call contract (static)
        preview = (HERE.parent / "preview.py").read_text(encoding="utf-8")
        self.assertIn("def show(self, limit=0, hidden=()):", preview)
        self.assertIn("if not limit:\n            return c, []", preview)
        self.assertIn(
            "return explore(c, b, p, self._cat, limit)", preview
        )


if __name__ == "__main__":
    unittest.main()
