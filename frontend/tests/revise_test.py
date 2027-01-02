#!/usr/bin/env python3
"""Independent regression checks for revisions F1-F8 and viewer identity boundary.

Covers: strict data-source failure (no synthetic fallback), shared snapshot
context binding and ambiguity, local-state persistence with missing catalogue
metadata and viewer isolation, live server single-ask projection, archive /
unknown-user detail clearing, licensed local assets, the offline
ml32-mac-rebuild-1 collector/snapshot contract tools, hidden-request cache
isolation, and the O3/O6/O7 revision chart contracts. Synthetic/public data only.
"""
import base64
import copy
import hashlib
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


def get_json(url):
    with urllib.request.urlopen(url, timeout=5) as resp:
        return resp.status, json.loads(resp.read().decode("utf-8"))


def post_json(url, payload):
    req = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"),
                                 headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8")
        try:
            return exc.code, json.loads(body)
        except Exception:
            return exc.code, {"raw": body}


def fixture_genre_share(data, uid, month, genre):
    movies = {m["movieId"]: m for m in data["movies"]}
    user = next(u for u in data["users"] if u["uid"] == uid)
    rows = [r for r in user["ratings"] if r["date"][:7] == month]
    if not rows:
        return None
    hit = sum(1 for r in rows if genre in movies[r["movieId"]]["genres"])
    return hit / len(rows)


def collector_stub_checks():
    fake_repo = TMP / "collector-repo"
    for name in ("research", "adaptive", "roles", "stability", "discovery"):
        (fake_repo / name).mkdir(parents=True, exist_ok=True)
    research = fake_repo / "research"
    (research / "movie_engine.py").write_text("\n".join([
        "import os, types",
        "",
        "def validate(uid, hidden):",
        "    values = tuple(hidden)",
        "    if any(type(x) is not int or not 0 < x < 2**31 for x in (uid, *values)):",
        "        raise ValueError('invalid identifier')",
        "    return frozenset(values)",
        "",
        "def projector(worker, index, window, edition, catalogue, *, source='live'):",
        "    def ask(uid, hidden, preview=False):",
        "        hidden_text = ','.join(map(str, sorted(hidden)))",
        "        with open(os.environ['COLLECTOR_ASK_LOG'], 'a', encoding='utf-8') as fh:",
        "            fh.write(f'{uid}|{window}|{edition}|{source}|{preview}|{hidden_text}\\n')",
        "        return types.SimpleNamespace(",
        "            source=source, edition=edition, window=window, execution=worker.mode,",
        "            routes={'W': 'base', 'D': 'base', 'S': 'base', 'T': 'base'},",
        "            a=(101, 102, 103), b=(103, 102), c=(103, 101))",
        "    return ask",
    ]) + "\n", encoding="utf-8")
    (research / "replay_preflight.py").write_text("DISPLAY = None\n", encoding="utf-8")
    (research / "unified.py").write_text("\n".join([
        "import os",
        "from pathlib import Path",
        "",
        "VERSION = 'ml32-display-1'",
        "STORE = Path(os.environ['COLLECTOR_STORE'])",
        "EXPECTED = STORE / 'mac-display.json'",
        "",
        "def required(window):",
        "    return ['index.bin']",
        "",
        "class Index:",
        "    def __init__(self, window, version, pin, root):",
        "        self.window = window",
        "        self.version = version",
        "        self.pin = pin",
        "        self.root = root",
        "",
        "class Worker:",
        "    def __init__(self, index, mode):",
        "        self.index = index",
        "        self.mode = mode",
    ]) + "\n", encoding="utf-8")
    (research / "loader_guard.py").write_text("\n".join([
        "from contextlib import contextmanager",
        "",
        "@contextmanager",
        "def stage(repo, scratch, pin, files):",
        "    yield scratch",
    ]) + "\n", encoding="utf-8")
    store = fake_repo / "store"
    store.mkdir()
    pins = {"80": {"edition": "ml32-mac-rebuild-1", "files": ["index.bin"]}}
    candidate = store / "mac-candidate.json"
    candidate.write_text(json.dumps(pins), encoding="utf-8")
    digest = hashlib.sha256(candidate.read_bytes()).hexdigest()
    ml32 = fake_repo / "ml32"
    ml32.mkdir()
    tmpd = fake_repo / "tmp"
    tmpd.mkdir()
    ask_log = fake_repo / "collector-asks.log"
    out = fake_repo / "asks.jsonl"
    env = os.environ.copy()
    env.update({"COLLECTOR_STORE": str(store), "COLLECTOR_ASK_LOG": str(ask_log),
                "ML32": str(ml32), "TMPDIR": str(tmpd)})
    tool = ROOT / "tools" / "collect_rebuild_asks.py"
    proc = subprocess.run([sys.executable, str(tool), "--digest", digest, "--window", "80",
                           "--uid", "1001", "--uid", "1001", "--uid", "1002", "--out", str(out)],
                          capture_output=True, text=True, timeout=30, cwd=str(fake_repo), env=env)
    try:
        report = json.loads(proc.stdout.strip().splitlines()[-1]) if proc.stdout.strip() else {}
    except Exception:
        report = {}
    check("f6-collector: actual main runs to completion and reports 2 requests", proc.returncode == 0 and report.get("status") == "ok" and report.get("requests") == 2 and out.exists(), proc.stdout + proc.stderr)
    lines = [json.loads(line) for line in out.read_text(encoding="utf-8").splitlines() if line.strip()] if out.exists() else []
    check("f6-collector: non-empty valid uids are written once each and deduplicated", [r["uid"] for r in lines] == ["1001", "1002"], str(lines))
    check("f6-collector: JSONL carries rebuild metadata and single ordered lists", len(lines) == 2 and all(r["source"] == "rebuild" and r["edition"] == "ml32-mac-rebuild-1" and r["window"] == 80 and r["execution"] == "base" and r["routes"]["W"] == "base" and r["a"] == ["101", "102", "103"] and r["b"] == ["103", "102"] and r["c"] == ["103", "101"] for r in lines), str(lines))
    ask_lines = ask_log.read_text(encoding="utf-8").splitlines() if ask_log.exists() else []
    check("f6-collector: one ask per unique uid, preview false, empty hidden", len(ask_lines) == 2 and ask_lines[0].startswith("1001|80|ml32-mac-rebuild-1|rebuild|False|") and ask_lines[1].startswith("1002|80|ml32-mac-rebuild-1|rebuild|False|"), str(ask_lines))
    empty_out = fake_repo / "empty.jsonl"
    proc_empty = subprocess.run([sys.executable, str(tool), "--digest", digest, "--window", "80", "--out", str(empty_out)],
                                capture_output=True, text=True, timeout=30, cwd=str(fake_repo), env=env)
    check("f6-collector: empty uid input is blocked before writing", proc_empty.returncode == 2 and '"status": "blocked"' in proc_empty.stdout and not empty_out.exists(), proc_empty.stdout + proc_empty.stderr)
    cat = fake_repo / "cat"
    cat.mkdir()
    (cat / "movies.csv").write_text("movieId,title,genres\n101,Movie 101 (2001),剧情\n102,Movie 102 (2002),喜剧\n103,Movie 103 (2003),悬疑\n", encoding="utf-8")
    snap = fake_repo / "rebuild-snapshot.json"
    conv = subprocess.run([sys.executable, str(ROOT / "tools" / "make_rebuild_snapshot.py"), "--ask-output", str(out),
                           "--catalogue", str(cat), "--viewer", "1001", "--out", str(snap)],
                          capture_output=True, text=True, timeout=30, cwd=str(REPO))
    check("f6-collector: JSONL converts to validated minimal snapshot", conv.returncode == 0 and snap.exists(), conv.stdout + conv.stderr)
    if snap.exists():
        data = json.loads(snap.read_text(encoding="utf-8"))
        check("f6-collector: minimal snapshot keeps rebuild source, viewer and catalogue titles", data["contextDefaults"] == {"uid": "1001", "requestId": "local:rebuild:80:ml32-mac-rebuild-1:1001", "window": 80, "edition": "ml32-mac-rebuild-1", "source": "rebuild"} and len(data["requests"]) == 2 and all(r["source"] == "rebuild" and r["edition"] == "ml32-mac-rebuild-1" and r["profileAvailable"] is False and r["hiddenCount"] == 0 for r in data["requests"]) and {m["movieId"]: m["title"] for m in data["movies"]} == {"101": "Movie 101", "102": "Movie 102", "103": "Movie 103"}, str(data.get("contextDefaults")))


