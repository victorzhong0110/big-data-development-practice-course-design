"""Offline Chromium smoke test. Only exercise a generated local HTML."""

import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

with sync_playwright() as pw:
    browser = pw.chromium.launch(executable_path=sys.argv[2])
    page = browser.new_page(viewport={"width": 1360, "height": 900})
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on(
        "request",
        lambda r: errors.append(r.url) if not r.url.startswith("file:") else None,
    )
    page.set_default_timeout(5000)
    page.goto(Path(sys.argv[1]).resolve().as_uri())
    page.wait_for_selector("#mode2.on")
    assert page.locator(".row").count() == 10
    assert page.evaluate("profiles.size") == 6542
    assert page.evaluate(
        "db.profiles.every(u=>{let old=p;p=u;let v=getLists();p=old;return v.every(s=>s.length<=10&&new Set(s).size===s.length)})"
    )
    page.screenshot(path="work/desktop.png")
    assert page.locator(".seat .a").count() == 4
    for j in [0, 1, 2]:
        page.click("#mode" + str(j))
        assert page.locator(".row").evaluate_all(
            "(rs)=>rs.map(r=>Number(r.dataset.id))"
        ) == page.evaluate("getLists()[mode]")
    page.locator(".row").nth(6).click()
    assert "融合补位" in page.inner_text("#side")
    page.check("#hits")
    old = page.evaluate("sel")
    page.click("[data-vote='5']")
    assert page.evaluate("!getLists().flat().includes(" + str(old) + ")")
    page.click("#reset")
    assert page.evaluate("getLists()[2].includes(" + str(old) + ")")
    page.click("#sim")
    page.click("#stats")
    assert "1,750" in page.inner_text("#app")
    page.click('[data-window="0"]')
    assert "1,563" in page.inner_text("#app")
    page.click("#again")
    page.select_option("#example", "110")
    assert page.locator(".seat .a").count() == 0
    page.select_option("#example", "28")
    assert page.locator(".seat .a").count() == 3
    page.select_option("#example", "27891")
    assert page.locator(".row").count() == 0
    page.click("#find")
    page.fill("#uid", "999999")
    page.click("#search button")
    assert page.inner_text("#status")
    page.fill("#uid", "339")
    page.click("#search button")
    for size in [390, 320]:
        page.set_viewport_size({"width": size, "height": 844})
        for tab in ["stats", "feed"]:
            page.click("#" + tab)
            assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
        if size == 390:
            page.screenshot(path="work/mobile.png")
    page.set_viewport_size({"width": 390, "height": 844})
    for day in ["2099-01-01", "2020-01-01"]:
        page.click("#add")
        page.fill("#movie", "<b>海风</b>")
        page.fill("#day", day)
        page.click("#newfilm button")
        assert page.evaluate("getLists()[2].some(i=>i<0)") == day.startswith("2020")
    assert "<b>海风</b>" in page.inner_text("#side")
    page.click("#mode0")
    assert page.evaluate("getLists()[0].every(i=>i>0)")
    page.click("#mode2")
    page.locator("[data-del]").first.click()
    page.click("#license")
    assert "Harper" in page.inner_text("dialog")
    assert not errors, errors
    browser.close()
    print(
        "PASS 6542 users, A/B/C, exact C reconstruction, drilldown, feedback/reset, both windows, search, empty state, 320/390 px, release gates, escaping, offline"
    )
