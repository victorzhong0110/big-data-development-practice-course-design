"""Run from this directory with Playwright and system Chromium."""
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
