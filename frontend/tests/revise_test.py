#!/usr/bin/env python3
"""Independent regression checks for revision F1-F6.

Covers: strict data-source failure (no synthetic fallback), shared snapshot
context binding and ambiguity, local-state persistence with missing catalogue
metadata and viewer isolation, live server single-ask projection, archive /
unknown-user detail clearing, licensed local assets, and the offline
ml32-mac-rebuild-1 snapshot contract tool. Synthetic/public data only.
"""
import base64
import copy
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
REPO = ROOT.parent
FIXTURE = json.loads((ROOT / "fixtures" / "synthetic-snapshot.json").read_text(encoding="utf-8"))
EVIDENCE = Path(os.environ.get("MOVIELAB_EVIDENCE_DIR") or (Path(tempfile.gettempdir()) / "movielab-revise-evidence"))
EVIDENCE.mkdir(parents=True, exist_ok=True)
TMP = Path(tempfile.mkdtemp(prefix="movielab-revise-"))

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


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


def variant(mutator):
    data = copy.deepcopy(FIXTURE)
    data["synthetic"] = False
    data["label"] = "合成契约测试快照（非真实模型输出）"
    mutator(data)
    return data


def start_server(args, port=None, wrapper=None, env_extra=None):
    port = port or find_free_port()
    script = wrapper or (ROOT / "serve.py")
    cmd = [sys.executable, str(script), "--port", str(port), *args]
    env = os.environ.copy()
    if env_extra:
        env.update(env_extra)
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, cwd=str(REPO), env=env)
    line = proc.stdout.readline().strip()
    if not line.startswith("serving"):
        proc.terminate()
        raise RuntimeError(f"server failed to start: {line}")
    return {"proc": proc, "port": port, "base": f"http://127.0.0.1:{port}"}


def stop_server(server):
    proc = server["proc"]
    proc.terminate()
    try:
        proc.wait(timeout=4)
    except Exception:
        proc.kill()


def run_blocked(args):
    proc = subprocess.run([sys.executable, str(ROOT / "serve.py"), *args],
                          capture_output=True, text=True, timeout=15, cwd=str(REPO))
    return proc.returncode, (proc.stdout + proc.stderr).strip()


def context_attrs(page):
    return page.evaluate("""() => {
        const card = document.querySelector('[data-context-card]');
        return card ? {uid: card.dataset.rightUid, request: card.dataset.rightRequest, window: card.dataset.rightWindow,
                       edition: card.dataset.rightEdition, source: card.dataset.rightSource} : null;
    }""")


def settle(page, ms=80):
    page.wait_for_timeout(ms)