def main():
    collector_stub_checks()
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
    snap_identity_uid = variant(lambda d: d.update({
        "viewer": "U1001",
        "contextDefaults": {"uid": "U1002", "requestId": "RQ-003", "window": 80, "edition": "ml32-display-1", "source": "live"},
    }))
    p_identity_uid = write_json(TMP / "identity-uid.json", snap_identity_uid)
    snap_identity_uid_only = variant(lambda d: d.update({
        "viewer": "U1001",
        "contextDefaults": {"uid": "U1002", "window": 80, "edition": "ml32-display-1", "source": "live"},
    }))
    p_identity_uid_only = write_json(TMP / "identity-uid-only.json", snap_identity_uid_only)
    snap_identity_request = variant(lambda d: d.update({
        "viewer": "U1001",
        "contextDefaults": {"requestId": "RQ-003", "window": 80, "edition": "ml32-display-1", "source": "live"},
    }))
    p_identity_request = write_json(TMP / "identity-request.json", snap_identity_request)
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

            # ---------------- Identity boundary: viewer vs request uid ----------------
            for label, path, needle in (
                ("contextDefaults uid conflicts with viewer", p_identity_uid, "contextDefaults uid conflicts with viewer"),
                ("contextDefaults uid-only conflicts with viewer", p_identity_uid_only, "contextDefaults uid conflicts with viewer"),
                ("requestId-only belonging to another viewer", p_identity_request, "belongs to another viewer"),
            ):
                code, out = run_blocked(["--engine", "snapshot", "--snapshot-file", str(path)])
                check(f"identity: snapshot validation rejects {label}", code == 2 and '"status": "blocked"' in out and needle in out, out)

            identity_cases = (
                ("uid+requestId conflict", {"uid": "U1002", "requestId": "RQ-003", "window": 80, "edition": "ml32-display-1", "source": "live"}),
                ("requestId-only conflict", {"requestId": "RQ-003", "window": 80, "edition": "ml32-display-1", "source": "live"}),
            )
            for label, defaults in identity_cases:
                bad_snap = copy.deepcopy(FIXTURE)
                bad_snap["viewer"] = "U1001"
                bad_snap["contextDefaults"] = defaults
                bad_body = json.dumps(bad_snap, ensure_ascii=False)
                ctx_i = browser.new_context(viewport={"width": 1585, "height": 992})
                u_page = ctx_i.new_page()
                u_page.route("**/fixtures/synthetic-snapshot.json", lambda route, _request=None, body=bad_body: route.fulfill(status=200, content_type="application/json", body=body))
                u_page.goto(s_syn["base"] + "/user/", wait_until="networkidle")
                u_page.wait_for_selector(".error-card")
                u_text = u_page.locator("body").inner_text()
                u_keys = u_page.evaluate("() => Object.keys(localStorage)")
                check(f"identity: user rejects {label} without showing or writing",
                      "观众身份不一致" in u_text and "已拒绝展示与写入" in u_text
                      and u_page.locator(".rec-card").count() == 0
                      and u_page.locator(".detail-actions").count() == 0
                      and u_keys == [], f"text={u_text[:160]} keys={u_keys}")
                o_page = ctx_i.new_page()
                o_page.route("**/fixtures/synthetic-snapshot.json", lambda route, _request=None, body=bad_body: route.fulfill(status=200, content_type="application/json", body=body))
                o_page.goto(s_syn["base"] + "/observer/", wait_until="networkidle")
                o_page.wait_for_selector('[data-no-match="viewer-mismatch"]')
                o_attrs = context_attrs(o_page)
                state_ok = o_page.evaluate("() => { const s = window.__movielab.getState(); return s.bound === null && s.context.requestId === null && s.context.uid === 'U1001'; }")
                check(f"identity: observer rejects {label} and leaves nothing bound",
                      o_attrs["uid"] == "U1001" and o_attrs["request"] == ""
                      and o_page.locator('[data-no-match="viewer-mismatch"]').count() == 1
                      and state_ok, f"attrs={o_attrs} state_ok={state_ok}")
                ctx_i.close()

            # ---------------- F8: error/loading pages cannot navigate or persist ----------------
            f8_original = '{"want":["M007"],"watched":{},"playlists":[],"seq":1}'
            f8_conflict = copy.deepcopy(FIXTURE)
            f8_conflict["viewer"] = "U1001"
            f8_conflict["contextDefaults"] = {"uid": "U1002", "requestId": "RQ-003", "window": 80, "edition": "ml32-display-1", "source": "live"}
            f8_body = json.dumps(f8_conflict, ensure_ascii=False)
            ctx_f8 = browser.new_context(viewport={"width": 1585, "height": 992})
            ctx_f8.add_init_script("try { if (localStorage.getItem('movielab.user.v1.U1001') === null) { localStorage.setItem('movielab.user.v1.U1001', " + json.dumps(f8_original) + "); } } catch (e) {}")
            f8_page = ctx_f8.new_page()
            f8_errors = []
            f8_page.on("pageerror", lambda err: f8_errors.append(str(err)))
            f8_page.route("**/fixtures/synthetic-snapshot.json", lambda route, _request=None: route.fulfill(status=200, content_type="application/json", body=f8_body))
            f8_page.goto(s_syn["base"] + "/user/", wait_until="networkidle")
            f8_page.wait_for_selector(".error-card")
            f8_before = f8_page.evaluate("() => localStorage.getItem('movielab.user.v1.U1001')")
            for sel in ('.nav-item[data-nav="explore"]', '.nav-item[data-nav="library"]', '.icon-btn[data-action="search-focus"]', '.nav-item[data-nav="home"]'):
                if f8_page.locator(sel).count():
                    f8_page.locator(sel).click()
                    f8_page.wait_for_timeout(60)
            f8_after = f8_page.evaluate("() => localStorage.getItem('movielab.user.v1.U1001')")
            f8_keys = f8_page.evaluate("() => Object.keys(localStorage).sort()")
            check("f8: identity error page ignores topbar nav/search and keeps original key byte-for-byte",
                  f8_before == f8_original and f8_after == f8_before
                  and f8_keys == ["movielab.user.v1.U1001"]
                  and f8_page.locator(".error-card").count() == 1
                  and f8_page.locator(".library-body").count() == 0
                  and f8_page.locator(".tab-btn").count() == 0
                  and f8_errors == [],
                  f"before={f8_before!r} after={f8_after!r} keys={f8_keys} errors={f8_errors}")
            ctx_f8.close()

            ctx_f8b = browser.new_context(viewport={"width": 1585, "height": 992})
            f8b_page = ctx_f8b.new_page()
            f8b_errors = []
            f8b_page.on("pageerror", lambda err: f8b_errors.append(str(err)))
            f8b_page.route("**/api/info", lambda route, _request=None: route.fulfill(status=503, content_type="text/plain", body="down"))
            f8b_page.goto(s_syn["base"] + "/user/", wait_until="networkidle")
            f8b_page.wait_for_selector(".error-card")
            for sel in ('.nav-item[data-nav="explore"]', '.nav-item[data-nav="library"]', '.icon-btn[data-action="search-focus"]'):
                if f8b_page.locator(sel).count():
                    f8b_page.locator(sel).click()
                    f8b_page.wait_for_timeout(60)
            f8b_keys = f8b_page.evaluate("() => Object.keys(localStorage).sort()")
            check("f8: /api/info 503 error page ignores nav/search without null key or exceptions",
                  "HTTP 503" in f8b_page.locator("body").inner_text()
                  and f8b_page.locator(".error-card").count() == 1
                  and f8b_keys == []
                  and f8b_errors == [],
                  f"keys={f8b_keys} errors={f8b_errors}")
            ctx_f8b.close()

            ctx_f8c = browser.new_context(viewport={"width": 1585, "height": 992})
            f8c_page = ctx_f8c.new_page()
            f8c_errors = []
            f8c_page.on("pageerror", lambda err: f8c_errors.append(str(err)))
            f8c_page.goto(s_syn["base"] + "/user/", wait_until="networkidle")
            f8c_page.wait_for_selector('#app[data-page="home"]')
            f8c_page.locator(".rec-card").first.click()
            f8c_page.wait_for_selector('#app[data-page="detail"]')
            f8c_page.locator('.detail-actions [data-action="toggle-want"]').click()
            f8c_saved = f8c_page.evaluate("() => JSON.parse(localStorage.getItem('movielab.user.v1.U1001'))")
            f8c_page.locator('.nav-item[data-nav="library"]').click()
            f8c_page.wait_for_selector('#app[data-page="library"]')
            check("f8: normal startup keeps navigation, local saving and UI interactive",
                  bool(f8c_saved) and isinstance(f8c_saved.get("want"), list)
                  and f8c_page.locator(".error-card").count() == 0
                  and f8c_errors == [],
                  f"saved={f8c_saved} errors={f8c_errors}")
            ctx_f8c.close()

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

            # ---------------- F7: hidden request caching and default isolation ----------------
            f7_dir = TMP / "fake-hidden"
            (f7_dir / "inst").mkdir(parents=True, exist_ok=True)
            (f7_dir / "scratch").mkdir(parents=True, exist_ok=True)
            f7_wrapper = f7_dir / "live_wrapper.py"
            f7_wrapper.write_text("""import contextlib, os, sys, types
sys.path.insert(0, os.environ["ML_FRONTEND"])
def session(**params):
    def ask(uid, hidden, preview=False):
        with open(os.environ["ML_ASK_LOG"], "a", encoding="utf-8") as fh:
            fh.write(f"{uid}|{list(hidden)!r}|{preview}\\n")
        if int(uid) != 1001:
            raise KeyError("unknown snapshot user")
        return types.SimpleNamespace(
            source="live", edition="ml32-display-1", window=params.get("window", 80),
            execution=params.get("mode", "base") or "base",
            routes={"W": "base", "D": "base", "S": "base", "T": "base"},
            a=("101", "102", "103", "104"), b=("102", "103"), c=("102", "101", "103"))
    return contextlib.nullcontext(ask)
mod = types.ModuleType("movie_engine")
mod.session = session
sys.modules["movie_engine"] = mod
import serve
raise SystemExit(serve.main(sys.argv[1:]))
""", encoding="utf-8")
            f7_cat = f7_dir / "catalogue"
            f7_cat.mkdir()
            (f7_cat / "movies.csv").write_text("movieId,title,genres\n101,Movie 101 (2001),剧情\n102,Movie 102 (2002),喜剧\n103,Movie 103 (2003),悬疑\n104,Movie 104 (2004),剧情\n", encoding="utf-8")
            base_lists = {"a": ["101", "102", "103", "104"], "b": ["102", "103"], "c": ["102", "101", "103"]}
            f7_args = ["--engine", "live", "--installation", str(f7_dir / "inst"), "--scratch", str(f7_dir / "scratch"),
                       "--window", "80", "--mode", "base", "--catalogue", str(f7_cat), "--uid", "1001"]
            log1 = f7_dir / "asks-default-first.log"
            s_f7a = start_server(f7_args, wrapper=f7_wrapper,
                                 env_extra={"ML_FRONTEND": str(ROOT), "ML_ASK_LOG": str(log1)})
            servers.append(s_f7a)
            status, proj1 = get_json(s_f7a["base"] + "/api/projection")
            default_rec = proj1["requests"][0] if proj1.get("requests") else {}
            asks1 = log1.read_text(encoding="utf-8").splitlines() if log1.exists() else []
            check("f7: default-first projection keeps one unfiltered shared record", status == 200 and len(proj1["requests"]) == 1 and all(default_rec.get(k) == v for k, v in base_lists.items()) and default_rec.get("hiddenCount") == 0 and default_rec.get("requestId") == "local:live:80:ml32-display-1:1001" and len(asks1) == 1 and asks1[0].startswith("1001|[]|False"), f"{default_rec} asks={asks1}")
            status, hidden1 = post_json(s_f7a["base"] + "/api/ask", {"uid": 1001, "hidden": [102]})
            asks1 = log1.read_text(encoding="utf-8").splitlines()
            check("f7: hidden request after default is filtered without backfill and accurate count", status == 200 and hidden1.get("a") == ["101", "103", "104"] and hidden1.get("b") == ["103"] and hidden1.get("c") == ["101", "103"] and hidden1.get("hiddenCount") == 1 and hidden1.get("blockedInfoAvailable") is False, str(hidden1))
            check("f7: hidden response gets separate identity and never exposes blocked list", hidden1.get("requestId") not in ("", None, default_rec.get("requestId")) and "hidden" not in hidden1 and "102" not in hidden1.get("movies", {}) and "102" not in str(hidden1.get("requestId")), str(hidden1.get("requestId")))
            check("f7: hidden query reuses default ask (no extra engine call)", len(asks1) == 1, str(asks1))
            status, hidden1b = post_json(s_f7a["base"] + "/api/ask", {"uid": 1001, "hidden": [102]})
            check("f7: repeated hidden query is stable and still no extra ask", hidden1b.get("requestId") == hidden1.get("requestId") and hidden1b.get("a") == hidden1.get("a") and hidden1b.get("c") == hidden1.get("c") and hidden1b.get("hiddenCount") == 1 and len(log1.read_text(encoding="utf-8").splitlines()) == 1, str(hidden1b.get("requestId")))
            status, hidden1c = post_json(s_f7a["base"] + "/api/ask", {"uid": 1001, "hidden": [102, 102]})
            check("f7: duplicate hidden ids are deduplicated to the same view", hidden1c.get("requestId") == hidden1.get("requestId") and hidden1c.get("hiddenCount") == 1 and hidden1c.get("a") == hidden1.get("a"), str(hidden1c.get("requestId")))
            status, hidden2 = post_json(s_f7a["base"] + "/api/ask", {"uid": 1001, "hidden": [104]})
            check("f7: different hidden set gets independent filtered view", status == 200 and hidden2.get("a") == ["101", "102", "103"] and hidden2.get("b") == ["102", "103"] and hidden2.get("c") == ["102", "101", "103"] and hidden2.get("hiddenCount") == 1 and hidden2.get("requestId") != hidden1.get("requestId"), str(hidden2))
            status, hidden_absent = post_json(s_f7a["base"] + "/api/ask", {"uid": 1001, "hidden": [999]})
            check("f7: hidden id absent from lists leaves lists intact with zero removed", status == 200 and all(hidden_absent.get(k) == v for k, v in base_lists.items()) and hidden_absent.get("hiddenCount") == 0, str(hidden_absent))
            status, proj_after = get_json(s_f7a["base"] + "/api/projection")
            check("f7: default projection and context unchanged after hidden queries", len(proj_after["requests"]) == 1 and proj_after["requests"][0] == default_rec and proj_after.get("contextDefaults", {}).get("requestId") == default_rec.get("requestId") and len(proj_after.get("users", [])) == 1, str(proj_after.get("contextDefaults")))
            status, default_again = post_json(s_f7a["base"] + "/api/ask", {"uid": 1001})
            check("f7: default request after hidden returns unfiltered shared record", status == 200 and all(default_again.get(k) == v for k, v in base_lists.items()) and default_again.get("requestId") == default_rec.get("requestId") and default_again.get("hiddenCount") == 0 and len(log1.read_text(encoding="utf-8").splitlines()) == 1, str(default_again.get("requestId")))
            bad_payloads = [
                {"uid": 1001, "hidden": "x"}, {"uid": 1001, "hidden": [True]}, {"uid": 1001, "hidden": [0]},
                {"uid": 1001, "hidden": [-1]}, {"uid": 1001, "hidden": ["102"]}, {"uid": 1001, "hidden": [2 ** 31]},
                {"uid": 1001, "hidden": [102], "extra": 1}, {"uid": True}, {"uid": 0},
            ]
            bad_results = []
            for payload in bad_payloads:
                st, body = post_json(s_f7a["base"] + "/api/ask", payload)
                bad_results.append((payload, st, body))
            check("f7: invalid hidden and request inputs fail without touching cache", all(st == 200 and body.get("error") == "invalid-request" for _, st, body in bad_results) and len(log1.read_text(encoding="utf-8").splitlines()) == 1, str(bad_results))
            status, unknown_hidden = post_json(s_f7a["base"] + "/api/ask", {"uid": 9999, "hidden": [102]})
            status, proj_unknown = get_json(s_f7a["base"] + "/api/projection")
            check("f7: unknown user hidden request stays unavailable and does not pollute projection", unknown_hidden.get("error") == "unavailable-user" and len(proj_unknown["requests"]) == 1 and proj_unknown["requests"][0] == default_rec and len(proj_unknown.get("users", [])) == 1, str(unknown_hidden))
            log2 = f7_dir / "asks-hidden-first.log"
            s_f7b = start_server(f7_args, wrapper=f7_wrapper,
                                 env_extra={"ML_FRONTEND": str(ROOT), "ML_ASK_LOG": str(log2)})
            servers.append(s_f7b)
            status, hidden_first = post_json(s_f7b["base"] + "/api/ask", {"uid": 1001, "hidden": [102]})
            asks2 = log2.read_text(encoding="utf-8").splitlines() if log2.exists() else []
            check("f7: hidden-first returns filtered view while asking default once", status == 200 and hidden_first.get("a") == ["101", "103", "104"] and hidden_first.get("b") == ["103"] and hidden_first.get("c") == ["101", "103"] and hidden_first.get("hiddenCount") == 1 and len(asks2) == 1 and asks2[0].startswith("1001|[]|False"), f"{hidden_first} asks={asks2}")
            status, proj_first = get_json(s_f7b["base"] + "/api/projection")
            rec_first = proj_first["requests"][0] if proj_first.get("requests") else {}
            check("f7: hidden-first does not pollute default projection or identity", len(proj_first["requests"]) == 1 and all(rec_first.get(k) == v for k, v in base_lists.items()) and rec_first.get("hiddenCount") == 0 and rec_first.get("requestId") == "local:live:80:ml32-display-1:1001" and rec_first.get("requestId") != hidden_first.get("requestId") and len(log2.read_text(encoding="utf-8").splitlines()) == 1, str(rec_first))
            status, default_after_hidden_first = post_json(s_f7b["base"] + "/api/ask", {"uid": 1001})
            check("f7: default request after hidden-first returns same unfiltered shared record", status == 200 and all(default_after_hidden_first.get(k) == v for k, v in base_lists.items()) and default_after_hidden_first.get("requestId") == rec_first.get("requestId") and default_after_hidden_first.get("hiddenCount") == 0 and len(log2.read_text(encoding="utf-8").splitlines()) == 1, str(default_after_hidden_first.get("requestId")))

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
            # ---------------- F5 independent: O6 histogram, O3 empty-month shares, O7 waterfall modes ----------------
            ctx = browser.new_context(viewport={"width": 1585, "height": 992})
            page = ctx.new_page()
            page.goto(s_syn["base"] + "/observer/", wait_until="networkidle")
            page.wait_for_selector("[data-context-card]")
            page.locator('.side-btn[data-workspace="versions"]').click()
            page.wait_for_selector('#app[data-workspace="versions"]')
            o6 = page.evaluate("""() => {
                const chart = document.querySelector('[data-delta-chart]');
                if (!chart) return null;
                const box = chart.querySelector('.delta-bars').getBoundingClientRect();
                const bins = [...chart.querySelectorAll('[data-histogram-bin]')].map(el => {
                    const r = el.getBoundingClientRect();
                    const plot = el.querySelector('.delta-plot').getBoundingClientRect();
                    const barEl = el.querySelector('[data-bin-bar]');
                    const bar = barEl.getBoundingClientRect();
                    return { side: el.dataset.side, index: Number(el.dataset.binIndex), from: Number(el.dataset.binFrom), to: Number(el.dataset.binTo),
                        count: Number(el.dataset.count), uids: el.dataset.uids, x: r.left + r.width / 2, barH: bar.height, plotH: plot.height, cls: barEl.className };
                });
                return { width: Number(chart.dataset.binWidth), perSide: Number(chart.dataset.binsPerSide), maxCount: Number(chart.dataset.maxCount),
                    xAxis: chart.dataset.xAxis, yAxis: chart.dataset.yAxis, center: box.left + box.width / 2,
                    yLabels: [...chart.querySelectorAll('.delta-yaxis span')].map(s => s.textContent.trim()), bins };
            }""")
            first_comp = FIXTURE["versions"]["comparisons"][0]
            delta_by_uid = {u["uid"]: u["delta"] for u in first_comp["users"]}
            o6_bins = o6["bins"]
            o6_down = [b for b in o6_bins if b["side"] == "down"]
            o6_up = [b for b in o6_bins if b["side"] == "up"]
            o6_zero = [b for b in o6_bins if b["side"] == "zero"]
            o6_bin_uids = [uid for b in o6_bins for uid in (b["uids"].split(",") if b["uids"] else [])]
            zero_expected = sorted(uid for uid, d in delta_by_uid.items() if d == 0)
            check("f5-o6: nine equal-width bins with zero centered single column and count axis", o6["xAxis"] == "delta" and o6["yAxis"] == "count" and o6["perSide"] == 4 and len(o6_bins) == 9 and len(o6_down) == 4 and len(o6_up) == 4 and len(o6_zero) == 1 and o6_bins[4]["side"] == "zero" and abs(o6_zero[0]["x"] - o6["center"]) <= 3 and all(abs((b["to"] - b["from"]) - o6["width"]) < 1e-9 for b in o6_down + o6_up) and o6_bins[0]["cls"] == "delta-bar down" and o6_bins[-1]["cls"] == "delta-bar up", str(o6)[:700])
            check("f5-o6: fixture deltas land once on the correct side and zero stays single", sorted(o6_bin_uids) == sorted(delta_by_uid) and len(o6_bin_uids) == len(delta_by_uid) and sorted(o6_zero[0]["uids"].split(",") if o6_zero[0]["uids"] else []) == zero_expected and all(delta_by_uid[u] < 0 for b in o6_down for u in (b["uids"].split(",") if b["uids"] else [])) and all(delta_by_uid[u] > 0 for b in o6_up for u in (b["uids"].split(",") if b["uids"] else [])), f"{o6_bin_uids} vs {sorted(delta_by_uid)}")
            check("f5-o6: sparse counts keep true heights and empty bins draw no bar", o6["maxCount"] == max(b["count"] for b in o6_bins) and o6["yLabels"][0] == str(o6["maxCount"]) and o6["yLabels"][-1] == "0" and all((b["count"] == 0 and b["barH"] <= 0.5) or (b["count"] > 0 and b["barH"] > 0 and abs(b["barH"] / b["plotH"] - b["count"] / o6["maxCount"]) < 0.03) for b in o6_bins), str(o6["yLabels"]))
            ctx.close()

            def mutate_gap(d):
                for u in d["users"]:
                    if u["uid"] == "U1001":
                        ratings = [r for r in u["ratings"] if r["date"][:7] != "2025-02"]
                        total = sum(r["rating"] for r in ratings)
                        u["ratings"] = ratings
                        u["historyCount"] = len(ratings)
                        u["summary"] = {"ratingCount": len(ratings), "avgRating": round(total / len(ratings), 2),
                                        "highScoreRatio": round(sum(1 for r in ratings if r["rating"] >= 4) / len(ratings), 2)}
            gap_snap = variant(mutate_gap)
            gap_path = write_json(TMP / "gap-snapshot.json", gap_snap)
            s_gap = start_server(["--engine", "snapshot", "--snapshot-file", str(gap_path)])
            servers.append(s_gap)
            ctx = browser.new_context(viewport={"width": 1585, "height": 992})
            page = ctx.new_page()
            page.goto(s_gap["base"] + "/observer/", wait_until="networkidle")
            page.wait_for_selector("[data-context-card]")
            page.locator('.side-btn[data-workspace="profile"]').click()
            page.wait_for_selector('#app[data-workspace="profile"]')
            gap_chart = page.evaluate("""() => {
                const box = document.querySelector('.chart-box');
                const svg = box?.querySelector('svg');
                return { empty: box?.dataset.emptyMonths || '', metric: box?.dataset.chartMetric || '',
                    yAxis: svg?.dataset.yAxis || '', yMax: svg?.dataset.yMax || '',
                    ticks: [...(svg?.querySelectorAll('text.axis-label') || [])].map(t => t.textContent.trim()),
                    points: [...(svg?.querySelectorAll('circle[data-point-genre]') || [])].map(c => ({ genre: c.dataset.pointGenre, month: c.dataset.month, value: Number(c.dataset.value) })),
                    months: [...new Set([...(svg?.querySelectorAll('circle[data-point-genre]') || [])].map(c => c.dataset.month))] };
            }""")
            gap_rows = page.locator("table.data tbody tr").count()
            gap_user = next(u for u in gap_snap["users"] if u["uid"] == "U1001")
            gap_points_ok = all(abs(p["value"] - fixture_genre_share(gap_snap, "U1001", p["month"], p["genre"])) < 1e-6 for p in gap_chart["points"])
            check("f5-o3: empty month is not plotted as a fabricated share", "2025-02" in gap_chart["empty"].split(",") and "2025-02" not in gap_chart["months"] and gap_points_ok and len(gap_chart["points"]) > 0, str(gap_chart)[:600])
            check("f5-o3: profile y axis is 0-100% and records keep filtered months", gap_chart["yAxis"] == "percent" and gap_chart["yMax"] == "1" and all(t in gap_chart["ticks"] for t in ["0%", "25%", "50%", "75%", "100%"]) and gap_rows == len(gap_user["ratings"]) and set(gap_chart["months"]) == {"2025-01", "2025-03", "2025-04", "2025-05", "2025-06"}, f"rows={gap_rows} months={gap_chart['months']}")
            page.locator("#rangeStart").select_option("2025-01")
            page.locator("#rangeEnd").select_option("2025-03")
            settle(page, 80)
            gap_range_months = set(page.evaluate("() => [...document.querySelectorAll('.chart-box circle[data-point-genre]')].map(c => c.dataset.month)"))
            gap_range_rows = page.locator("table.data tbody tr").count()
            gap_expected_rows = len([r for r in gap_user["ratings"] if "2025-01" <= r["date"][:7] <= "2025-03"])
            check("f5-o3: date range including an empty month still omits that month", gap_range_months == {"2025-01", "2025-03"} and "2025-02" not in gap_range_months and gap_range_rows == gap_expected_rows, f"{gap_range_months} rows={gap_range_rows}")
            ctx.close()

            def mutate_explicit(d):
                rec = next(r for r in d["requests"] if r["requestId"] == "RQ-001")
                rec["timing"] = {"totalMs": 110.0, "stages": [
                    {"name": "召回", "ms": 22.1, "startMs": 5.0},
                    {"name": "精排", "ms": 31.5, "startMs": 30.0},
                    {"name": "组榜", "ms": 8.2, "startMs": 65.0},
                    {"name": "封装", "ms": 24.6, "startMs": 80.0},
                ]}
            explicit_snap = variant(mutate_explicit)
            explicit_path = write_json(TMP / "explicit-start-snapshot.json", explicit_snap)
            s_explicit = start_server(["--engine", "snapshot", "--snapshot-file", str(explicit_path)])
            servers.append(s_explicit)
            ctx = browser.new_context(viewport={"width": 1585, "height": 992})
            page = ctx.new_page()
            page.goto(s_explicit["base"] + "/observer/", wait_until="networkidle")
            page.wait_for_selector("[data-context-card]")
            page.locator('.side-btn[data-workspace="monitoring"]').click()
            page.wait_for_selector('#app[data-workspace="monitoring"]')
            wf_explicit = page.evaluate("""() => {
                const box = document.querySelector('[data-waterfall-request="RQ-001"]');
                if (!box) return null;
                const stages = [...box.querySelectorAll('[data-stage-fill]')].map(el => {
                    const track = el.closest('.waterfall-track').getBoundingClientRect();
                    const r = el.getBoundingClientRect();
                    return { start: Number(el.dataset.startMs), ms: Number(el.dataset.ms), left: r.left - track.left, width: r.width, trackW: track.width };
                });
                const totalEl = box.querySelector('[data-total-fill]');
                const tt = totalEl.closest('.waterfall-track').getBoundingClientRect();
                const tr = totalEl.getBoundingClientRect();
                return { mode: box.dataset.waterfallMode, scale: Number(box.dataset.scaleTotalMs), stages,
                    total: { left: tr.left - tt.left, width: tr.width, trackW: tt.width },
                    ticks: [...box.querySelectorAll('.waterfall-ticks span')].map(x => x.textContent.trim()) };
            }""")
            ex_starts = [s["start"] for s in wf_explicit["stages"]]
            ex_ok = wf_explicit["mode"] == "explicit-start" and abs(wf_explicit["scale"] - 110.0) < 1e-6 and all(abs(a - b) < 1e-6 for a, b in zip(ex_starts, [5.0, 30.0, 65.0, 80.0]))
            ex_geom = all(abs(s["left"] - (s["start"] / wf_explicit["scale"]) * s["trackW"]) <= 2.5 and abs(s["width"] - (s["ms"] / wf_explicit["scale"]) * s["trackW"]) <= 2.5 and s["width"] > 0 for s in wf_explicit["stages"])
            check("f5-o7: recorded stage starts use real explicit offsets on shared scale", ex_ok and ex_geom and wf_explicit["stages"][0]["left"] > 1.5 and abs(wf_explicit["stages"][1]["left"] - (30.0 / 110.0) * wf_explicit["stages"][1]["trackW"]) <= 2.5 and abs(wf_explicit["total"]["width"] - wf_explicit["total"]["trackW"]) <= 2.5 and "0 ms" in wf_explicit["ticks"] and any("110.0 ms" in t for t in wf_explicit["ticks"]), str(wf_explicit))
            ctx.close()

            def mutate_indeterminate(d):
                r1 = next(r for r in d["requests"] if r["requestId"] == "RQ-001")
                r1["timing"] = {"totalMs": 86.4, "stages": [{"name": "召回", "ms": 22.1}, {"name": "精排", "ms": None}, {"name": "组榜", "ms": 8.2}, {"name": "封装", "ms": 24.6}]}
                r2 = next(r for r in d["requests"] if r["requestId"] == "RQ-002")
                r2["timing"] = {"totalMs": 79.8, "stages": [{"name": "召回", "ms": 20.3, "startMs": 2.0}, {"name": "精排", "ms": 28.4}, {"name": "组榜", "ms": 7.5}, {"name": "封装", "ms": 23.6}]}
            indet_snap = variant(mutate_indeterminate)
            indet_path = write_json(TMP / "indeterminate-snapshot.json", indet_snap)
            s_indet = start_server(["--engine", "snapshot", "--snapshot-file", str(indet_path)])
            servers.append(s_indet)
            ctx = browser.new_context(viewport={"width": 1585, "height": 992})
            page = ctx.new_page()
            page.goto(s_indet["base"] + "/observer/", wait_until="networkidle")
            page.wait_for_selector("[data-context-card]")
            page.locator('.side-btn[data-workspace="monitoring"]').click()
            page.wait_for_selector('#app[data-workspace="monitoring"]')
            check("f5-o7: missing stage ms refuses to fabricate waterfall but keeps total", page.locator('[data-waterfall-request="RQ-001"][data-waterfall-mode="unavailable"]').count() == 1 and page.locator('[data-timing="indeterminate"]').count() == 1 and page.locator('[data-waterfall-request="RQ-001"] [data-stage-fill]').count() == 0 and "不编造" in page.locator("body").inner_text() and page.locator("#rightbar [data-request-total]").get_attribute("data-request-total") == "86.4", page.locator("#main").inner_text()[:300])
            page.locator('tr[data-request="RQ-002"]').click()
            settle(page, 80)
            check("f5-o7: partial recorded stage starts also refuse to mix inference", page.locator('[data-waterfall-request="RQ-002"][data-waterfall-mode="unavailable"]').count() == 1 and page.locator('[data-waterfall-request="RQ-002"] [data-stage-fill]').count() == 0 and page.locator("#rightbar [data-request-total]").get_attribute("data-request-total") == "79.8", page.locator("#main").inner_text()[:300])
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
