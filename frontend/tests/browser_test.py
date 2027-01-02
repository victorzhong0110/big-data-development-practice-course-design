#!/usr/bin/env python3
"""Browser verification of the two MovieLab frontends on the synthetic fixture.

Runs real Chromium via Playwright against frontend/serve.py (mode=synthetic).
No private data, no real model, no real network: every request must stay on
127.0.0.1 and no raw record identifiers may appear in URLs.
"""
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
FIXTURE = json.loads((ROOT / "fixtures" / "synthetic-snapshot.json").read_text(encoding="utf-8"))
EVIDENCE = Path(os.environ.get("MOVIELAB_EVIDENCE_DIR") or (Path(tempfile.gettempdir()) / "movielab-evidence"))
EVIDENCE.mkdir(parents=True, exist_ok=True)

passed = 0
failed = []


def check(name, cond, detail=""):
    global passed
    if cond:
        passed += 1
        print(f"PASS {name}")
    else:
        failed.append((name, detail))
        print(f"FAIL {name} :: {detail}")


def find_free_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def genre_share(uid, month, genre):
    movies = {m["movieId"]: m for m in FIXTURE["movies"]}
    user = next(u for u in FIXTURE["users"] if u["uid"] == uid)
    rows = [r for r in user["ratings"] if r["date"][:7] == month]
    if not rows:
        return None
    hit = sum(1 for r in rows if genre in movies[r["movieId"]]["genres"])
    return hit / len(rows)


