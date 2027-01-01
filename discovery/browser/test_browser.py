"""Run from this directory with Playwright and system Chromium."""
import json
import os
import unittest
from pathlib import Path
from types import SimpleNamespace


from render import render


class Fixture:
    def __init__(self, c=(1, 2), trial=(1, 3)):
        self._result = SimpleNamespace(edition="ml32-display-1", window=80,
                                       execution="base", c=c, b=(1, 2, 3, 4))
        self.trial = trial

    def show(self, limit, hidden):
        c = tuple(i for i in self._result.c if i not in hidden)
        if not limit or not c or self.trial == c:
            return c, []
        return self.trial, [dict(added=self.trial[-1], removed=c[-1],
                                 shared=["剧情"], unfamiliar=["科幻"])]


class TestBrowser(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from playwright.sync_api import sync_playwright
        cls.pw = sync_playwright().start()
        cls.browser = cls.pw.chromium.launch(executable_path=os.environ.get("CHROMIUM"))

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()

    def setUp(self):
        self.page = self.browser.new_page()
        self.addCleanup(self.page.close)
        self.errors = []
        self.page.on("pageerror", lambda e: self.errors.append(str(e)))
        self.page.on("request", lambda r: self.errors.append(r.url))
        self.button = self.page.locator("button")

    def tearDown(self):
        self.assertEqual(self.errors, [])

    def films(self):
        return self.page.locator("li").all_text_contents()

    def test_demo(self):
        self.page.set_content(Path(__file__).with_name("index.html").read_text())
        self.assertIn("模拟", self.page.inner_text("#badge"))
        before = self.films()
        self.assertEqual(len(before), 10)
        for width in (320, 1280):
            self.page.set_viewport_size({"width": width, "height": 800})
            self.button.focus()
            self.page.keyboard.press("Enter")
            self.assertEqual(self.films(), before[:-1] + ["月球邮差"])
            self.assertIn(before[-1], self.page.inner_text("#detail"))
            self.assertTrue(self.page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
            self.page.keyboard.press("Space")
            self.assertEqual(before, self.films())

    def test_private_short_list(self):
        title = "</script><b>片名</b>"
        html = render(Fixture(trial=(3,)), {1:"隐藏", 2:"原片", 3:title, 4:"多余"}, iter([1]))
        self.assertNotIn("隐藏", html)
        self.assertNotIn("多余", html)
        self.page.set_content(html)
        self.assertEqual(self.films(), ["原片"])
        self.button.click()
        self.assertEqual(self.films(), [title])
        self.assertIn("科幻", self.page.inner_text("#detail"))
        self.button.click()
        self.assertEqual(self.films(), ["原片"])

    def test_unavailable(self):
        for c in ((), (2,)):
            self.page.goto("about:blank")
            self.page.set_content(render(Fixture(c, c), {2:"原片"}))
            self.assertTrue(self.button.is_disabled())
            self.assertEqual(len(self.films()), len(c))



class TestRenderer(unittest.TestCase):
    def test_invalid(self):
        for trial in ((2, 3), (1, 1), (1, 5), (1,)):
            with self.assertRaises(ValueError):
                render(Fixture(trial=trial), {})
        with self.assertRaises(ValueError):
            render(Fixture(), {}, [3])
        view = Fixture()
        view._result.window = 90
        with self.assertRaises(ValueError):
            render(view, {})

    def test_projection(self):
        for c in ((), (2,)):
            html = render(Fixture(c, c), {2: "原片"})
            self.assertIn('"swap": null', html)
        html = render(Fixture(trial=(3,)), {1: "隐藏", 2: "原片",
                      3: "</script><b>片名</b>", 4: "多余"}, iter([1]))
        self.assertNotIn("隐藏", html)
        self.assertNotIn("多余", html)
        self.assertEqual(html.count("</script>"), 2)

    def reject(self, view, titles=None):
        with self.assertRaisesRegex(ValueError, "^inconsistent preview$"):
            render(view, {1:"甲", 2:"乙", 3:"丙"} if titles is None else titles)

    def test_missing_titles(self):
        for missing in (1, 2, 3):
            titles = {1:"甲", 2:"乙", 3:"丙"}
            del titles[missing]
            self.reject(Fixture(), titles)
        self.reject(Fixture(), {1:"甲", 2:"  ", 3:"丙"})

    def test_repeated_ids(self):
        self.reject(Fixture((1, 1), (1, 3)))
        self.reject(Fixture((1, 2), (1, 1)))

    def test_strict_change(self):
        for bad in ({"shared":["  "]}, {"unfamiliar":["\t"]},
                    {"shared":[" 科幻 "]}, {"added":3.0}, {"removed":False}):
            class BadReason(Fixture):
                def show(self, limit, hidden):
                    items, changes = super().show(limit, hidden)
                    if limit:
                        changes[0].update(bad)
                    return items, changes
            self.reject(BadReason())

    def test_baseline_contract(self):
        class Changed(Fixture):
            def show(self, limit, hidden):
                return super().show(limit, hidden) if limit else ((1, 2), None)
        self.reject(Changed())

    def test_window(self):
        for w in (True, 70.0, "80", 90):
            view = Fixture()
            view._result.window = w
            self.reject(view)

    def test_payload_allowlist(self):
        view = Fixture()
        view._result.uid = 987654
        view._result.history = ["历史"]
        html = render(view, {1:"甲", 2:"乙", 3:"丙", 4:"额外"})
        payload = json.loads(html.split('id="data">')[1].split('</script>')[0])
        self.assertEqual(payload, dict(demo=False, edition="ml32-display-1",
                                      window=80, execution="base", titles=["甲","乙"],
                                      swap=dict(title="丙", shared=["剧情"], unfamiliar=["科幻"])))
        for token in ("987654", "历史", "额外"):
            self.assertNotIn(token, html)

    def test_no_implicit_cross_edition(self):
        from render import render_rebuild
        f = Fixture()
        titles = {1:"a", 2:"b", 3:"c"}
        with self.assertRaises(ValueError):
            render_rebuild(f, titles)
        f._result.edition = "ml32-mac-rebuild-1"
        with self.assertRaises(ValueError):
            render(f, titles)
        self.assertIn(f._result.edition, render_rebuild(f, titles))