def main():
    invalid_snapshot_cases = []
    bad_missing = variant(lambda d: d.pop("requests", None))
    invalid_snapshot_cases.append(("missing requests", bad_missing))
    bad_empty = variant(lambda d: d.__setitem__("requests", []))
    invalid_snapshot_cases.append(("empty requests", bad_empty))
    bad_no_id = variant(lambda d: d["requests"][0].pop("requestId"))
    invalid_snapshot_cases.append(("missing requestId", bad_no_id))
    bad_dup_id = variant(lambda d: d["requests"].append({**copy.deepcopy(d["requests"][0]), "uid": "U1002"}))
    invalid_snapshot_cases.append(("duplicate requestId", bad_dup_id))
    bad_archive = variant(lambda d: next(r for r in d["requests"] if r["requestId"] == "RQ-007").__setitem__("profileAvailable", True))
    invalid_snapshot_cases.append(("archive profile flag", bad_archive))
    bad_edition = variant(lambda d: next(r for r in d["requests"] if r["requestId"] == "RQ-001").__setitem__("edition", "ml32-mac-rebuild-1"))
    invalid_snapshot_cases.append(("source/edition mismatch", bad_edition))

    for idx, (name, data) in enumerate(invalid_snapshot_cases):
        path = write_json(TMP / ("invalid-" + str(idx) + ".json"), data)
        code, out = run_blocked(["--engine", "snapshot", "--snapshot-file", str(path)])
        check(f"server: snapshot validation blocks {name}", code == 2 and '"status": "blocked"' in out and '"reason": "ValueError"' in out, f"{code} {out}")

    # Variant fixtures for F2 and F3
    snap_defaults = variant(lambda d: d.update({
        "viewer": "U1001",
        "contextDefaults": {"uid": "U1001", "requestId": "RQ-002", "window": 70, "edition": "ml32-display-1", "source": "live"},
    }))
    p_defaults = write_json(TMP / "defaults.json", snap_defaults)
    snap_mismatch = variant(lambda d: d.update({
        "viewer": "U1001",
        "contextDefaults": {"uid": "U1001", "requestId": "RQ-001", "window": 70, "edition": "ml32-display-1", "source": "live"},
    }))
    p_mismatch = write_json(TMP / "mismatch.json", snap_mismatch)
    snap_ambiguous = variant(lambda d: (d["requests"].append({**copy.deepcopy(d["requests"][0]), "requestId": "RQ-012"}), d.update({
        "viewer": "U1001",
        "contextDefaults": {"uid": "U1001", "window": 80, "edition": "ml32-display-1", "source": "live"},
    })))
    p_ambiguous = write_json(TMP / "ambiguous.json", snap_ambiguous)
    snap_missing_movie = variant(lambda d: (d.__setitem__("movies", [m for m in d["movies"] if m["movieId"] != "M001"]), d.update({
        "viewer": "U1001",
        "contextDefaults": {"uid": "U1001", "requestId": "RQ-001", "window": 80, "edition": "ml32-display-1", "source": "live"},
    })))
    p_missing_movie = write_json(TMP / "missing-movie.json", snap_missing_movie)
    snap_second_viewer = variant(lambda d: d.update({
        "viewer": "U1002",
        "contextDefaults": {"uid": "U1002", "requestId": "RQ-003", "window": 80, "edition": "ml32-display-1", "source": "live"},
    }))
    p_second_viewer = write_json(TMP / "second-viewer.json", snap_second_viewer)
    snap_blocked_missing = variant(lambda d: (next(r for r in d["requests"] if r["requestId"] == "RQ-006").pop("blockedInfoAvailable"), d.update({
        "viewer": "U1005",
        "contextDefaults": {"uid": "U1005", "requestId": "RQ-006", "window": 80, "edition": "ml32-display-1", "source": "live"},
    })))
    p_blocked_missing = write_json(TMP / "blocked-missing.json", snap_blocked_missing)
    snap_blocked_null = variant(lambda d: (next(r for r in d["requests"] if r["requestId"] == "RQ-006").__setitem__("blockedInfoAvailable", None), d.update({
        "viewer": "U1005",
        "contextDefaults": {"uid": "U1005", "requestId": "RQ-006", "window": 80, "edition": "ml32-display-1", "source": "live"},
    })))
    p_blocked_null = write_json(TMP / "blocked-null.json", snap_blocked_null)

    servers = []
    browser = None
    try:
        # ---------------- F1: server + browser failure handling ----------------
        s_syn = start_server(["--engine", "synthetic"])
        servers.append(s_syn)
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True, args=["--no-sandbox", "--disable-dev-shm-usage", "--disable-gpu", "--ignore-certificate-errors"])
            ctx = browser.new_context(viewport={"width": 1585, "height": 992})
            page = ctx.new_page()
            seen = []
            page.on("request", lambda req: seen.append(req.url))
            page.route("**/api/info", lambda route: route.fulfill(status=503, content_type="text/plain", body="down"))
            page.goto(s_syn["base"] + "/user/", wait_until="networkidle")
            page.wait_for_selector(".error-card")
            user_text = page.locator("body").inner_text()
            check("f1: user shows explicit unavailable on /api/info 503", "HTTP 503" in user_text and "不会加载合成示例" in user_text and page.locator(".rec-card").count() == 0 and not page.locator("#syntheticBadge").is_visible(), user_text[:200])
            check("f1: user 503 never requests synthetic fixture", all("synthetic-snapshot.json" not in u for u in seen), str(seen[:5]))
            page2 = ctx.new_page()
            seen2 = []
            page2.on("request", lambda req: seen2.append(req.url))
            page2.route("**/api/info", lambda route: route.fulfill(status=503, content_type="text/plain", body="down"))
            page2.goto(s_syn["base"] + "/observer/", wait_until="networkidle")
            page2.wait_for_selector(".error-card")
            obs_text = page2.locator("body").inner_text()
            check("f1: observer shows explicit unavailable on /api/info 503", "HTTP 503" in obs_text and page2.locator(".canvas-node").count() == 0 and all("synthetic-snapshot.json" not in u for u in seen2), obs_text[:200])
            page2.close()

            # data-source module direct failure modes
            page.unroute("**/api/info")
            page.goto(s_syn["base"] + "/user/", wait_until="networkidle")
            page.wait_for_selector('#app[data-page="home"]')
            ds_cases = page.evaluate("""async () => {
                const mod = await import('/shared/data-source.js');
                const cases = {};
                const run = async (name, handler) => {
                    const calls = [];
                    try {
                        const ds = await mod.createDataSource(async (url) => {
                            calls.push(String(url));
                            return await handler(String(url));
                        });
                        cases[name] = { ok: true, calls, mode: ds.mode, synthetic: ds.synthetic, requests: ds.snapshot?.requests?.length ?? null };
                    } catch (e) {
                        cases[name] = { ok: false, calls, error: String(e.message || e) };
                    }
                };
                await run('http503', () => new Response('down', { status: 503 }));
                await run('network', () => { throw new Error('net down'); });
                await run('badjson', () => new Response('not-json', { status: 200 }));
                await run('missingmode', () => new Response(JSON.stringify({}), { status: 200 }));
                await run('unknownmode', () => new Response(JSON.stringify({ mode: 'weird' }), { status: 200 }));
                await run('snapshot_missing_requests', (url) => new Response(JSON.stringify(url.includes('/api/info') ? { mode: 'snapshot' } : {}), { status: 200 }));
                await run('synthetic_ok', (url) => new Response(JSON.stringify(url.includes('/api/info') ? { mode: 'synthetic' } : { requests: [] }), { status: 200 }));
                return cases;
            }""")
            for key in ("http503", "network", "badjson", "missingmode", "unknownmode", "snapshot_missing_requests"):
                case = ds_cases[key]
                check(f"f1: data-source rejects {key} without fixture fallback", (not case["ok"]) and all("synthetic-snapshot.json" not in u for u in case["calls"]), str(case))
            check("f1: data-source only enters synthetic on explicit mode", ds_cases["synthetic_ok"]["ok"] and ds_cases["synthetic_ok"]["synthetic"] is True and ds_cases["synthetic_ok"]["mode"] == "synthetic", str(ds_cases["synthetic_ok"]))
            ctx.close()

            # ---------------- F2: explicit contextDefaults and no fallback ----------------
            s_def = start_server(["--engine", "snapshot", "--snapshot-file", str(p_defaults)])
            servers.append(s_def)
            ctx = browser.new_context(viewport={"width": 1585, "height": 992})
            obs = ctx.new_page()
            obs.goto(s_def["base"] + "/observer/", wait_until="networkidle")
            obs.wait_for_selector("[data-context-card]")
            attrs = context_attrs(obs)
            rq2 = next(r for r in FIXTURE["requests"] if r["requestId"] == "RQ-002")
            check("f2: observer binds explicit requestId RQ-002 with t70", attrs == {"uid": "U1001", "request": "RQ-002", "window": "70", "edition": "ml32-display-1", "source": "live"}, str(attrs))
            obs.locator('.side-btn[data-workspace="rankings"]').click()
            obs.wait_for_selector('.rank-col[data-policy-col="C"] .rank-row')
            obs_ids = obs.evaluate("() => [...document.querySelectorAll('.rank-col[data-policy-col=\"C\"] .rank-row')].map(x => x.dataset.movie)")
            check("f2: observer rankings C matches RQ-002", obs_ids == rq2["c"], f"{obs_ids} vs {rq2['c']}")
            user = ctx.new_page()
            user.goto(s_def["base"] + "/user/", wait_until="networkidle")
            user.wait_for_selector('#app[data-page="home"]')
            user_ids = user.evaluate("() => [...document.querySelectorAll('#recRow .rec-card')].map(x => x.dataset.movie)")
            check("f2: user binds same explicit request RQ-002 C list", user_ids == rq2["c"] and user_ids[:3] == ["M005", "M003", "M009"], str(user_ids))
            check("f2: user hero matches RQ-002 first movie", user.locator("#hero .hero-title").inner_text().strip() == "雾中车站" and "雾中车站" in user.locator('.rec-card[data-movie="M005"]').inner_text())
            check("f2: snapshot is not marked synthetic", user.locator("#syntheticBadge").inner_text().strip() == "本机快照" and "合成示例" not in user.locator("body").inner_text())
            ctx.close()

            # contradictory contextDefaults: requestId RQ-001 with window t70
            s_mis = start_server(["--engine", "snapshot", "--snapshot-file", str(p_mismatch)])
            servers.append(s_mis)
            ctx = browser.new_context(viewport={"width": 1585, "height": 992})
            obs = ctx.new_page()
            obs.goto(s_mis["base"] + "/observer/", wait_until="networkidle")
            obs.wait_for_selector('[data-no-match="default-mismatch"]')
            attrs = context_attrs(obs)
            check("f2: contradictory contextDefaults reports default-mismatch and does not borrow RQ-002", attrs["request"] == "" and obs.locator('[data-no-match="default-mismatch"]').count() == 1 and obs.locator(".canvas-node").count() == 13, str(attrs))
            user = ctx.new_page()
            user.goto(s_mis["base"] + "/user/", wait_until="networkidle")
            user.wait_for_selector('#app[data-page="home"]')
            check("f2: user contradictory context shows no request and no cards", user.locator(".rec-card").count() == 0 and "没有匹配的请求" in user.locator("#app").inner_text())
            ctx.close()

            # ambiguous same uid/window/edition requests without explicit requestId
            s_amb = start_server(["--engine", "snapshot", "--snapshot-file", str(p_ambiguous)])
            servers.append(s_amb)
            ctx = browser.new_context(viewport={"width": 1585, "height": 992})
            obs = ctx.new_page()
            obs.goto(s_amb["base"] + "/observer/", wait_until="networkidle")
            obs.wait_for_selector('[data-no-match="ambiguous-request"]')
            attrs = context_attrs(obs)
            check("f2: ambiguous multi-request reports ambiguous-request", attrs["request"] == "" and obs.locator('[data-no-match="ambiguous-request"]').count() == 1, str(attrs))
            user = ctx.new_page()
            user.goto(s_amb["base"] + "/user/", wait_until="networkidle")
            user.wait_for_selector('#app[data-page="home"]')
            check("f2: user ambiguous context refuses to pick first row", user.locator(".rec-card").count() == 0 and "没有匹配的请求" in user.locator("#app").inner_text())
            ctx.close()

            # ---------------- F3: missing movie metadata + local persistence ----------------
            port3 = find_free_port()
            s_f3 = start_server(["--engine", "snapshot", "--snapshot-file", str(p_missing_movie)], port=port3)
            servers.append(s_f3)
            ctx = browser.new_context(viewport={"width": 1585, "height": 992})
            user = ctx.new_page()
            user.goto(s_f3["base"] + "/user/", wait_until="networkidle")
            user.wait_for_selector('#app[data-page="home"]')
            check("f3: missing catalogue movie shown honestly on home", "片名不可用" in user.locator('.rec-card[data-movie="M001"] .rec-title').inner_text() and user.locator('.rec-card[data-movie="M001"] .media-placeholder').count() == 1)
            user.locator('.rec-card[data-movie="M001"]').click()
            user.wait_for_selector('#app[data-page="detail"][data-movie="M001"]')
            user.locator('.detail-actions [data-action="toggle-want"]').click()
            user.locator('.detail-actions [data-action="open-watched"]').click()
            user.wait_for_selector(".modal")
            user.locator("#modalDate").fill("2025-07-04")
            user.locator(".star-btn[data-star='5']").click()
            user.locator("#modalReview").fill("缺片待补记录")
            user.locator("[data-action='save-watched']").click()
            user.wait_for_selector(".modal", state="detached")
            user.locator('.detail-actions [data-action="open-more"]').click()
            user.wait_for_selector("#moreMenu")
            user.locator("#moreMenu [data-action='more-new-playlist']").click()
            user.wait_for_selector("#modalName")
            user.locator("#modalName").fill("缺片片单")
            user.locator("[data-action='save-playlist']").click()
            user.wait_for_selector(".modal", state="detached")
            user.locator('.nav-item[data-nav="library"]').click()
            user.wait_for_selector('#app[data-page="library"][data-tab="overview"]')
            check("f3: want and watched keep missing-catalogue movie locally", user.locator('.want-grid .want-main[data-movie="M001"]').count() == 1 and user.locator('.watched-card .watched-main[data-movie="M001"]').count() == 1)
            stored = user.evaluate("() => JSON.parse(localStorage.getItem('movielab.user.v1.U1001'))")
            check("f3: stored local state retains M001 in want, watched, playlists", "M001" in stored.get("want", []) and "M001" in stored.get("watched", {}) and any("M001" in pl.get("movieIds", []) for pl in stored.get("playlists", [])), str(stored))
            user.reload(wait_until="networkidle")
            user.wait_for_selector('#app[data-page="home"]')
            user.locator('.nav-item[data-nav="library"]').click()
            user.wait_for_selector('#app[data-page="library"][data-tab="overview"]')
            check("f3: reload keeps want and watched for missing movie", user.locator('.want-grid .want-main[data-movie="M001"]').count() == 1 and user.locator('.watched-card .watched-main[data-movie="M001"]').count() == 1)
            user.locator('.tab-btn[data-tab="diary"]').click()
            user.wait_for_selector('#app[data-page="library"][data-tab="diary"]')
            check("f3: diary keeps missing-catalogue entry after reload", user.locator('.diary-row[data-diary-movie="M001"]').count() == 1 and "缺片待补记录" in user.locator('.diary-row[data-diary-movie="M001"]').inner_text())
            user.locator('.tab-btn[data-tab="playlists"]').click()
            user.wait_for_selector('#app[data-page="library"][data-tab="playlists"]')
            pl_card = user.locator('.playlist-card', has_text="缺片片单")
            check("f3: playlist with missing movie persists after reload", pl_card.count() == 1 and pl_card.locator(".playlist-count").inner_text() == "1 部")
            pl_card.locator(".playlist-main").click()
            user.wait_for_selector(".playlist-detail")
            check("f3: playlist detail shows honest placeholder for missing movie", user.locator('.playlist-movie-card .playlist-movie-main[data-movie="M001"]').count() == 1 and "片名不可用" in user.locator(".playlist-detail").inner_text())
            user.locator(".back-inline").click()
            user.wait_for_selector(".playlist-grid")

            # switch viewer on the same origin (same port)
            stop_server(s_f3)
            s_view2 = start_server(["--engine", "snapshot", "--snapshot-file", str(p_second_viewer)], port=port3)
            servers.append(s_view2)
            user.reload(wait_until="networkidle")
            user.wait_for_selector('#app[data-page="home"]')
            user.locator('.nav-item[data-nav="library"]').click()
            user.wait_for_selector('#app[data-page="library"][data-tab="overview"]')
            check("f3: switching viewer shows isolated empty library", user.locator(".want-card").count() == 0 and user.locator(".watched-card").count() == 0 and "缺片片单" not in user.locator(".library-body").inner_text())
            keys = user.evaluate("() => Object.keys(localStorage).sort()")
            check("f3: local storage keeps separate viewer keys", "movielab.user.v1.U1001" in keys, str(keys))
            stop_server(s_view2)
            s_f3 = start_server(["--engine", "snapshot", "--snapshot-file", str(p_missing_movie)], port=port3)
            servers.append(s_f3)
            user.reload(wait_until="networkidle")
            user.wait_for_selector('#app[data-page="home"]')
            user.locator('.nav-item[data-nav="library"]').click()
            user.wait_for_selector('#app[data-page="library"][data-tab="overview"]')
            check("f3: switching back restores original viewer state", user.locator('.want-grid .want-main[data-movie="M001"]').count() == 1 and user.locator('.watched-card .watched-main[data-movie="M001"]').count() == 1)
            ctx.close()

            # ---------------- F2/F3/F6 live single-ask shared projection ----------------
            fake_dir = TMP / "fake-live"
            fake_dir.mkdir(parents=True, exist_ok=True)
            ask_log = fake_dir / "asks.log"
            wrapper = fake_dir / "live_wrapper.py"
            wrapper.write_text("""import contextlib, os, sys, types
from pathlib import Path
sys.path.insert(0, os.environ["ML_FRONTEND"])
def session(**params):
    def ask(uid, hidden, preview=False):
        with open(os.environ["ML_ASK_LOG"], "a", encoding="utf-8") as fh:
            fh.write(f"{uid}|{params.get('window')}|{params.get('mode')}\\n")
        return types.SimpleNamespace(
            source="live", edition="ml32-display-1", window=params.get("window", 80),
            execution=params.get("mode", "base") or "base",
            routes={"W": "base", "D": "base", "S": "base", "T": "base"},
            a=("M001", "M002", "M003"), b=("M002", "M001"), c=("M001", "M002", "M003"))
    return contextlib.nullcontext(ask)
mod = types.ModuleType("movie_engine")
mod.session = session
sys.modules["movie_engine"] = mod
import serve
raise SystemExit(serve.main(sys.argv[1:]))
""", encoding="utf-8")
            cat_dir = fake_dir / "catalogue"
            cat_dir.mkdir()
            (cat_dir / "movies.csv").write_text("movieId,title,genres\nM001,Catalog15 (2015),剧情|悬疑\nM002,Catalog2 (2016),剧情\nM003,Catalog3 (2017),喜剧\n", encoding="utf-8")
            (fake_dir / "inst").mkdir()
            (fake_dir / "scratch").mkdir()
            s_live = start_server(
                ["--engine", "live", "--installation", str(fake_dir / "inst"), "--scratch", str(fake_dir / "scratch"),
                 "--window", "80", "--mode", "base", "--catalogue", str(cat_dir), "--uid", "1001"],
                wrapper=wrapper,
                env_extra={"ML_FRONTEND": str(ROOT), "ML_ASK_LOG": str(ask_log)},
            )
            servers.append(s_live)
            ctx = browser.new_context(viewport={"width": 1585, "height": 992})
            user = ctx.new_page()
            user_requests = []
            user.on("request", lambda req: user_requests.append(req.url))
            user.goto(s_live["base"] + "/user/", wait_until="networkidle")
            user.wait_for_selector('#app[data-page="home"]')
            check("f6-live: catalogue title/year reaches user page", "Catalog15" in user.locator("#hero .hero-title").inner_text() and "2015" in user.locator("#hero .hero-meta").inner_text() and "合成示例" not in user.locator("body").inner_text())
            obs = ctx.new_page()
            obs_requests = []
            obs.on("request", lambda req: obs_requests.append(req.url))
            obs.goto(s_live["base"] + "/observer/", wait_until="networkidle")
            obs.wait_for_selector("[data-context-card]")
            attrs = context_attrs(obs)
            check("f2-live: observer reads shared projection request", attrs["uid"] == "1001" and attrs["request"] == "local:live:80:ml32-display-1:1001" and attrs["source"] == "live" and attrs["window"] == "80", str(attrs))
            check("f3-live: observer sees same catalogue title", "Catalog15" in obs.locator("#rightbar").inner_text())
            ask_lines = ask_log.read_text(encoding="utf-8").strip().splitlines() if ask_log.exists() else []
            check("f2-live: both pages share one ask (no page /api/ask)", len(ask_lines) == 1 and not any("/api/ask" in u for u in user_requests + obs_requests), f"asks={ask_lines} user={user_requests[:5]} obs={obs_requests[:5]}")
            with urllib.request.urlopen(s_live["base"] + "/api/projection", timeout=5) as resp:
                projection = json.loads(resp.read().decode("utf-8"))
            check("f2-live: projection exposes one shared record and movies", len(projection["requests"]) == 1 and projection["requests"][0]["requestId"] == attrs["request"] and any(m["movieId"] == "M001" for m in projection["movies"]), str(projection["requests"][0]["requestId"]))
            ask_lines = ask_log.read_text(encoding="utf-8").strip().splitlines()
            check("f2-live: re-reading projection does not re-ask", len(ask_lines) == 1, str(ask_lines))
            # local want across live reload
            user.locator(".btn-round[data-action='toggle-want']").click()
            user.locator('.nav-item[data-nav="library"]').click()
            user.wait_for_selector('#app[data-page="library"][data-tab="overview"]')
            check("f3-live: want added from live home appears once", user.locator(".want-card").count() == 1)
            user.reload(wait_until="networkidle")
            user.wait_for_selector('#app[data-page="home"]')
            user.locator('.nav-item[data-nav="library"]').click()
            user.wait_for_selector('#app[data-page="library"][data-tab="overview"]')
            check("f3-live: live local want persists across reload", user.locator(".want-card").count() == 1 and "Catalog15" in user.locator(".want-grid").inner_text())
            # live catalogue metadata must allow detail watched + playlist actions
            user.locator('.nav-item[data-nav="home"]').click()
            user.wait_for_selector('#app[data-page="home"]')
            user.locator('.rec-card[data-movie="M002"]').click()
            user.wait_for_selector('#app[data-page="detail"][data-movie="M002"]')
            user.locator('.detail-actions [data-action="open-watched"]').click()
            user.wait_for_selector(".modal")
            user.locator("#modalDate").fill("2025-08-05")
            user.locator(".star-btn[data-star='4']").click()
            user.locator("#modalReview").fill("实时片目记录")
            user.locator("[data-action='save-watched']").click()
            user.wait_for_selector(".modal", state="detached")
            user.locator('.detail-actions [data-action="open-more"]').click()
            user.wait_for_selector("#moreMenu")
            user.locator("#moreMenu [data-action='more-new-playlist']").click()
            user.wait_for_selector("#modalName")
            user.locator("#modalName").fill("实时片单")
            user.locator("[data-action='save-playlist']").click()
            user.wait_for_selector(".modal", state="detached")
            user.locator('.nav-item[data-nav="library"]').click()
            user.wait_for_selector('#app[data-page="library"][data-tab="overview"]')
            check("f3-live: detail watched saves live catalogue movie", user.locator('.watched-card .watched-main[data-movie="M002"]').count() == 1 and "Catalog2" in user.locator(".watched-grid").inner_text() and "请选择影片" not in user.locator("body").inner_text())
            user.locator('.tab-btn[data-tab="diary"]').click()
            user.wait_for_selector('#app[data-page="library"][data-tab="diary"]')
            check("f3-live: diary shows live movie record", user.locator('.diary-row[data-diary-movie="M002"]').count() == 1 and "实时片目记录" in user.locator('.diary-row[data-diary-movie="M002"]').inner_text())
            user.locator('.tab-btn[data-tab="playlists"]').click()
            user.wait_for_selector('#app[data-page="library"][data-tab="playlists"]')
            live_pl = user.locator('.playlist-card', has_text="实时片单")
            check("f3-live: new playlist from live detail has one movie", live_pl.count() == 1 and live_pl.locator(".playlist-count").inner_text() == "1 部", live_pl.inner_text() if live_pl.count() else "missing")
            # observer explicit live ask for another uid uses one POST, updates projection
            obs.locator('.side-btn[data-workspace="monitoring"]').click()
            obs.wait_for_selector("#liveUidInput")
            obs.locator("#liveUidInput").fill("1002")
            obs.locator("[data-action='load-live-request']").click()
            obs.wait_for_function("() => document.querySelector('[data-context-card]').dataset.rightRequest === 'local:live:80:ml32-display-1:1002'")
            ask_lines = ask_log.read_text(encoding="utf-8").strip().splitlines()
            check("f2-live: observer explicit load uses one ask per new selector", len(ask_lines) == 2 and ask_lines[1].startswith("1002|80|base"), str(ask_lines))
            obs.locator("[data-action='load-live-request']").click()
            settle(obs)
            ask_lines = ask_log.read_text(encoding="utf-8").strip().splitlines()
            check("f2-live: repeated load of same selector reuses projection", len(ask_lines) == 2, str(ask_lines))
            ctx.close()

            # ---------------- F6: licensed local assets ----------------
            assets_dir = TMP / "assets"
            (assets_dir / "M002").mkdir(parents=True)
            png = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAusB9Y9Z9ZkAAAAASUVORK5CYII=")
            for name in ("card.png", "hero.png", "detail.png", "theme.png", "still0.png", "still1.png", "still2.png"):
                (assets_dir / "M002" / name).write_bytes(png)
            manifest = {
                "M002": {
                    "card": "M002/card.png", "hero": "M002/hero.png", "detail": "M002/detail.png", "theme": "M002/theme.png",
                    "stills": ["M002/still0.png", "M002/still1.png", "M002/still2.png"],
                },
                "M004": {"card": "M004/missing.png"},
            }
            write_json(assets_dir / "assets.json", manifest)
            snap_assets = variant(lambda d: d.update({
                "viewer": "U1001",
                "contextDefaults": {"uid": "U1001", "requestId": "RQ-001", "window": 80, "edition": "ml32-display-1", "source": "live"},
            }))
            p_assets = write_json(TMP / "assets-snapshot.json", snap_assets)
            s_assets = start_server(["--engine", "snapshot", "--snapshot-file", str(p_assets), "--assets", str(assets_dir)])
            servers.append(s_assets)
            ctx = browser.new_context(viewport={"width": 1585, "height": 992})
            user = ctx.new_page()
            user.goto(s_assets["base"] + "/user/", wait_until="networkidle")
            user.wait_for_selector('#app[data-page="home"]')
            hero_src = user.locator('.hero-media img[data-art="local"]').get_attribute("src") or ""
            card_src = user.locator('.rec-card[data-movie="M002"] .rec-media img[data-art="local"]').get_attribute("src") or ""
            check("f6-assets: home hero and card use local licensed assets by movieId", "/api/asset/M002/hero" in hero_src and "/api/asset/M002/card" in card_src and "合成示例" not in (user.locator('.hero-media img').get_attribute("alt") or ""), f"{hero_src} {card_src}")
            check("f6-assets: missing asset slot and unmanifested movie keep placeholders", user.locator('.rec-card[data-movie="M004"] .media-placeholder').count() == 1 and user.locator('.rec-card[data-movie="M004"] img').count() == 0 and user.locator('.rec-card[data-movie="M005"] .media-placeholder').count() == 1 and user.locator('[data-art="synthetic"]').count() == 0)
            user.locator('.rec-card[data-movie="M002"]').click()
            user.wait_for_selector('#app[data-page="detail"][data-movie="M002"]')
            detail_src = user.locator('.detail-hero img[data-art="local"]').get_attribute("src") or ""
            still_srcs = user.evaluate("() => [...document.querySelectorAll('.stills-grid .still img[data-art=\"local\"]')].map(x => x.getAttribute('src'))")
            check("f6-assets: detail and three stills use local assets", "/api/asset/M002/detail" in detail_src and len(still_srcs) == 3 and all("/api/asset/M002/still" in s for s in still_srcs), f"{detail_src} {still_srcs}")
            user.locator('.nav-item[data-nav="explore"]').click()
            user.wait_for_selector('#app[data-page="explore"]')
            theme_src = user.locator('.theme-card').first.locator('img[data-art="local"]').get_attribute("src") or ""
            check("f6-assets: explore theme uses local theme asset", "/api/asset/M002/theme" in theme_src, theme_src)
            with urllib.request.urlopen(s_assets["base"] + "/api/asset/M002/card", timeout=5) as resp:
                body = resp.read()
                ctype = resp.headers.get("Content-Type", "")
            check("f6-assets: asset endpoint serves explicit local image", resp.status == 200 and ctype == "image/png" and len(body) == len(png), f"{resp.status} {ctype} {len(body)}")
            missing_status = None
            try:
                urllib.request.urlopen(s_assets["base"] + "/api/asset/M004/card", timeout=5)
            except urllib.error.HTTPError as exc:
                missing_status = exc.code
            check("f6-assets: missing manifest file returns 404 placeholder", missing_status == 404, str(missing_status))
            ctx.close()
            bad_manifest = {"M002": {"card": "../escape.png"}}
            bad_manifest_path = write_json(TMP / "bad-assets.json", bad_manifest)
            code, out = run_blocked(["--engine", "snapshot", "--snapshot-file", str(p_assets), "--assets", str(assets_dir), "--asset-manifest", str(bad_manifest_path)])
            check("f6-assets: path escape manifest is refused", code == 2 and "escapes assets directory" in out, f"{code} {out}")

            # ---------------- F6: offline rebuild snapshot contract tool ----------------
            ask_jsonl = TMP / "asks.jsonl"
            ask_jsonl.write_text("\n".join([
                json.dumps({"uid": "1001", "source": "rebuild", "edition": "ml32-mac-rebuild-1", "window": 80, "execution": "base", "routes": {"W": "base", "D": "base", "S": "base", "T": "base"}, "a": ["M001", "M002"], "b": ["M002", "M001"], "c": ["M002", "M001"]}, ensure_ascii=False),
                json.dumps({"uid": "1002", "source": "rebuild", "edition": "ml32-mac-rebuild-1", "window": 70, "execution": "all", "routes": {"W": "all", "D": "base", "S": "base", "T": "base"}, "a": ["M001", "M003"], "b": ["M003"], "c": ["M003"]}, ensure_ascii=False),
            ]) + "\n", encoding="utf-8")
            rebuild_cat = TMP / "rebuild-cat"
            rebuild_cat.mkdir()
            (rebuild_cat / "movies.csv").write_text("movieId,title,genres\nM001,Catalog15 (2015),剧情|悬疑\nM002,Catalog2 (2016),剧情\nM003,Catalog3 (2017),喜剧\n", encoding="utf-8")
            rebuild_out = TMP / "rebuild-snapshot.json"
            tool = subprocess.run([sys.executable, str(ROOT / "tools" / "make_rebuild_snapshot.py"), "--ask-output", str(ask_jsonl), "--catalogue", str(rebuild_cat), "--out", str(rebuild_out)], capture_output=True, text=True, timeout=20, cwd=str(REPO))
            check("f6-rebuild: tool builds validated minimal snapshot", tool.returncode == 0 and rebuild_out.exists() and '"edition": "ml32-mac-rebuild-1"' in tool.stdout, tool.stdout + tool.stderr)
            rebuild_data = json.loads(rebuild_out.read_text(encoding="utf-8"))
            check("f6-rebuild: snapshot keeps rebuild source/edition and minimal fields", rebuild_data["contextDefaults"] == {"uid": "1001", "requestId": "local:rebuild:80:ml32-mac-rebuild-1:1001", "window": 80, "edition": "ml32-mac-rebuild-1", "source": "rebuild"} and all(r["source"] == "rebuild" and r["edition"] == "ml32-mac-rebuild-1" and r["profileAvailable"] is False for r in rebuild_data["requests"]) and len(rebuild_data["movies"]) == 3, str(rebuild_data["contextDefaults"]))
            s_rebuild = start_server(["--engine", "snapshot", "--snapshot-file", str(rebuild_out)])
            servers.append(s_rebuild)
            ctx = browser.new_context(viewport={"width": 1585, "height": 992})
            user = ctx.new_page()
            user.goto(s_rebuild["base"] + "/user/", wait_until="networkidle")
            user.wait_for_selector('#app[data-page="home"]')
            check("f6-rebuild: user page reads rebuild snapshot with title and badge", user.locator("#hero .hero-title").inner_text().strip() == "Catalog2" and "2016" in user.locator("#hero .hero-meta").inner_text() and "本机重建快照" in user.locator("#syntheticBadge").inner_text())
            obs = ctx.new_page()
            obs.goto(s_rebuild["base"] + "/observer/", wait_until="networkidle")
            obs.wait_for_selector("[data-context-card]")
            attrs = context_attrs(obs)
            check("f6-rebuild: observer binds rebuild snapshot context", attrs["request"] == "local:rebuild:80:ml32-mac-rebuild-1:1001" and attrs["edition"] == "ml32-mac-rebuild-1" and attrs["source"] == "rebuild", str(attrs))
            obs.locator('.side-btn[data-workspace="rankings"]').click()
            obs.wait_for_selector('.rank-col[data-policy-col="C"] .rank-row')
            obs_c = obs.evaluate("() => [...document.querySelectorAll('.rank-col[data-policy-col=\"C\"] .rank-row')].map(x => x.dataset.movie)")
            check("f6-rebuild: three ordered lists render from the same rebuild request", obs_c == ["M002", "M001"] and obs.locator('.rank-col[data-policy-col="A"] .rank-row').count() == 2, str(obs_c))
            obs.locator('.side-btn[data-workspace="profile"]').click()
            obs.wait_for_selector('#app[data-workspace="profile"]')
            check("f6-rebuild: minimal snapshot does not fabricate profile", obs.locator('[data-profile-unavailable="profile-unavailable"]').count() >= 1 and obs.locator(".profile-line").count() == 0 and obs.locator("#main table.data tbody tr").count() == 0)
            ctx.close()
            bad_ask = TMP / "bad-asks.jsonl"
            bad_ask.write_text(json.dumps({"uid": "1001", "source": "rebuild", "edition": "ml32-display-1", "window": 80, "execution": "base", "routes": {}, "a": ["M001"], "b": [], "c": []}) + "\n", encoding="utf-8")
            bad_out = TMP / "bad-rebuild.json"
            tool_bad = subprocess.run([sys.executable, str(ROOT / "tools" / "make_rebuild_snapshot.py"), "--ask-output", str(bad_ask), "--out", str(bad_out)], capture_output=True, text=True, timeout=20, cwd=str(REPO))
            check("f6-rebuild: tool refuses ml32-display-1 mixed into rebuild", tool_bad.returncode == 2 and "ml32-display-1" in tool_bad.stdout and not bad_out.exists(), tool_bad.stdout + tool_bad.stderr)

            # ---------------- F4 hidden-request C source evidence boundary ----------------
            for label, snapshot_path in (("missing", p_blocked_missing), ("null", p_blocked_null)):
                s_blocked = start_server(["--engine", "snapshot", "--snapshot-file", str(snapshot_path)])
                servers.append(s_blocked)
                ctx = browser.new_context(viewport={"width": 1585, "height": 992})
                page = ctx.new_page()
                page.goto(s_blocked["base"] + "/observer/", wait_until="networkidle")
                page.wait_for_selector("[data-context-card]")
                page.locator('.side-btn[data-workspace="rankings"]').click()
                page.wait_for_selector('.rank-col[data-policy-col="C"] .rank-row')
                page.locator('.rank-col[data-policy-col="C"] .rank-row[data-movie="M004"]').click()
                settle(page, 80)
                src_b = page.locator("#rightbar [data-final-source]").get_attribute("data-final-source")
                page.locator('.rank-col[data-policy-col="C"] .rank-row[data-movie="M010"]').click()
                settle(page, 80)
                src_a = page.locator("#rightbar [data-final-source]").get_attribute("data-final-source")
                check(f"f4: blocked request with {label} blockedInfoAvailable never infers C source", context_attrs(page)["request"] == "RQ-006" and src_b == "unavailable" and src_a == "unavailable" and "不由屏蔽后名次反推" in page.locator("#rightbar").inner_text(), f"{src_b} {src_a}")
                ctx.close()

            # ---------------- F4 archive profile + unknown user detail clearing (synthetic server) ----------------
            ctx = browser.new_context(viewport={"width": 1585, "height": 992})
            page = ctx.new_page()
            page.goto(s_syn["base"] + "/observer/", wait_until="networkidle")
            page.wait_for_selector("[data-context-card]")
            page.locator("#editionSelect").select_option("p4-round2")
            settle(page, 120)
            check("f4: archive RQ-007 bound", context_attrs(page)["request"] == "RQ-007" and context_attrs(page)["source"] == "archive", str(context_attrs(page)))
            page.locator('.side-btn[data-workspace="profile"]').click()
            page.wait_for_selector('#app[data-workspace="profile"]')
            check("f4: archive profile hides 12 ratings and preference bars", page.locator('[data-profile-unavailable="profile-unavailable"]').count() >= 1 and page.locator(".profile-line").count() == 0 and page.locator("#main table.data tbody tr").count() == 0 and page.locator("#rightbar .bar-row").count() == 0 and "12 条" not in page.locator("#main").inner_text())
            page.locator('.side-btn[data-workspace="features"]').click()
            page.wait_for_selector('#app[data-workspace="features"]')
            check("f4: archive features hides U1001 preview row", page.locator("#rightbar [data-preview-row]").count() == 0)
            page.locator("#userSelect").select_option("U9999")
            settle(page, 120)
            state = page.evaluate("() => window.__movielab.getState()")
            check("f4: unknown U9999 clears bound and preview selection", context_attrs(page)["request"] == "" and state["selection"]["previewUid"] is None and page.locator("#rightbar [data-preview-row]").count() == 0 and page.locator("#rightbar [data-action='goto-profile']").count() == 0)
            page.go_back()
            page.wait_for_selector('#app[data-workspace="features"]')
            settle(page, 100)
            check("f4: history back to archive features keeps preview cleared", context_attrs(page)["request"] == "RQ-007" and page.locator("#rightbar [data-preview-row]").count() == 0)
            page.go_back()
            page.wait_for_selector('#app[data-workspace="profile"]')
            settle(page, 100)
            check("f4: history back to archive profile remains unavailable", context_attrs(page)["request"] == "RQ-007" and page.locator('[data-profile-unavailable="profile-unavailable"]').count() >= 1 and page.locator("#main table.data tbody tr").count() == 0)
            page.go_forward()
            page.wait_for_selector('#app[data-workspace="features"]')
            settle(page, 100)
            page.go_forward()
            page.wait_for_selector('#app[data-workspace="features"]')
            settle(page, 100)
            check("f4: history forward restores unknown user without stale U1001 preview", context_attrs(page)["uid"] == "U9999" and page.locator("#rightbar [data-preview-row]").count() == 0)
            ctx.close()
            browser.close()
            browser = None
    finally:
        if browser is not None:
            try:
                browser.close()
            except Exception:
                pass
        for server in servers:
            try:
                if server["proc"].poll() is None:
                    stop_server(server)
            except Exception:
                pass
    print(f"\nSUMMARY passed={passed} failed={len(failed)}")
    for name, detail in failed:
        print("FAILED:", name, "::", detail)
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
