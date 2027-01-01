#!/usr/bin/env python3
"""Smoke-load both frontends in Chromium against the synthetic fixture."""
import os
import socket
import subprocess
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
EVIDENCE = Path(os.environ.get("MOVIELAB_EVIDENCE_DIR") or (Path(tempfile.gettempdir()) / "movielab-evidence"))
EVIDENCE.mkdir(parents=True, exist_ok=True)
with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]

srv = subprocess.Popen([sys.executable, str(ROOT / "serve.py"), "--port", str(port)],
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
print("server:", srv.stdout.readline().strip())
out = EVIDENCE
try:
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, args=["--no-sandbox", "--disable-dev-shm-usage", "--disable-gpu", "--ignore-certificate-errors"])
        ctx = browser.new_context(viewport={"width": 1585, "height": 992})
        page = ctx.new_page()
        errs = []
        page.on("console", lambda m: errs.append(("console", m.type, m.text)) if m.type == "error" else None)
        page.on("pageerror", lambda e: errs.append(("pageerror", str(e))))
        page.goto(f"http://127.0.0.1:{port}/user/", wait_until="networkidle")
        page.wait_for_timeout(500)
        print("USER title:", page.title(), "page attr:", page.locator("#app").get_attribute("data-page"))
        print("USER view text:", page.locator("#view").inner_text()[:200].replace("\n", " | "))
        page.screenshot(path=str(out / "smoke-user-home.png"))
        page.goto(f"http://127.0.0.1:{port}/observer/", wait_until="networkidle")
        page.wait_for_timeout(700)
        print("OBS page attr:", page.locator("#app").get_attribute("data-workspace"))
        print("OBS main text:", page.locator("#main").inner_text()[:200].replace("\n", " | "))
        print("OBS right text:", page.locator("#rightbar").inner_text()[:160].replace("\n", " | "))
        page.screenshot(path=str(out / "smoke-observer-overview.png"))
        print("ERRORS:", errs)
        if errs:
            raise SystemExit(1)
        browser.close()
finally:
    srv.terminate()
    try:
        srv.wait(timeout=3)
    except Exception:
        srv.kill()