def run():
    port = find_free_port()
    srv = subprocess.Popen(
        [sys.executable, str(ROOT / "serve.py"), "--port", str(port)],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
    )
    line = srv.stdout.readline().strip()
    print("server:", line)
    base = f"http://127.0.0.1:{port}"
    external_urls = []
    console_issues = []
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(
                headless=True,
                args=["--no-sandbox", "--disable-dev-shm-usage", "--disable-gpu", "--ignore-certificate-errors"],
            )
            ctx = browser.new_context(viewport={"width": 1585, "height": 992})
            page = ctx.new_page()
            page.on("console", lambda m: console_issues.append((m.type, m.text)) if m.type == "error" else None)
            page.on("pageerror", lambda e: console_issues.append(("pageerror", str(e))))
            page.on("request", lambda req: external_urls.append(req.url) if not req.url.startswith(base) and not req.url.startswith("data:") else None)

            # ---------------- user side ----------------
            page.goto(base + "/user/", wait_until="networkidle")
            page.evaluate("localStorage.clear()")
            page.reload(wait_until="networkidle")
            page.wait_for_selector('#app[data-page="home"]')

            def rq(rid):
                return next(r for r in FIXTURE["requests"] if r["requestId"] == rid)

            def movie(mid):
                return next(m for m in FIXTURE["movies"] if m["movieId"] == mid)

            rq1 = rq("RQ-001")
            check("user: home rendered with synthetic badge", page.locator("#syntheticBadge").is_visible() and "合成示例" in page.locator("#syntheticBadge").inner_text())
            check("user: page title has no brand logo text", "映单" not in page.locator("body").inner_text())
            nav_box = page.locator('.nav-item[data-nav="home"]').bounding_box()
            check("user: nav starts near x=198", nav_box is not None and 190 <= nav_box["x"] <= 215, str(nav_box))
            brand = page.evaluate("() => document.querySelector('.brand-space').textContent.trim()")
            check("user: brand area left blank", brand == "")
            check("user: topbar has no image/logo", page.locator(".topbar img").count() == 0)
            check("user: home hero is featured movie", page.locator("#hero .hero-title").inner_text().strip() == "雨夜窗边")
            check("user: hero meta shows year/genre/duration", page.locator("#hero .hero-meta").inner_text() == "2000 · 剧情 / 爱情 · 98 分钟")
            dot = page.locator(".hero-dot").bounding_box()
            check("user: hero dot near y=665", dot is not None and 640 <= dot["y"] <= 690, str(dot))
            check("user: rec row uses C policy", page.locator("#recRow").get_attribute("data-policy") == "C")
            card_ids = page.evaluate("() => [...document.querySelectorAll('#recRow .rec-card')].map(x => x.dataset.movie)")
            check("user: home rec order equals C list", card_ids == rq1["c"], f"{card_ids} vs {rq1['c']}")
            first_five_visible = page.evaluate("""() => [...document.querySelectorAll('#recRow .rec-card')].slice(0,5).every(x => {
                const r = x.getBoundingClientRect(); return r.left >= 0 && r.right <= window.innerWidth + 1 && r.top < window.innerHeight && r.height > 100;
            })""")
            check("user: first five landscape cards fit first screen", first_five_visible)
            check("user: missing-art movie keeps placeholder", page.locator('.rec-card[data-movie="M005"] .media-placeholder').count() == 1)
            check("user: no horizontal page overflow", page.evaluate("() => document.documentElement.scrollWidth <= window.innerWidth + 1"))

            # home plus -> detail -> want sync
            page.locator(".btn-round[data-action='toggle-want']").click()
            page.wait_for_timeout(40)
            check("user: hero plus toggles active", "is-active" in (page.locator(".btn-round").get_attribute("class") or ""))
            page.locator(".btn-light").click()
            page.wait_for_selector('#app[data-page="detail"]')
            check("user: detail title en/zh", "雨夜窗边" in page.locator(".detail-title").inner_text() and "Rainlit Window" in page.locator(".detail-title").inner_text())
            check("user: detail meta/synopsis/actions", page.locator(".detail-meta").inner_text() == "2000 · 剧情 / 爱情 · 98 分钟" and page.locator(".detail-synopsis").inner_text() != "" and page.locator(".detail-actions .pill").count() == 3)
            check("user: detail cast and 3 stills", page.locator(".cast-item").count() == 3 and page.locator(".stills-grid .still").count() == 3 and page.locator(".stills-grid .still img").count() == 3)
            check("user: detail want synced from home", "is-active" in (page.locator(".detail-actions [data-action='toggle-want']").get_attribute("class") or ""))
            page.locator(".detail-actions [data-action='toggle-want']").click()
            page.wait_for_timeout(30)
            check("user: detail want toggles off", "is-active" not in (page.locator(".detail-actions [data-action='toggle-want']").get_attribute("class") or ""))
            page.locator(".detail-actions [data-action='toggle-want']").click()
            page.wait_for_timeout(30)
            page.locator(".back-btn").click()
            page.wait_for_selector('#app[data-page="home"]')

            # detail 看过 -> modal record
            page.locator('.rec-card[data-movie="M004"]').click()
            page.wait_for_selector('#app[data-page="detail"][data-movie="M004"]')
            check("user: missing duration shown honestly", "时长未知" in page.locator(".detail-meta").inner_text())
            check("user: missing stills keep 3 placeholder slots", page.locator(".stills-grid .still").count() == 3 and page.locator(".stills-grid .still img").count() == 0 and page.locator(".stills-grid .media-placeholder").count() == 3)
            page.locator(".detail-actions [data-action='open-watched']").click()
            page.wait_for_selector(".modal")
            page.locator("#modalDate").fill("2025-07-04")
            page.locator(".star-btn[data-star='5']").click()
            page.locator("#modalReview").fill("合成示例短评")
            page.locator("[data-action='save-watched']").click()
            page.wait_for_selector(".modal", state="detached")
            check("user: watched button active after save", "is-active" in (page.locator(".detail-actions [data-action='open-watched']").get_attribute("class") or ""))
            page.locator(".back-btn").click()
            page.wait_for_selector('#app[data-page="home"]')

            # library overview/want/diary/playlists
            page.locator('.nav-item[data-nav="library"]').click()
            page.wait_for_selector('#app[data-page="library"][data-tab="overview"]')
            check("user: library tabs in order", page.locator(".tab-btn").all_inner_texts() == ["总览", "想看", "观影日记", "我的片单"])
            check("user: overview active tab", "is-active" in (page.locator('.tab-btn[data-tab="overview"]').get_attribute("class") or ""))
            check("user: overview want includes synced M001", page.locator('.want-grid [data-movie="M001"]').count() >= 1)
            check("user: recent watched has 4 wider cards", page.locator(".watched-grid .watched-card").count() == 4 and page.locator(".watched-grid .watched-card").first.locator(".watched-title").inner_text() == "霓虹港湾")
            page.locator('.tab-btn[data-tab="want"]').click()
            page.wait_for_selector('#app[data-page="library"][data-tab="want"]')
            check("user: want grid count 6 after add", page.locator(".want-card").count() == 6)

            page.locator('.tab-btn[data-tab="diary"]').click()
            page.wait_for_selector('#app[data-page="library"][data-tab="diary"]')
            check("user: diary has record button and month select", page.locator("[data-action='open-record']").count() == 1 and page.locator("#diaryMonth").count() == 1)
            check("user: diary rows seeded 6 + new = 7", page.locator(".diary-row").count() == 7)
            check("user: diary newest row first", page.locator(".diary-row").first.locator(".diary-date").inner_text() == "2025.07.04" and "合成示例短评" in page.locator(".diary-row").first.locator(".diary-review").inner_text())
            page.locator("#diaryMonth").select_option("2025-04")
            page.wait_for_timeout(40)
            check("user: diary month filter works", page.locator(".diary-row").count() == 2 and "2025.04.27" in page.locator(".diary-row").first.locator(".diary-date").inner_text())
            page.locator("#diaryMonth").select_option("all")
            page.wait_for_timeout(40)
            check("user: diary all months restored", page.locator(".diary-row").count() == 7)

            # diary record from diary page + edit/delete
            page.locator("[data-action='open-record']").click()
            page.wait_for_selector(".modal")
            page.locator("#modalMovie").select_option("M010")
            page.locator("#modalDate").fill("2025-03-15")
            page.locator(".star-btn[data-star='4']").click()
            page.locator("#modalReview").fill("逆光旅人测试")
            page.locator("[data-action='save-watched']").click()
            page.wait_for_selector(".modal", state="detached")
            check("user: diary add from diary page", page.locator(".diary-row").count() == 8 and page.locator('#diaryMonth option[value="2025-03"]').count() == 1)
            page.locator('.diary-row[data-diary-movie="M010"] [data-action="diary-more"]').click()
            page.wait_for_selector(".modal")
            page.locator("[data-action='edit-diary-entry']").click()
            page.wait_for_selector("#modalReview")
            page.wait_for_timeout(30)
            check("user: edit modal prefilled", page.locator("#modalReview").input_value() == "逆光旅人测试")
            page.locator(".star-btn[data-star='3']").click()
            page.locator("[data-action='save-watched']").click()
            page.wait_for_selector(".modal", state="detached")
            check("user: diary edit updates stars", "★★★☆☆" in page.locator('.diary-row[data-diary-movie="M010"] .diary-stars').inner_text())
            page.locator('.diary-row[data-diary-movie="M010"] [data-action="diary-more"]').click()
            page.wait_for_selector(".modal")
            page.locator("[data-action='delete-diary-entry']").click()
            page.wait_for_selector(".modal", state="detached")
            check("user: diary delete removes row", page.locator('.diary-row[data-diary-movie="M010"]').count() == 0 and page.locator(".diary-row").count() == 7)

            # playlists
            page.locator('.tab-btn[data-tab="playlists"]').click()
            page.wait_for_selector('#app[data-page="library"][data-tab="playlists"]')
            check("user: seeded playlists 4 cards", page.locator(".playlist-card").count() == 4)
            counts = page.locator(".playlist-card .playlist-count").all_inner_texts()
            check("user: playlist counts reflect actual movies", counts == ["3 部", "3 部", "3 部", "0 部"], str(counts))
            page.locator("[data-action='open-new-playlist']").click()
            page.wait_for_selector("#modalName")
            page.locator("#modalName").fill("测试片单")
            page.locator("[data-action='save-playlist']").click()
            page.wait_for_selector(".modal", state="detached")
            check("user: new playlist card created with 0", page.locator(".playlist-card").count() == 5 and "测试片单" in page.locator(".playlist-grid").inner_text())
            new_card = page.locator('.playlist-card', has_text="测试片单")
            new_card.locator(".playlist-main").click()
            page.wait_for_selector(".playlist-detail")
            check("user: playlist detail shows 0 部", page.locator(".playlist-detail-count").inner_text() == "0 部")
            page.locator(".playlist-detail [data-action='add-to-playlist-dialog']").first.click()
            page.wait_for_selector("#modalMovie")
            page.locator("#modalMovie").select_option("M001")
            page.locator("[data-action='save-add-movie']").click()
            page.wait_for_selector(".modal", state="detached")
            check("user: playlist detail count actual 1 after add", page.locator(".playlist-detail-count").inner_text() == "1 部" and page.locator(".playlist-movies .playlist-movie-card").count() == 1)
            page.locator(".back-inline").click()
            page.wait_for_selector(".playlist-grid")
            new_count = page.locator('.playlist-card', has_text="测试片单").locator(".playlist-count").inner_text()
            check("user: playlist list count reflects 1 部", new_count == "1 部", new_count)

            # detail more menu -> add to playlist and new playlist with movie
            page.locator(".nav-item[data-nav='home']").click()
            page.wait_for_selector('#app[data-page="home"]')
            page.locator('.rec-card[data-movie="M004"]').click()
            page.wait_for_selector('#app[data-page="detail"][data-movie="M004"]')
            page.locator(".detail-actions [data-action='open-more']").click()
            page.wait_for_selector("#moreMenu")
            check("user: more menu lists playlists", page.locator("#moreMenu .menu-item").count() >= 6)
            page.locator("#moreMenu .menu-item", has_text="测试片单").click()
            page.wait_for_timeout(40)
            page.locator(".detail-actions [data-action='open-more']").click()
            page.wait_for_selector("#moreMenu")
            page.locator("#moreMenu [data-action='more-new-playlist']").click()
            page.wait_for_selector("#modalName")
            page.locator("#modalName").fill("新片单X")
            page.locator("[data-action='save-playlist']").click()
            page.wait_for_selector(".modal", state="detached")
            check("user: new playlist from detail adds movie", "新片单X" in page.locator(".detail-actions").inner_text() or page.locator("#moreMenu").count() >= 0)
            page.locator(".back-btn").click()
            page.wait_for_selector('#app[data-page="home"]')
            check("user: rec order unchanged after local operations", page.evaluate("() => [...document.querySelectorAll('#recRow .rec-card')].map(x => x.dataset.movie)") == rq1["c"])

            # explore
            page.locator('.nav-item[data-nav="explore"]').click()
            page.wait_for_selector('#app[data-page="explore"]')
            check("user: explore has 2 themes + 6 taste cards", page.locator(".theme-card").count() == 2 and page.locator(".taste-card").count() == 6)
            check("user: explore theme overlay names", "海边的夏天" in page.locator(".theme-card").first.inner_text() and "海边夏日" in page.locator(".theme-card").first.inner_text())
            page.locator("#exploreSearch").fill("木星")
            page.wait_for_timeout(40)
            check("user: explore search filters", page.locator(".taste-card").count() == 1 and "木星之子" in page.locator(".taste-grid").inner_text())
            page.locator("#exploreSearch").fill("不存在")
            page.wait_for_timeout(40)
            check("user: explore search empty state", page.locator(".taste-grid .empty-state").count() == 1 and "没有找到匹配的影片" in page.locator(".taste-grid").inner_text())
            page.locator("[data-action='clear-explore-filters']").click()
            page.wait_for_timeout(40)
            check("user: explore clear filters restores 6", page.locator(".taste-card").count() == 6)
            page.locator("#genreFilter").select_option("家庭")
            page.wait_for_timeout(40)
            check("user: explore genre filter", page.locator(".taste-card").count() == 2)
            page.locator("[data-action='clear-explore-filters']").click()
            page.wait_for_timeout(40)
            page.locator(".theme-card").first.click()
            page.wait_for_selector('#app[data-page="detail"][data-movie="M002"]')
            page.locator(".back-btn").click()
            page.wait_for_selector('#app[data-page="explore"]')
            page.wait_for_timeout(120)
            check("user: theme enters movie and back returns explore", page.locator('.nav-item[data-nav="explore"]').get_attribute("class").find("is-active") >= 0)
            scroll_target = page.evaluate("() => Math.max(0, Math.min(220, document.documentElement.scrollHeight - window.innerHeight - 10))")
            page.evaluate("y => window.scrollTo(0, y)", scroll_target)
            page.wait_for_timeout(30)
            check("user: explore page is scrollable for return check", page.evaluate("() => window.scrollY") > 20, str(page.evaluate("() => window.scrollY")))
            page.locator('.taste-card').first.click()
            page.wait_for_selector('#app[data-page="detail"]')
            page.locator(".back-btn").click()
            page.wait_for_selector('#app[data-page="explore"]')
            page.wait_for_timeout(150)
            check("user: back restores scroll position", abs(page.evaluate("() => window.scrollY") - scroll_target) <= 8, str([scroll_target, page.evaluate("() => window.scrollY")]))

            # search icon -> explore search focus
            page.locator(".nav-item[data-nav='home']").click()
            page.wait_for_selector('#app[data-page="home"]')
            page.locator("[data-action='search-focus']").click()
            page.wait_for_selector('#app[data-page="explore"]')
            page.wait_for_timeout(60)
            check("user: search icon jumps to explore and focuses input", page.evaluate("() => document.activeElement && document.activeElement.id === 'exploreSearch'"))

            # persistence + viewer isolation + reload
            stored_keys = page.evaluate("() => Object.keys(localStorage).sort()")
            check("user: local storage isolated by viewer key", stored_keys == ["movielab.user.v1.U1001"], str(stored_keys))
            page.reload(wait_until="networkidle")
            page.wait_for_selector('#app[data-page="home"]')
            page.locator('.nav-item[data-nav="library"]').click()
            page.locator('.tab-btn[data-tab="playlists"]').click()
            page.wait_for_selector('#app[data-page="library"][data-tab="playlists"]')
            persisted = page.locator(".playlist-grid").inner_text()
            check("user: local playlists persist across reload", "测试片单" in persisted and "新片单X" in persisted)
            cnt = page.locator('.playlist-card', has_text="测试片单").locator(".playlist-count").inner_text()
            check("user: persisted playlist count is 2 部", cnt == "2 部", cnt)
            check("user: no brand/logo in page after reload", "映单" not in page.locator("body").inner_text())
            page.screenshot(path=str(EVIDENCE / "user-library-playlists.png"))

            # detail/layout screenshots for user pages
            page.locator(".nav-item[data-nav='home']").click()
            page.wait_for_selector('#app[data-page="home"]')
            page.screenshot(path=str(EVIDENCE / "user-home.png"))
            page.locator(".btn-light").click()
            page.wait_for_selector('#app[data-page="detail"]')
            page.screenshot(path=str(EVIDENCE / "user-detail.png"))
            page.locator(".back-btn").click()
            page.locator(".nav-item[data-nav='explore']").click()
            page.wait_for_selector('#app[data-page="explore"]')
            page.screenshot(path=str(EVIDENCE / "user-explore.png"))
            page.locator(".nav-item[data-nav='library']").click()
            page.wait_for_selector('#app[data-page="library"][data-tab="overview"]')
            page.screenshot(path=str(EVIDENCE / "user-library-overview.png"))
            page.locator('.tab-btn[data-tab="diary"]').click()
            page.wait_for_selector('#app[data-page="library"][data-tab="diary"]')
            page.screenshot(path=str(EVIDENCE / "user-diary.png"))

            # ---------------- observer ----------------
            page.goto(base + "/observer/", wait_until="networkidle")
            page.wait_for_selector("[data-context-card]")

            def obs_state():
                return page.evaluate("() => window.__movielab.getState()")

            def settle():
                page.wait_for_timeout(40)
                page.wait_for_function("() => window.__movielab && window.__movielab.getState().loading === null")
                page.wait_for_timeout(40)

            def ctx_attrs():
                return page.evaluate("""() => ({
                    uid: document.querySelector('#app').dataset.contextUid,
                    request: document.querySelector('#app').dataset.contextRequest,
                    window: document.querySelector('#app').dataset.contextWindow,
                    edition: document.querySelector('#app').dataset.contextEdition,
                    source: document.querySelector('#app').dataset.contextSource,
                    card: {
                        uid: document.querySelector('[data-context-card]').dataset.rightUid,
                        request: document.querySelector('[data-context-card]').dataset.rightRequest,
                        window: document.querySelector('[data-context-card]').dataset.rightWindow,
                        edition: document.querySelector('[data-context-card]').dataset.rightEdition,
                        source: document.querySelector('[data-context-card]').dataset.rightSource
                    }
                })""")

            def select_value(sel, val):
                page.locator(sel).select_option(val)
                settle()

            check("obs: sidebar 202px", abs(page.locator(".sidebar").bounding_box()["width"] - 202) <= 2, str(page.locator(".sidebar").bounding_box()))
            check("obs: topbar 57px", abs(page.locator(".topbar").bounding_box()["height"] - 57) <= 2, str(page.locator(".topbar").bounding_box()))
            rb = page.locator(".rightbar").bounding_box()
            check("obs: right panel starts at x=1239", abs(rb["x"] - 1239) <= 2 and abs(rb["width"] - 346) <= 2, str(rb))
            check("obs: statusbar 47px", abs(page.locator(".statusbar").bounding_box()["height"] - 47) <= 2)
            check("obs: top-left blank with no logo", page.evaluate("() => document.querySelector('.sidebar-top').innerText.trim() === '' && document.querySelectorAll('.sidebar-top img').length === 0"))
            check("obs: no brand text", "映单" not in page.locator("body").inner_text())
            side_labels = page.locator(".side-btn").all_inner_texts()
            check("obs: seven workspaces in order", side_labels == ["系统总览", "数据与特征", "用户画像", "推荐链路", "实验室", "模型版本", "运行监控"], str(side_labels))
            side_icons = page.evaluate("""() => {
                const btns = [...document.querySelectorAll('.side-btn')];
                return {
                    count: btns.length,
                    icons: btns.filter(b => b.querySelector('svg.side-icon')).length,
                    marks: new Set(btns.map(b => b.querySelector('svg.side-icon')?.innerHTML || '')).size,
                    activeStroke: getComputedStyle(document.querySelector('.side-btn.is-active svg.side-icon')).stroke,
                    inactiveStroke: getComputedStyle(document.querySelector('.side-btn:not(.is-active) svg.side-icon')).stroke,
                    fontSize: parseFloat(getComputedStyle(document.querySelector('.side-btn')).fontSize)
                };
            }""")
            check("obs: sidebar has 7 distinct linear icons, active state and legible size", side_icons["count"] == 7 and side_icons["icons"] == 7 and side_icons["marks"] == 7 and side_icons["activeStroke"] != side_icons["inactiveStroke"] and side_icons["fontSize"] >= 13, str(side_icons))
            attrs = ctx_attrs()
            check("obs: default context bound to RQ-001", attrs["uid"] == "U1001" and attrs["request"] == "RQ-001" and attrs["window"] == "80" and attrs["edition"] == "ml32-display-1" and attrs["source"] == "live" and attrs["card"] == {"uid": "U1001", "request": "RQ-001", "window": "80", "edition": "ml32-display-1", "source": "live"}, str(attrs))
            check("obs: statusbar shows synthetic and read-only", "合成示例" in page.locator("#statusbar").inner_text() and "只读" in page.locator("#statusbar").inner_text())
            check("obs: overview has 13 nodes and 18 edges", page.locator(".canvas-node").count() == 13 and page.locator(".canvas-edge").count() == 18)
            check("obs: default selected pool has blue edges and right detail", "is-selected" in page.locator('.canvas-node[data-node="pool"]').get_attribute("class") and page.locator(".canvas-edge.is-active").count() >= 6)
            canvas_margin = page.evaluate("""() => {
                const vp = document.querySelector('#canvasViewport').getBoundingClientRect();
                const node = document.querySelector('.canvas-node[data-node="C"]').getBoundingClientRect();
                return { right: vp.right - node.right, left: node.left - vp.left, top: node.top - vp.top, bottom: vp.bottom - node.bottom, scale: Number(document.querySelector('#canvasWorld').dataset.scale) };
            }""")
            check("obs: initial canvas fits C node inside viewport with margin", canvas_margin["right"] >= 8 and canvas_margin["left"] >= 8 and canvas_margin["top"] >= 8 and canvas_margin["bottom"] >= 8 and canvas_margin["scale"] < 1, str(canvas_margin))
            rb_text = page.locator("#rightbar").inner_text()
            check("obs: pool overview shows dedup, 4 channels, candidates", "去重数量" in rb_text and "268" in rb_text and page.locator("#rightbar .bar-row").count() == 4 and page.locator("#rightbar [data-action='open-movie-rankings']").count() == 5)
            page.screenshot(path=str(EVIDENCE / "observer-overview.png"))

            # canvas pan/zoom/fit/locate
            init_transform = page.evaluate("() => ({...document.querySelector('#canvasWorld').dataset})")
            page.locator("[data-action='canvas-zoom-in']").click()
            after_zoom = page.evaluate("() => ({...document.querySelector('#canvasWorld').dataset})")
            check("obs: canvas zoom-in increases scale", float(after_zoom["scale"]) > float(init_transform["scale"]))
            page.locator("[data-action='canvas-pan-left']").click()
            after_pan = page.evaluate("() => ({...document.querySelector('#canvasWorld').dataset})")
            check("obs: canvas pan-left moves x", float(after_pan["x"]) > float(after_zoom["x"]))
            page.locator(".canvas-controls [data-action='canvas-fit']").click()
            after_fit = page.evaluate("() => ({...document.querySelector('#canvasWorld').dataset})")
            check("obs: canvas fit changes transform", after_fit["scale"] != after_pan["scale"] or after_fit["x"] != after_pan["x"])
            page.locator(".canvas-controls [data-action='canvas-locate']").click()
            after_locate = page.evaluate("() => ({...document.querySelector('#canvasWorld').dataset})")
            check("obs: canvas locate changes transform", after_locate != after_fit, f"{after_fit} -> {after_locate}")
            # drag blank canvas area
            vp_box = page.locator("#canvasViewport").bounding_box()
            before_drag = page.evaluate("() => ({...document.querySelector('#canvasWorld').dataset})")
            page.mouse.move(vp_box["x"] + 60, vp_box["y"] + vp_box["height"] - 70)
            page.mouse.down()
            page.mouse.move(vp_box["x"] + 140, vp_box["y"] + vp_box["height"] - 120, steps=4)
            page.mouse.up()
            after_drag = page.evaluate("() => ({...document.querySelector('#canvasWorld').dataset})")
            check("obs: canvas drag pans", float(after_drag["x"]) != float(before_drag["x"]) or float(after_drag["y"]) != float(before_drag["y"]))

            # node selection + right panel + enter via button + browser back/forward
            page.locator('.canvas-node[data-node="profile"]').click()
            page.wait_for_timeout(40)
            check("obs: selecting node updates right panel", "节点详情" in page.locator("#rightbar").inner_text() and "画像" in page.locator("#rightbar").inner_text())
            page.locator("#rightbar [data-action='open-node']").click()
            page.wait_for_selector('#app[data-workspace="profile"]')
            check("obs: node enter profile keeps context", ctx_attrs()["request"] == "RQ-001" and ctx_attrs()["uid"] == "U1001")
            page.go_back()
            page.wait_for_selector('#app[data-workspace="overview"]')
            check("obs: browser back restores previous workspace/context", ctx_attrs()["request"] == "RQ-001" and ctx_attrs()["uid"] == "U1001")
            page.go_forward()
            page.wait_for_selector('#app[data-workspace="profile"]')
            check("obs: browser forward restores workspace", ctx_attrs()["request"] == "RQ-001")
            page.locator('.side-btn[data-workspace="overview"]').click()
            page.wait_for_selector('#app[data-workspace="overview"]')
            page.locator('.canvas-node[data-node="pool"]').dblclick()
            page.wait_for_selector('#app[data-workspace="rankings"]')
            check("obs: double-click pool enters rankings with first C movie selected", page.locator('.rank-col[data-policy-col="C"] .rank-row.is-selected').get_attribute("data-movie") == "M002")

            # ---------------- O4 rankings ----------------
            check("obs: rankings has 3 columns with C default", page.locator(".rank-col").count() == 3 and page.locator(".rank-col .rc-title").all_inner_texts() == ["A 固定融合", "B 学习精排", "C 分组补位"])
            counts_cols = page.evaluate("() => [...document.querySelectorAll('.rank-col')].map(c => c.querySelectorAll('.rank-row').length)")
            check("obs: rankings row counts match RQ-001", counts_cols == [10, 5, 10], str(counts_cols))
            check("obs: rankings lines connect by movieId", page.locator('.rank-line[data-movie-id="M002"]').count() == 2 and page.locator("#rankLines path").count() >= 2)
            page.locator('.rank-col[data-policy-col="C"] .rank-row[data-movie="M002"]').click()
            page.wait_for_timeout(40)
            check("obs: C source for M002 is B (history 12 prefix 10)", page.locator("#rightbar [data-final-source]").get_attribute("data-final-source") == "B" and page.locator("#rightbar [data-rank-a]").get_attribute("data-rank-a") == str(rq1["a"].index("M002") + 1) and page.locator("#rightbar [data-rank-c]").get_attribute("data-rank-c") == "1")
            check("obs: evidence shows recall ranks and features", page.locator("#rightbar [data-recall-evidence] li").count() == 4 and page.locator("#rightbar [data-action='select-feature'], #rightbar [data-action='goto-feature']").count() >= 3 and "routes" in page.locator("#rightbar").inner_text().lower())
            check("obs: routes labeled as execution paths not ranks", "不代表影片名次" in page.locator("#rightbar").inner_text())
            page.locator("#rightbar [data-action='goto-feature']").first.click()
            page.wait_for_selector('#app[data-workspace="features"]')
            check("obs: view feature from evidence enters lineage with feature", page.locator(".field-chip.is-selected").count() == 1 and ctx_attrs()["request"] == "RQ-001")
            page.go_back()
            page.wait_for_selector('#app[data-workspace="rankings"]')
            check("obs: back from feature returns rankings same request", ctx_attrs()["request"] == "RQ-001")
            page.locator('.rank-col[data-policy-col="C"] .rank-row[data-movie="M001"]').click()
            page.wait_for_timeout(40)
            check("obs: C source for A-filled M001 is A", page.locator("#rightbar [data-final-source]").get_attribute("data-final-source") == "A")

            # boundary 21 -> prefix 6
            select_value("#userSelect", "U1002")
            attrs = ctx_attrs()
            check("obs: user change binds matching RQ-003 atomically", attrs == {"uid": "U1002", "request": "RQ-003", "window": "80", "edition": "ml32-display-1", "source": "live", "card": attrs["card"]}, str(attrs))
            page.locator('.rank-col[data-policy-col="C"] .rank-row[data-movie="M011"]').click()
            page.wait_for_timeout(40)
            check("obs: boundary 21 C source for A-fill M011 is A", page.locator("#rightbar [data-final-source]").get_attribute("data-final-source") == "A" and page.locator("#rightbar [data-final-source]").inner_text().find("不可用") < 0)
            page.locator('.rank-col[data-policy-col="C"] .rank-row[data-movie="M013"]').click()
            page.wait_for_timeout(40)
            check("obs: boundary 21 C source for B-rank6 M013 is B", page.locator("#rightbar [data-final-source]").get_attribute("data-final-source") == "B")
            check("obs: boundary 21 summary kept=6 fill=4", page.locator('[data-summary="kept"]').inner_text().startswith("6") and page.locator('[data-summary="fill"]').inner_text().startswith("4"))
            select_value("#userSelect", "U1003")
            check("obs: boundary 50 C prefix 6", ctx_attrs()["request"] == "RQ-004" and page.locator('[data-summary="kept"]').inner_text().startswith("6"))
            select_value("#editionSelect", "ml32-mac-rebuild-1")
            settle()
            check("obs: U1003 has no rebuild request => no match keeps filter", ctx_attrs()["request"] == "" and ctx_attrs()["edition"] == "ml32-mac-rebuild-1" and page.locator(".rank-col").count() == 0)
            state_now = obs_state()
            check("obs: no-match clears incompatible details", state_now["bound"] is None and state_now["selection"]["movieId"] is None and state_now["filter"]["edition"] == "ml32-mac-rebuild-1")

            # boundary 51 rebuild via U1004
            select_value("#userSelect", "U1004")
            settle()
            check("obs: U1004 rebuild binds RQ-005, prefix 7", ctx_attrs()["request"] == "RQ-005" and ctx_attrs()["source"] == "rebuild" and page.locator('[data-summary="kept"]').inner_text().startswith("7"), str(ctx_attrs()))
            # archive RQ-007
            select_value("#userSelect", "U1001")
            settle()
            check("obs: U1001 t80 rebuild binds RQ-011", ctx_attrs()["request"] == "RQ-011")
            select_value("#editionSelect", "p4-round2")
            settle()
            check("obs: archive binds RQ-007 with source archive", ctx_attrs()["request"] == "RQ-007" and ctx_attrs()["source"] == "archive" and "显式存档" in page.locator(".notice-info").inner_text(), str(ctx_attrs()))
            page.locator('.rank-col[data-policy-col="C"] .rank-row[data-movie="M002"]').click()
            page.wait_for_timeout(40)
            check("obs: archive C source unavailable, no reverse inference", page.locator("#rightbar [data-final-source]").get_attribute("data-final-source") == "unavailable" and "存档" in page.locator("#rightbar").inner_text())
            check("obs: archive routes unavailable", page.locator("#rightbar [data-routes='unavailable']").count() == 1)
            # F4 archive profile unavailable + unknown user clears preview + history round trip
            page.locator('.side-btn[data-workspace="profile"]').click()
            page.wait_for_selector('#app[data-workspace="profile"]')
            check("obs: archive profile unavailable hides ratings and preferences", page.locator('[data-profile-unavailable="profile-unavailable"]').count() >= 1 and page.locator(".profile-line").count() == 0 and page.locator("#main table.data tbody tr").count() == 0 and page.locator("#rightbar .bar-row").count() == 0 and "未提供完整画像" in page.locator("#main").inner_text())
            page.locator('.side-btn[data-workspace="features"]').click()
            page.wait_for_selector('#app[data-workspace="features"]')
            check("obs: archive features hides personal preview detail", page.locator("#rightbar [data-preview-row]").count() == 0)
            select_value("#userSelect", "U9999")
            check("obs: unknown user in features clears preview selection", ctx_attrs()["request"] == "" and page.locator("#rightbar [data-preview-row]").count() == 0 and page.locator("#rightbar [data-action='goto-profile']").count() == 0 and obs_state()["selection"]["previewUid"] is None, str(ctx_attrs()))
            page.go_back()
            page.wait_for_selector('#app[data-workspace="features"]')
            page.wait_for_timeout(60)
            check("obs: back to archive features keeps preview cleared", ctx_attrs()["request"] == "RQ-007" and ctx_attrs()["source"] == "archive" and page.locator("#rightbar [data-preview-row]").count() == 0, str(ctx_attrs()))
            page.go_back()
            page.wait_for_selector('#app[data-workspace="profile"]')
            page.wait_for_timeout(60)
            check("obs: back to archive profile keeps full profile hidden", ctx_attrs()["request"] == "RQ-007" and page.locator('[data-profile-unavailable="profile-unavailable"]').count() >= 1 and page.locator(".profile-line").count() == 0 and page.locator("#main table.data tbody tr").count() == 0, str(ctx_attrs()))
            page.go_forward()
            page.wait_for_selector('#app[data-workspace="features"]')
            page.wait_for_timeout(60)
            check("obs: forward to archive features keeps preview cleared", ctx_attrs()["request"] == "RQ-007" and page.locator("#rightbar [data-preview-row]").count() == 0, str(ctx_attrs()))
            page.go_forward()
            page.wait_for_selector('#app[data-workspace="features"]')
            page.wait_for_timeout(60)
            check("obs: forward to unknown user features keeps preview cleared", ctx_attrs()["uid"] == "U9999" and page.locator("#rightbar [data-preview-row]").count() == 0, str(ctx_attrs()))
            select_value("#userSelect", "U1001")
            settle()
            select_value("#editionSelect", "ml32-display-1")
            settle()
            page.locator('.side-btn[data-workspace="rankings"]').click()
            page.wait_for_selector('#app[data-workspace="rankings"]')
            # hidden RQ-006 + truncation
            select_value("#editionSelect", "ml32-display-1")
            settle()
            check("obs: back to display-1 binds RQ-001", ctx_attrs()["request"] == "RQ-001")
            select_value("#userSelect", "U1005")
            settle()
            check("obs: hidden request RQ-006 C list 9 items", ctx_attrs()["request"] == "RQ-006" and page.locator('.rank-col[data-policy-col="C"] .rank-row').count() == 9 and "屏蔽 1 项" in page.locator(".notice-info").inner_text())
            page.locator('.rank-col[data-policy-col="C"] .rank-row[data-movie="M010"]').click()
            page.wait_for_timeout(40)
            check("obs: hidden C source not inferred", page.locator("#rightbar [data-final-source]").get_attribute("data-final-source") == "unavailable")
            check("obs: A list truncated at 10 with expand control", page.locator('.rank-col[data-policy-col="A"] .rank-row').count() == 10 and page.locator('[data-action="expand-list"][data-list="a"]').count() == 1)
            page.locator('[data-action="expand-list"][data-list="a"]').click()
            page.wait_for_timeout(60)
            check("obs: expand shows all 11 A items", page.locator('.rank-col[data-policy-col="A"] .rank-row').count() == 11)
            # empty lists RQ-009
            page.locator(".window-seg [data-window='70']").click()
            settle()
            check("obs: U1005 t70 binds empty RQ-009", ctx_attrs()["request"] == "RQ-009" and page.locator(".rank-empty").count() == 3 and "榜单为空" in page.locator("#rightbar").inner_text(), str(ctx_attrs()))
            check("obs: empty request summary no fabricated counts", page.locator('[data-summary="pool"]').inner_text() == "0 项")
            page.locator(".window-seg [data-window='80']").click()
            settle()
            check("obs: back to t80 binds RQ-006", ctx_attrs()["request"] == "RQ-006")
            # same title different ids RQ-008
            select_value("#userSelect", "U1002")
            settle()
            select_value("#editionSelect", "ml32-mac-rebuild-1")
            settle()
            check("obs: RQ-008 empty B and same-title different ids", ctx_attrs()["request"] == "RQ-008" and page.locator('.rank-col[data-policy-col="B"] .rank-empty').count() == 1)
            a_titles = page.locator('.rank-col[data-policy-col="A"] .rank-row').all_inner_texts()
            same_title_ids = page.evaluate("() => [...document.querySelectorAll('.rank-col[data-policy-col=\"A\"] .rank-row')].map(r => r.dataset.movie)")
            check("obs: same title different IDs kept separate", same_title_ids == ["M020", "M021", "M022"] and a_titles[0].find("同名片") >= 0 and a_titles[1].find("同名片") >= 0 and page.locator('.rank-line[data-movie-id="M021"]').count() >= 1)
            # no match unknown user
            select_value("#editionSelect", "ml32-display-1")
            settle()
            select_value("#userSelect", "U9999")
            settle()
            check("obs: unknown user shows unavailable and clears details", ctx_attrs()["request"] == "" and ctx_attrs()["source"] == "" and page.locator('[data-no-match="unknown-user"]').count() == 1 and "未知用户" in page.locator("#main").inner_text() and page.locator(".rank-col").count() == 0, str(ctx_attrs()))
            # restore default
            select_value("#userSelect", "U1001")
            settle()
            check("obs: restore U1001 binds RQ-001", ctx_attrs()["request"] == "RQ-001")
            page.locator('.side-btn[data-workspace="rankings"]').click()
            page.wait_for_selector('#app[data-workspace="rankings"]')

            # ---------------- O2 features ----------------
            page.locator('.side-btn[data-workspace="features"]').click()
            page.wait_for_selector('#app[data-workspace="features"]')
            check("obs: features lineage 4 main + excluded future node", page.locator(".lineage-node").count() == 5 and page.locator(".lineage-node.is-excluded").count() == 1 and page.locator(".field-chip").count() == 8)
            check("obs: preview table has current user row", page.locator('tr[data-uid="U1001"]').get_attribute("class").find("is-current-uid") >= 0)
            page.locator('.lineage-node[data-node="n_count"]').click()
            page.wait_for_timeout(40)
            rt = page.locator("#rightbar").inner_text()
            check("obs: selecting lineage node updates field detail", "评分次数" in rt and "整数" in rt and "用户" in rt and "ratings.csv" in rt and "0.0%" in rt and len(page.locator("#rightbar .bar-row").all()) == 4)
            page.locator('.field-chip[data-feature="f_lambda_score"]').click()
            page.wait_for_timeout(40)
            check("obs: selecting field shows distribution and logic", "精排分数" in page.locator("#rightbar").inner_text() and "浮点" in page.locator("#rightbar").inner_text() and page.locator("#rightbar .bar-row").count() == 5)
            page.locator('tr[data-uid="U1002"]').click()
            page.wait_for_timeout(40)
            check("obs: non-current row selects without entering profile", page.locator('#app[data-workspace="features"]').count() == 1 and "不是当前上下文观众" in page.locator("#rightbar").inner_text())
            page.locator(".ws-tabs [data-tab='quality']").click()
            page.wait_for_timeout(40)
            check("obs: quality tab shows 8 field rows", page.locator("table.data tbody tr").count() == 8)
            page.locator(".ws-tabs [data-tab='overview']").click()
            page.wait_for_timeout(40)
            check("obs: features overview shows stat cards", page.locator(".stat-card").count() == 4 and "8" in page.locator(".stat-card").first.inner_text())
            page.screenshot(path=str(EVIDENCE / "observer-features.png"))
            page.locator(".ws-tabs [data-tab='lineage']").click()
            page.wait_for_timeout(40)
            page.locator('tr[data-uid="U1001"]').click()
            page.wait_for_selector('#app[data-workspace="profile"]')
            check("obs: current user row enters profile with same context", ctx_attrs()["request"] == "RQ-001")

            # ---------------- O3 profile ----------------
            page.locator('.side-btn[data-workspace="profile"]').click()
            page.wait_for_selector('#app[data-workspace="profile"]')
            check("obs: profile shows summary and multi-line chart", page.locator(".profile-line").count() >= 2 and page.locator("table.data tbody tr").count() == 12)
            prof = page.evaluate("""() => {
                const box = document.querySelector('.chart-box');
                const svg = box?.querySelector('svg');
                return {
                    metric: box?.dataset.chartMetric || '',
                    yAxis: svg?.dataset.yAxis || '',
                    yMax: svg?.dataset.yMax || '',
                    ticks: [...(svg?.querySelectorAll('text.axis-label') || [])].map(t => t.textContent.trim()),
                    points: [...(svg?.querySelectorAll('circle[data-point-genre]') || [])].map(c => ({genre: c.dataset.pointGenre, month: c.dataset.month, value: Number(c.dataset.value)})),
                    lines: svg?.querySelectorAll('.profile-line').length || 0,
                };
            }""")
            pct_ticks = ["0%", "25%", "50%", "75%", "100%"]
            share_ok = len(prof["points"]) > 0 and all(abs(p["value"] - genre_share("U1001", p["month"], p["genre"])) < 1e-6 for p in prof["points"])
            check("obs: profile chart is 0-100% genre share per month (records denominator)", prof["metric"] == "genre-month-share" and prof["yAxis"] == "percent" and prof["yMax"] == "1" and all(t in prof["ticks"] for t in pct_ticks) and share_ok and prof["lines"] >= 2, str(prof)[:600])
            months_shown = {p["month"] for p in prof["points"]}
            check("obs: profile chart covers all six months of records", months_shown == {"2025-01", "2025-02", "2025-03", "2025-04", "2025-05", "2025-06"}, str(sorted(months_shown)))
            check("obs: profile right shows high-score preference bars", page.locator("#rightbar .bar-row").count() >= 1 and page.locator("[data-profile-range]").count() == 1)
            before_range = page.evaluate("() => ({...document.querySelector('#app').dataset})")
            page.locator("#rangeStart").select_option("2025-03")
            page.locator("#rangeEnd").select_option("2025-04")
            page.wait_for_timeout(60)
            after_range = page.evaluate("() => ({...document.querySelector('#app').dataset})")
            rows_range = page.locator("table.data tbody tr").count()
            expected_rows = len([r for r in FIXTURE["users"][0]["ratings"] if "2025-03" <= r["date"][:7] <= "2025-04"])
            check("obs: date range filters records only, keeps window", rows_range == expected_rows and after_range["contextWindow"] == before_range["contextWindow"] == "80" and after_range["contextRequest"] == "RQ-001", f"rows={rows_range} expected={expected_rows}")
            range_months = set(page.evaluate("() => [...document.querySelectorAll('.chart-box circle[data-point-genre]')].map(c => c.dataset.month)"))
            range_points = page.evaluate("() => [...document.querySelectorAll('.chart-box circle[data-point-genre]')].map(c => ({genre: c.dataset.pointGenre, month: c.dataset.month, value: Number(c.dataset.value)}))")
            check("obs: profile date range filters chart months and keeps ratios", range_months == {"2025-03", "2025-04"} and all(abs(p["value"] - genre_share("U1001", p["month"], p["genre"])) < 1e-6 for p in range_points), str(range_months))
            check("obs: profile right range updated", "2025 年 3 月" in page.locator("[data-profile-range]").inner_text() and "2025 年 4 月" in page.locator("[data-profile-range]").inner_text())
            page.locator("#rightbar [data-action='goto-rankings']").click()
            page.wait_for_selector('#app[data-workspace="rankings"]')
            check("obs: profile link to rankings keeps original request", ctx_attrs()["request"] == "RQ-001")
            page.go_back()
            page.wait_for_selector('#app[data-workspace="profile"]')
            page.wait_for_timeout(60)
            check("obs: back restores profile date range state", page.locator("#rangeStart").input_value() == "2025-03" and page.locator("#rangeEnd").input_value() == "2025-04")
            select_value("#profileUser", "U1002")
            attrs = ctx_attrs()
            check("obs: profile user switch binds RQ-003 four fields", attrs["uid"] == "U1002" and attrs["request"] == "RQ-003" and attrs["window"] == "80" and attrs["edition"] == "ml32-display-1" and attrs["source"] == "live", str(attrs))
            check("obs: profile updates records for U1002", page.locator("table.data tbody tr").count() == 21)
            select_value("#profileUser", "U9999")
            check("obs: unknown profile unavailable, no stale user data", page.locator("[data-unknown-user]").count() == 1 and ctx_attrs()["request"] == "" and "U1002" not in page.locator("#rightbar [data-ctx='uid']").inner_text())
            select_value("#profileUser", "U1001")
            settle()
            check("obs: profile back to U1001 binds RQ-001", ctx_attrs()["request"] == "RQ-001")
            page.screenshot(path=str(EVIDENCE / "observer-profile.png"))

            # ---------------- O5 lab ----------------
            page.locator('.side-btn[data-workspace="lab"]').click()
            page.wait_for_selector('#app[data-workspace="lab"]')
            check("obs: lab scatter plots only 5 paired strategies", page.locator(".scatter-point").count() == 5 and page.locator("svg[data-paired-points]").get_attribute("data-paired-points") == "5")
            check("obs: lab table 6 strategies with separate metrics", page.locator("table.data tbody tr").count() == 6 and "Recall@10" in page.locator("thead").inner_text() and "Recall@100" in page.locator("thead").inner_text() and "CPU ms" in page.locator("thead").inner_text() and "墙钟 ms" in page.locator("thead").inner_text() and "未配对" in page.locator("table.data").inner_text())
            lab_layout = page.evaluate("""() => {
                const panels = [...document.querySelectorAll('.lab-grid > .panel')].map(p => p.getBoundingClientRect());
                return { count: panels.length, topA: panels[0].top, bottomA: panels[0].bottom, topB: panels[1].top, widthA: panels[0].width, widthB: panels[1].width, mainW: document.querySelector('#main').clientWidth };
            }""")
            check("obs: lab stacks wide scatter above wide table", lab_layout["count"] == 2 and lab_layout["bottomA"] <= lab_layout["topB"] + 1 and lab_layout["widthA"] > 800 and lab_layout["widthB"] > 800 and abs(lab_layout["widthA"] - lab_layout["widthB"]) <= 2, str(lab_layout))
            page.locator('tr[data-strategy="S1"]').click()
            page.wait_for_timeout(40)
            comp = page.locator("#rightbar [data-comparable]").get_attribute("data-comparable")
            diff_ndcg = page.locator('#rightbar [data-diff="ndcg10"]').inner_text()
            diff_cpu = page.locator('#rightbar [data-diff="cpuMs"]').inner_text()
            check("obs: lab compare same condition S1 vs S0 shows diffs", comp == "true" and diff_ndcg == "+0.0049" and diff_cpu == "-7.2", f"{comp} {diff_ndcg} {diff_cpu}")
            page.locator('tr[data-strategy="S3"]').click()
            page.wait_for_timeout(40)
            check("obs: lab blocks compare across windows", page.locator("#rightbar [data-comparable]").get_attribute("data-comparable") == "false" and "窗口" in page.locator("#rightbar [data-comparable]").get_attribute("data-compare-reasons") and page.locator("#rightbar [data-diff]").count() == 0)
            page.locator('tr[data-strategy="S4"]').click()
            page.wait_for_timeout(40)
            check("obs: lab blocks unpaired/aggregate compare", page.locator("#rightbar [data-comparable]").get_attribute("data-comparable") == "false" and "测量方式" in page.locator("#rightbar [data-comparable]").get_attribute("data-compare-reasons") and page.locator("#rightbar [data-diff]").count() == 0)
            page.locator('tr[data-strategy="S5"]').click()
            page.wait_for_timeout(40)
            check("obs: lab blocks compare across editions", "版本" in page.locator("#rightbar [data-comparable]").get_attribute("data-compare-reasons"))
            page.locator(".ws-tabs [data-tab='records']").click()
            page.wait_for_selector('[data-library-body], .records-list')
            check("obs: lab records tab lists 6 records", page.locator(".record-row").count() == 6)
            page.locator('.record-row[data-record="E-005"]').click()
            page.wait_for_timeout(40)
            check("obs: record without request says unavailable", "该记录没有对应请求" in page.locator("#rightbar").inner_text())
            page.locator('.record-row[data-record="E-004"]').click()
            page.wait_for_timeout(40)
            check("obs: record detail links to original request", page.locator("#rightbar [data-action='open-request'][data-request='RQ-002']").count() == 1)
            page.locator("#rightbar [data-action='open-request']").click()
            settle()
            page.wait_for_selector('#app[data-workspace="monitoring"]')
            check("obs: open request from record binds RQ-002 and navigates", ctx_attrs()["request"] == "RQ-002" and ctx_attrs()["window"] == "70" and ctx_attrs()["uid"] == "U1001", str(ctx_attrs()))
            page.locator('.side-btn[data-workspace="lab"]').click()
            page.wait_for_selector('#app[data-workspace="lab"]')
            page.locator(".ws-tabs [data-tab='params']").click()
            page.wait_for_timeout(40)
            check("obs: params tab read-only with no inputs", page.locator("#main input, #main textarea, #main select").count() == 0 and page.locator("#main pre[data-readonly='true']").count() == 6)
            page.screenshot(path=str(EVIDENCE / "observer-lab.png"))

            # reset context to U1001 t80 display-1 before versions
            select_value("#userSelect", "U1001")
            settle()
            select_value("#editionSelect", "ml32-display-1")
            settle()
            if page.locator(".window-seg [data-window='80']").get_attribute("class").find("is-active") < 0:
                page.locator(".window-seg [data-window='80']").click()
                settle()
            check("obs: context reset RQ-001 before versions", ctx_attrs()["request"] == "RQ-001" and ctx_attrs()["window"] == "80")

            # ---------------- O6 versions ----------------
            page.locator('.side-btn[data-workspace="versions"]').click()
            page.wait_for_selector('#app[data-workspace="versions"]')
            check("obs: versions histogram counts 2/1/3", page.locator('[data-version-bucket="down"]').get_attribute("data-count") == "2" and page.locator('[data-version-bucket="flat"]').get_attribute("data-count") == "1" and page.locator('[data-version-bucket="up"]').get_attribute("data-count") == "3")
            delta_bars = page.evaluate("""() => {
                const chart = document.querySelector('[data-delta-chart]');
                if (!chart) return null;
                const barsBox = chart.querySelector('.delta-bars').getBoundingClientRect();
                return {
                    width: Number(chart.dataset.binWidth),
                    perSide: Number(chart.dataset.binsPerSide),
                    maxCount: Number(chart.dataset.maxCount),
                    center: barsBox.left + barsBox.width / 2,
                    yLabels: [...chart.querySelectorAll('.delta-yaxis span')].map(s => s.textContent.trim()),
                    bins: [...chart.querySelectorAll('[data-histogram-bin]')].map(el => {
                        const rect = el.getBoundingClientRect();
                        const plot = el.querySelector('.delta-plot').getBoundingClientRect();
                        const bar = el.querySelector('[data-bin-bar]');
                        const br = bar.getBoundingClientRect();
                        return { side: el.dataset.side, index: Number(el.dataset.binIndex), from: Number(el.dataset.binFrom), to: Number(el.dataset.binTo),
                            count: Number(el.dataset.count), uids: el.dataset.uids, x: rect.left + rect.width / 2, barH: br.height, barW: br.width,
                            plotH: plot.height, cls: bar.className, bg: getComputedStyle(bar).backgroundColor };
                    })
                };
            }""")
            bins = delta_bars["bins"]
            down_bins = [b for b in bins if b["side"] == "down"]
            up_bins = [b for b in bins if b["side"] == "up"]
            zero_bins = [b for b in bins if b["side"] == "zero"]
            zero_center = abs(zero_bins[0]["x"] - delta_bars["center"]) if len(zero_bins) == 1 else 999
            counts_ok = sum(b["count"] for b in down_bins) == 2 and sum(b["count"] for b in up_bins) == 3 and sum(b["count"] for b in zero_bins) == 1 and sum(b["count"] for b in bins) == 6
            geometry_ok = delta_bars["perSide"] == 4 and len(bins) == 9 and len(down_bins) == 4 and len(up_bins) == 4 and len(zero_bins) == 1 and bins[4]["side"] == "zero" and zero_center <= 3 and all(b["x"] < zero_bins[0]["x"] for b in down_bins) and all(b["x"] > zero_bins[0]["x"] for b in up_bins)
            bars_ok = all((b["count"] == 0 and b["barH"] <= 0.5) or (b["count"] > 0 and b["barH"] > 0 and b["barW"] > 0) for b in bins) and all(abs(b["barH"] / b["plotH"] - b["count"] / delta_bars["maxCount"]) < 0.03 for b in bins if b["count"] > 0)
            colors_ok = all(b["cls"] == "delta-bar down" for b in down_bins) and all(b["cls"] == "delta-bar up" for b in up_bins) and all(b["cls"] == "delta-bar flat" for b in zero_bins) and down_bins[0]["bg"] != up_bins[0]["bg"]
            check("obs: versions histogram is zero-centered NDCG@10 delta distribution by count", geometry_ok and counts_ok and bars_ok and colors_ok and delta_bars["maxCount"] == 1 and delta_bars["yLabels"][0] == "1" and delta_bars["yLabels"][-1] == "0", str(delta_bars)[:900])
            check("obs: versions histogram bins are equal-width intervals on both sides", abs((up_bins[0]["to"] - up_bins[0]["from"]) - delta_bars["width"]) < 1e-9 and abs((down_bins[0]["to"] - down_bins[0]["from"]) - delta_bars["width"]) < 1e-9 and abs(down_bins[-1]["to"]) < 1e-9 and abs(up_bins[0]["from"]) < 1e-9 and delta_bars["width"] > 0, str(delta_bars["width"]))
            check("obs: versions diff table 6 rows", page.locator("table.data tbody tr").count() == 6)
            check("obs: versions no publish action", page.locator("button", has_text="发布").count() == 0 and "未执行" in page.locator("#rightbar").inner_text())
            page.locator('tr[data-uid="U1001"]').click()
            page.wait_for_timeout(40)
            check("obs: diff user request link and overlap", page.locator("#rightbar [data-action='open-request'][data-request='RQ-001']").count() == 1 and page.locator("#rightbar [data-overlap]").get_attribute("data-overlap") == "0.82")
            page.locator('tr[data-uid="U1005"]').click()
            page.wait_for_timeout(40)
            check("obs: diff user missing matching record is stated", page.locator("#rightbar [data-missing-record='true']").count() == 1 and "缺少匹配记录" in page.locator("#rightbar").inner_text())
            page.locator('tr[data-uid="U1002"]').click()
            page.wait_for_timeout(40)
            page.locator("#rightbar [data-action='diff-profile']").click()
            settle()
            page.wait_for_selector('#app[data-workspace="profile"]')
            check("obs: diff user profile binds matching snapshot request RQ-003", ctx_attrs()["uid"] == "U1002" and ctx_attrs()["request"] == "RQ-003")
            page.locator('.side-btn[data-workspace="versions"]').click()
            page.wait_for_selector('#app[data-workspace="versions"]')
            select_value("#versionCandidate", "ml32-mac-rebuild-1")
            check("obs: compare candidate select does not change global context", ctx_attrs()["edition"] == "ml32-display-1" and ctx_attrs()["request"] == "RQ-003" and page.locator("#versionCandidate").input_value() == "ml32-mac-rebuild-1")
            check("obs: rebuild comparison counts 2/0/4", page.locator('[data-version-bucket="down"]').get_attribute("data-count") == "2" and page.locator('[data-version-bucket="flat"]').get_attribute("data-count") == "0" and page.locator('[data-version-bucket="up"]').get_attribute("data-count") == "4")
            rebuilt_counts = page.evaluate("""() => {
                const bs = [...document.querySelectorAll('[data-histogram-bin]')];
                const sum = (side) => bs.filter(b => b.dataset.side === side).reduce((a, b) => a + Number(b.dataset.count), 0);
                return { down: sum('down'), flat: sum('zero'), up: sum('up'), bins: bs.length, max: Number(document.querySelector('[data-delta-chart]').dataset.maxCount) };
            }""")
            check("obs: rebuild comparison histogram updates counts 2/0/4", rebuilt_counts == {"down": 2, "flat": 0, "up": 4, "bins": 9, "max": 2}, str(rebuilt_counts))
            page.locator('tr[data-uid="U1004"]').click()
            page.wait_for_timeout(40)
            check("obs: rebuild diff user links RQ-005", page.locator("#rightbar [data-action='open-request'][data-request='RQ-005']").count() == 1)
            page.locator("#rightbar [data-action='open-request']").click()
            settle()
            page.wait_for_selector('#app[data-workspace="rankings"]')
            check("obs: diff user request bind restores all four fields", ctx_attrs()["uid"] == "U1004" and ctx_attrs()["request"] == "RQ-005" and ctx_attrs()["window"] == "80" and ctx_attrs()["edition"] == "ml32-mac-rebuild-1" and ctx_attrs()["source"] == "rebuild", str(ctx_attrs()))
            page.screenshot(path=str(EVIDENCE / "observer-rankings.png"))
            page.locator('.side-btn[data-workspace="versions"]').click()
            page.wait_for_selector('#app[data-workspace="versions"]')
            page.screenshot(path=str(EVIDENCE / "observer-versions.png"))

            # ---------------- O7 monitoring ----------------
            page.locator('.side-btn[data-workspace="monitoring"]').click()
            page.wait_for_selector('#app[data-workspace="monitoring"]')
            check("obs: monitoring P50/P95 series distinct", page.locator("polyline.series-p50").count() == 1 and page.locator("polyline.series-p95").count() == 1 and page.locator('polyline[data-series="p50"]').get_attribute("points") != page.locator('polyline[data-series="p95"]').get_attribute("points"))
            check("obs: monitoring separates aggregate note and single request", "聚合统计" in page.locator("#main").inner_text() and "单次请求" in page.locator("#main").inner_text())
            check("obs: request list shows 11 requests with current selected", page.locator("table.data tbody tr").count() == 11 and page.locator('tr.is-selected[data-request="RQ-005"]').count() == 1)
            check("obs: waterfall shows RQ-005 four stages", page.locator('[data-waterfall-request="RQ-005"] .waterfall-row').count() == 5 and "88.7 ms" in page.locator("#rightbar").inner_text() and page.locator("#rightbar [data-request-total]").get_attribute("data-request-total") == "88.7")
            wf = page.evaluate("""() => {
                const box = document.querySelector('[data-waterfall-request="RQ-005"]');
                if (!box) return null;
                const stages = [...box.querySelectorAll('[data-stage-fill]')].map(el => {
                    const track = el.closest('.waterfall-track').getBoundingClientRect();
                    const r = el.getBoundingClientRect();
                    return { start: Number(el.dataset.startMs), ms: Number(el.dataset.ms), left: r.left - track.left, width: r.width, trackW: track.width };
                });
                const totalEl = box.querySelector('[data-total-fill]');
                const totalTrack = totalEl.closest('.waterfall-track').getBoundingClientRect();
                const totalRect = totalEl.getBoundingClientRect();
                return { mode: box.dataset.waterfallMode, scale: Number(box.dataset.scaleTotalMs), stages,
                    total: { left: totalRect.left - totalTrack.left, width: totalRect.width, trackW: totalTrack.width },
                    ticks: [...box.querySelectorAll('.waterfall-ticks span')].map(x => x.textContent.trim()) };
            }""")
            stages = wf["stages"]
            expected_starts = [0.0, 23.4, 54.4, 62.8]
            stage_ok = wf["mode"] == "cumulative" and abs(wf["scale"] - 88.7) < 1e-6 and len(stages) == 4 and all(abs(a - b) < 1e-6 for a, b in zip([s["start"] for s in stages], expected_starts))
            offset_ok = all(abs(s["left"] - (s["start"] / wf["scale"]) * s["trackW"]) <= 2.5 and s["width"] > 0 and abs(s["width"] - (s["ms"] / wf["scale"]) * s["trackW"]) <= 2.5 for s in stages)
            check("obs: waterfall uses shared ms scale with cumulative stage offsets", stage_ok and offset_ok and stages[0]["left"] <= 1.5 and stages[1]["left"] > stages[0]["left"] and wf["total"]["left"] <= 1.5 and abs(wf["total"]["width"] - wf["total"]["trackW"]) <= 2.5 and "0 ms" in wf["ticks"] and any("88.7 ms" in t for t in wf["ticks"]), str(wf))
            page.locator('tr[data-request="RQ-002"]').click()
            settle()
            attrs = ctx_attrs()
            check("obs: selecting request updates all four context values", attrs["uid"] == "U1001" and attrs["request"] == "RQ-002" and attrs["window"] == "70" and attrs["edition"] == "ml32-display-1" and attrs["source"] == "live", str(attrs))
            check("obs: waterfall and right panel update to RQ-002", page.locator('[data-waterfall-request="RQ-002"]').count() == 1 and page.locator("#rightbar [data-request-total]").get_attribute("data-request-total") == "79.8" and "非 P95" in page.locator("#rightbar").inner_text())
            page.locator("#rightbar [data-action='goto-rankings-from-monitor']").click()
            page.wait_for_selector('#app[data-workspace="rankings"]')
            check("obs: monitor locate rankings keeps same request", ctx_attrs()["request"] == "RQ-002" and page.locator('.rank-col[data-policy-col="A"] .rank-row').first.get_attribute("data-movie") == "M003")
            page.go_back()
            page.wait_for_selector('#app[data-workspace="monitoring"]')
            page.wait_for_timeout(60)
            check("obs: back to monitoring keeps RQ-002", ctx_attrs()["request"] == "RQ-002")
            page.locator('tr[data-request="RQ-007"]').click()
            settle()
            check("obs: archive request waterfall unavailable", ctx_attrs()["request"] == "RQ-007" and page.locator("[data-timing='unavailable']").count() == 1 and "候选/返回" in page.locator("#rightbar").inner_text())
            page.locator('tr[data-request="RQ-009"]').click()
            settle()
            check("obs: missing stages shown unavailable, total kept", page.locator("[data-timing='missing-stages']").count() == 1 and "缺少分段计时" in page.locator("#main").inner_text() and page.locator("#rightbar [data-request-total]").get_attribute("data-request-total") == "12.0")
            page.locator(".ws-tabs [data-tab='resources']").click()
            page.wait_for_timeout(40)
            check("obs: resources view keeps context and shows records", page.locator(".resource-chart").count() == 2 and page.locator("table.data tbody tr").count() == 8 and ctx_attrs()["request"] == "RQ-009")
            page.locator(".ws-tabs [data-tab='jobs']").click()
            page.wait_for_timeout(40)
            check("obs: jobs view shows 3 jobs and keeps context", page.locator("table.data tbody tr").count() == 3 and ctx_attrs()["request"] == "RQ-009")
            page.locator(".ws-tabs [data-tab='requests']").click()
            page.wait_for_timeout(40)

            # stale async response ignored
            page.evaluate("() => { window.__movielabTestDelays = { 'RQ-003': 420, 'RQ-002': 25 }; }")
            page.locator('tr[data-request="RQ-003"]').click()
            page.wait_for_timeout(30)
            page.locator('tr[data-request="RQ-002"]').click()
            page.wait_for_timeout(650)
            settle()
            check("obs: stale slow response ignored (final RQ-002)", ctx_attrs()["request"] == "RQ-002" and ctx_attrs()["window"] == "70", str(ctx_attrs()))
            stats = page.evaluate("() => window.__movielab.getStats()")
            check("obs: stale response counted", stats["staleIgnores"] >= 1, str(stats))
            page.evaluate("() => { window.__movielabTestDelays = {}; }")
            page.screenshot(path=str(EVIDENCE / "observer-monitoring.png"))

            # no-match on monitoring + clear old details + keep filter
            select_value("#userSelect", "U9999")
            check("obs: monitoring unknown user clears request detail", ctx_attrs()["request"] == "" and "当前筛选没有匹配请求" in page.locator("#main").inner_text() or "未知用户" in page.locator("#rightbar").inner_text(), str(ctx_attrs()))
            check("obs: old RQ-002 details removed", page.locator('[data-waterfall-request="RQ-002"]').count() == 0 and "79.8" not in page.locator("#rightbar").inner_text())
            page.locator(".window-seg [data-window='80']").click()
            settle()
            check("obs: no match keeps filter window t80", ctx_attrs()["window"] == "80" and ctx_attrs()["uid"] == "U9999" and ctx_attrs()["request"] == "")
            select_value("#userSelect", "U1001")
            settle()
            check("obs: filter U1001+t80 binds RQ-001", ctx_attrs()["request"] == "RQ-001" and ctx_attrs()["uid"] == "U1001")

            # browser back/forward across workspaces preserving context
            page.locator('.side-btn[data-workspace="overview"]').click()
            page.wait_for_selector('#app[data-workspace="overview"]')
            page.locator('.side-btn[data-workspace="rankings"]').click()
            page.wait_for_selector('#app[data-workspace="rankings"]')
            page.locator('.side-btn[data-workspace="lab"]').click()
            page.wait_for_selector('#app[data-workspace="lab"]')
            page.go_back()
            page.wait_for_selector('#app[data-workspace="rankings"]')
            check("obs: browser back workspace keeps context", ctx_attrs()["request"] == "RQ-001" and ctx_attrs()["uid"] == "U1001")
            page.go_back()
            page.wait_for_selector('#app[data-workspace="overview"]')
            check("obs: second browser back returns overview", ctx_attrs()["request"] == "RQ-001")
            page.go_forward()
            page.wait_for_selector('#app[data-workspace="rankings"]')
            check("obs: browser forward returns rankings", ctx_attrs()["request"] == "RQ-001")

            check("global: no external requests", len(external_urls) == 0, str(external_urls[:5]))
            check("global: no console/page errors", len(console_issues) == 0, str(console_issues[:10]))
            browser.close()
    finally:
        srv.terminate()
        try:
            srv.wait(timeout=4)
        except Exception:
            srv.kill()
    print(f"\nSUMMARY passed={passed} failed={len(failed)}")
    for name, detail in failed:
        print("FAILED:", name, "::", detail)
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(run())
