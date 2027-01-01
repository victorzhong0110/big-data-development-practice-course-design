#!/usr/bin/env python3
"""Local read-only server for the MovieLab frontends.

Modes:
  synthetic (default)  serve the committed, clearly-labelled synthetic fixture
  snapshot             serve a local minimal JSON snapshot file
  live                 call discovery/movie_engine.py session once per request
  archive              call the same engine with an explicit P4 archive (t80/cached)

The server never logs request bodies, user ids or recommendation rows. It never
falls back to synthetic data when a real source fails.
"""
import argparse
import csv
import json
import re
import sys
import threading
from contextlib import ExitStack
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

FRONTEND = Path(__file__).resolve().parent
REPO = FRONTEND.parent
EDITIONS = ["ml32-display-1", "ml32-mac-rebuild-1", "ml32-candidate-2", "p4-round2"]


class State:
    def __init__(self):
        self.mode = "synthetic"
        self.info = {}
        self.snapshot = None
        self.ask = None
        self.lock = threading.Lock()
        self.window = 80
        self.edition = "ml32-display-1"
        self.mode_flag = "base"
        self.catalogue = {}
        self.stack = ExitStack()


STATE = State()


def load_catalogue(directory):
    """Read only movieId/title/year/genres from an already-present movies.csv."""
    if not directory:
        return {}
    path = Path(directory) / "movies.csv"
    out = {}
    with path.open("r", encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            mid = row.get("movieId", "").strip()
            if not mid:
                continue
            title = row.get("title", "")
            year = None
            m = re.search(r"\((\d{4})\)\s*$", title)
            if m:
                year = int(m.group(1))
            genres = [g.strip() for g in row.get("genres", "").split("|") if g.strip() and g.strip() != "(no genres listed)"]
            out[mid] = {"title": title, "year": year, "genres": genres}
    return out


def setup_synthetic():
    STATE.mode = "synthetic"
    STATE.info = {
        "mode": "synthetic",
        "synthetic": True,
        "label": "合成示例（非真实模型输出）",
        "viewerUid": "U1001",
        "window": 80,
        "windows": [70, 80],
        "edition": "ml32-display-1",
        "editions": EDITIONS,
        "limits": {
            "windows": [70, 80],
            "archive": {"window": 80, "execution": "cached", "maxPerList": 10, "profile": False, "trial": False},
            "live": {"aMax": 100, "bMax": 100, "cMax": 10, "noBackfill": True},
            "note": "全部为合成示例，不代表真实模型、真实用户或真实性能。",
        },
        "requestIdOrigin": "fixture",
    }


def setup_snapshot(path):
    raw = Path(path).read_text(encoding="utf-8")
    data = json.loads(raw)
    if not isinstance(data, dict) or not isinstance(data.get("requests", []), list):
        raise ValueError("snapshot must contain a requests list")
    STATE.mode = "snapshot"
    STATE.snapshot = data
    STATE.info = {
        "mode": "snapshot",
        "synthetic": bool(data.get("synthetic", False)),
        "label": data.get("label") or "本机只读快照",
        "viewerUid": data.get("viewer"),
        "window": (data.get("windows") or [80])[0] if data.get("windows") else 80,
        "windows": data.get("windows") or [70, 80],
        "edition": (data.get("versions") or {}).get("currentEdition") or "ml32-display-1",
        "editions": data.get("editions") or EDITIONS,
        "limits": data.get("limits") or {},
        "requestIdOrigin": "snapshot",
    }


def setup_engine(args):
    sys.path[:0] = [str(REPO / d) for d in ("discovery", "stability", "adaptive", "roles", "research")]
    from movie_engine import session  # noqa: E402

    if args.engine == "live":
        if not args.installation or not args.scratch:
            raise ValueError("live mode requires --installation and --scratch")
        if args.window not in (70, 80):
            raise ValueError("window must be 70 or 80")
        if args.mode not in ("base", "all", "w-only"):
            raise ValueError("mode must be base, all or w-only")
        params = dict(
            installation=Path(args.installation).resolve(),
            scratch=Path(args.scratch).resolve(),
            window=args.window,
            catalogue=Path(args.catalogue).resolve() if args.catalogue else None,
            mode=args.mode,
        )
        STATE.window = args.window
        STATE.edition = "ml32-display-1"
        STATE.mode_flag = args.mode
        STATE.catalogue = load_catalogue(args.catalogue) if args.catalogue else {}
    else:
        if not args.archive:
            raise ValueError("archive mode requires --archive")
        params = dict(archive=Path(args.archive).resolve())
        STATE.window = 80
        STATE.edition = "p4-round2"
        STATE.mode_flag = "cached"
    ask = STATE.stack.enter_context(session(**params))
    STATE.ask = ask
    STATE.mode = args.engine
    STATE.info = {
        "mode": args.engine,
        "synthetic": False,
        "label": "本机实时计算（只读）" if args.engine == "live" else "显式存档（只读，cached）",
        "viewerUid": str(args.uid) if args.uid is not None else None,
        "uidRequired": True,
        "window": STATE.window,
        "windows": [STATE.window],
        "edition": STATE.edition,
        "editions": [STATE.edition],
        "execution": STATE.mode_flag,
        "requestIdOrigin": "local",
        "limits": {
            "live": {"aMax": 100, "bMax": 100, "cMax": 10, "noBackfill": True},
            "archive": {"window": 80, "execution": "cached", "maxPerList": 10, "profile": False, "trial": False},
            "note": "本机只读接口；不返回 HTML、模型文件或训练数据。",
        },
    }


def engine_ask(payload):
    if not isinstance(payload, dict) or "uid" not in payload:
        return {"error": "invalid-request"}
    if set(payload) - {"uid", "hidden", "window", "edition"}:
        return {"error": "invalid-request"}
    try:
        uid = payload["uid"]
        if isinstance(uid, bool):
            return {"error": "invalid-request"}
        if isinstance(uid, str) and re.fullmatch(r"[0-9]+", uid):
            uid = int(uid)
        if not isinstance(uid, int) or not 0 < uid < 2 ** 31:
            return {"error": "invalid-request"}
        if payload.get("window") is not None and payload["window"] != STATE.window:
            return {"error": "request-failed"}
        if payload.get("edition") is not None and payload["edition"] != STATE.edition:
            return {"error": "request-failed"}
        hidden = payload.get("hidden", [])
        if not isinstance(hidden, list):
            return {"error": "invalid-request"}
        with STATE.lock:
            result = STATE.ask(uid, hidden, preview=False)
    except KeyError as exc:
        if exc.args == ("unknown snapshot user",):
            return {"error": "unavailable-user"}
        return {"error": "request-failed"}
    except Exception:
        return {"error": "request-failed"}
    ids = {str(mid) for mid in (*result.a, *result.b, *result.c)}
    movies = {mid: STATE.catalogue[mid] for mid in ids if mid in STATE.catalogue}
    return {
        "uid": uid,
        "source": result.source,
        "edition": result.edition,
        "window": result.window,
        "execution": result.execution,
        "routes": dict(result.routes),
        "a": [int(x) for x in result.a],
        "b": [int(x) for x in result.b],
        "c": [int(x) for x in result.c],
        "movies": movies,
        "historyCount": None,
        "candidates": None,
        "timing": None,
        "evidence": {},
    }


class Handler(SimpleHTTPRequestHandler):
    extensions_map = {
        **SimpleHTTPRequestHandler.extensions_map,
        ".js": "text/javascript; charset=utf-8",
        ".mjs": "text/javascript; charset=utf-8",
        ".css": "text/css; charset=utf-8",
        ".json": "application/json; charset=utf-8",
        ".svg": "image/svg+xml",
        ".html": "text/html; charset=utf-8",
    }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(FRONTEND), **kwargs)

    def log_message(self, fmt, *args):
        # Suppress request logging so user ids and request bodies never reach logs.
        return

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        super().end_headers()

    def send_json(self, obj, status=200):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path == "/api/info":
            self.send_json(STATE.info)
            return
        if parsed.path == "/api/snapshot":
            if STATE.mode != "snapshot" or STATE.snapshot is None:
                self.send_json({"error": "not-found"}, 404)
                return
            self.send_json(STATE.snapshot)
            return
        if parsed.path == "/api/ask":
            self.send_json({"error": "method-not-allowed"}, 405)
            return
        super().do_GET()

    def do_POST(self):
        parsed = urlparse(self.path)
        if parsed.path != "/api/ask":
            self.send_json({"error": "not-found"}, 404)
            return
        if STATE.mode not in ("live", "archive"):
            self.send_json({"error": "invalid-request"}, 400)
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length <= 0 or length > 65536:
                raise ValueError("bad length")
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
        except Exception:
            self.send_json({"error": "invalid-request"})
            return
        self.send_json(engine_ask(payload))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--engine", choices=("synthetic", "snapshot", "live", "archive"), default="synthetic")
    parser.add_argument("--snapshot-file", type=Path)
    parser.add_argument("--installation", type=Path)
    parser.add_argument("--scratch", type=Path)
    parser.add_argument("--catalogue", type=Path)
    parser.add_argument("--archive", type=Path)
    parser.add_argument("--window", type=int, default=80)
    parser.add_argument("--mode", default="base")
    parser.add_argument("--uid")
    args = parser.parse_args(argv)
    try:
        if args.engine == "synthetic":
            setup_synthetic()
        elif args.engine == "snapshot":
            if not args.snapshot_file:
                parser.error("--snapshot-file is required for --engine snapshot")
            setup_snapshot(args.snapshot_file)
        else:
            setup_engine(args)
    except Exception as exc:
        print(json.dumps({"status": "blocked", "stage": args.engine, "reason": type(exc).__name__}), flush=True)
        return 2
    server = ThreadingHTTPServer((args.host, args.port), Handler)
    server.daemon_threads = True
    print(f"serving http://{args.host}:{args.port}/ (mode={args.engine}, read-only)", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        STATE.stack.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
