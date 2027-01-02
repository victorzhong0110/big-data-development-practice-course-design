#!/usr/bin/env python3
"""Local read-only server for the MovieLab frontends.

Modes:
  synthetic (default)  serve the committed, clearly-labelled synthetic fixture
  snapshot             serve a validated local minimal JSON snapshot file
  live                 call discovery/movie_engine.py session once per selector
  archive              call the same engine with an explicit P4 archive (t80/cached)

Both frontends read the same server-side read-only projection. In live/archive
mode the server performs at most one engine ask per (uid, window, edition) and
stores that record in the projection; neither page asks separately for it.
The server never logs request bodies, user ids or recommendation rows. It never
falls back to synthetic data when a real source fails. Optional --assets exposes
only explicitly manifested, local licensed images; missing slots stay missing.
"""
import argparse
import copy
import csv
import json
import re
import sys
import threading
from contextlib import ExitStack
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote, unquote, urlparse

FRONTEND = Path(__file__).resolve().parent
REPO = FRONTEND.parent
EDITIONS = ["ml32-display-1", "ml32-mac-rebuild-1", "ml32-candidate-2", "p4-round2"]
SOURCES = ("live", "rebuild", "archive")
IMAGE_TYPES = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
}
ASSET_SLOTS = ("card", "hero", "detail", "theme")
MAX_STILLS = 3


class State:
    def __init__(self):
        self.mode = "synthetic"
        self.info = {}
        self.snapshot = None
        self.ask = None
        self.lock = threading.RLock()
        self.window = 80
        self.edition = "ml32-display-1"
        self.mode_flag = "base"
        self.catalogue = {}
        self.stack = ExitStack()
        self.asset_paths = {}
        self.manifest_assets = {}
        self.assets_base = None
        self.projection = None
        self.initial_attempted = False
        self.initial_error = None
        self.hidden_views = {}
        self.ask_count = 0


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
            title = row.get("title", "").strip()
            year = None
            m = re.search(r"\s*\((\d{4})\)\s*$", title)
            if m:
                year = int(m.group(1))
                title = title[:m.start()].strip()
            genres = [g.strip() for g in row.get("genres", "").split("|") if g.strip() and g.strip() != "(no genres listed)"]
            out[mid] = {"title": title or f"影片 {mid}", "year": year, "genres": genres}
    return out


def _resolve_asset(base, rel):
    if not isinstance(rel, str) or not rel.strip():
        raise ValueError("invalid asset path")
    path = Path(rel)
    if path.is_absolute():
        raise ValueError("absolute asset path refused")
    resolved = (base / path).resolve()
    try:
        resolved.relative_to(base)
    except ValueError:
        raise ValueError("asset path escapes assets directory") from None
    if resolved.suffix.lower() not in IMAGE_TYPES:
        raise ValueError("unsupported asset type")
    if not resolved.is_file():
        return None
    return resolved


def load_asset_manifest(assets_dir, manifest_path=None):
    """Load and validate an explicit local asset manifest.

    Manifest shape: {"M001": {"card": "M001/card.jpg", "hero": "...",
    "detail": "...", "theme": "...", "stills": ["...", "..."]}}.
    Paths are relative to assets_dir. Missing files become placeholders; absolute,
    escaping or non-image paths are rejected (the server fails closed).
    """
    if not assets_dir:
        return None, {}, {}
    base = Path(assets_dir).resolve()
    if not base.is_dir():
        raise ValueError("assets directory not found")
    manifest = Path(manifest_path).resolve() if manifest_path else base / "assets.json"
    if not manifest.is_file():
        raise ValueError("assets manifest not found")
    raw = json.loads(manifest.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError("assets manifest must be an object")
    paths = {}
    entries = {}
    for raw_mid, spec in raw.items():
        mid = str(raw_mid).strip()
        if not mid:
            raise ValueError("invalid movieId in assets manifest")
        if not isinstance(spec, dict):
            raise ValueError("invalid asset entry")
        unknown = set(spec) - set(ASSET_SLOTS) - {"stills"}
        if unknown:
            raise ValueError("unknown asset slot")
        resolved_slots = {}
        for slot in ASSET_SLOTS:
            if slot not in spec:
                continue
            path = _resolve_asset(base, spec[slot])
            if path is not None:
                resolved_slots[slot] = path
                paths[(mid, slot)] = path
        if "stills" in spec:
            stills = spec["stills"]
            if not isinstance(stills, list):
                raise ValueError("stills must be a list")
            for idx, rel in enumerate(stills[:MAX_STILLS]):
                path = _resolve_asset(base, rel)
                if path is not None:
                    resolved_slots[f"still{idx}"] = path
                    paths[(mid, f"still{idx}")] = path
        if resolved_slots:
            entries[mid] = resolved_slots
    return base, paths, entries


def asset_url(mid, slot):
    return f"/api/asset/{quote(str(mid), safe='')}/{slot}"


def asset_urls_for(mid, manifest_entries):
    spec = manifest_entries.get(str(mid)) or {}
    urls = {}
    for slot in ASSET_SLOTS:
        if slot in spec:
            urls[slot] = asset_url(mid, slot)
    stills = [asset_url(mid, f"still{i}") for i in range(MAX_STILLS) if f"still{i}" in spec]
    if stills:
        urls["stills"] = stills
    return urls or None


def normalize_id_list(value, label, max_len=None):
    if not isinstance(value, list):
        raise ValueError(f"{label} must be a list")
    out = []
    seen = set()
    for item in value:
        if isinstance(item, bool) or not isinstance(item, (str, int)) or not str(item).strip():
            raise ValueError(f"{label} contains an invalid id")
        text = str(item).strip()
        if text in seen:
            raise ValueError(f"{label} contains a duplicate id")
        seen.add(text)
        out.append(text)
    if max_len is not None and len(out) > max_len:
        raise ValueError(f"{label} exceeds {max_len} items")
    return out


def normalize_record(rec, index=0):
    if not isinstance(rec, dict):
        raise ValueError(f"request {index} must be an object")
    rid = rec.get("requestId")
    if not isinstance(rid, str) or not rid.strip():
        raise ValueError(f"request {index} needs a non-empty requestId")
    uid = rec.get("uid")
    if not isinstance(uid, str) or not uid.strip():
        raise ValueError(f"request {index} needs a uid string")
    window = rec.get("window")
    if isinstance(window, bool) or window not in (70, 80):
        raise ValueError(f"request {index} window must be 70 or 80")
    edition = rec.get("edition")
    if not isinstance(edition, str) or not edition:
        raise ValueError(f"request {index} needs an edition string")
    source = rec.get("source")
    if source not in SOURCES:
        raise ValueError(f"request {index} source is invalid")
    if source == "live" and edition != "ml32-display-1":
        raise ValueError(f"request {index} live edition must be ml32-display-1")
    if source == "rebuild" and edition != "ml32-mac-rebuild-1":
        raise ValueError(f"request {index} rebuild edition must be ml32-mac-rebuild-1")
    execution = rec.get("execution")
    if not isinstance(execution, str) or not execution:
        raise ValueError(f"request {index} needs an execution string")
    a = normalize_id_list(rec.get("a"), "a")
    b = normalize_id_list(rec.get("b"), "b")
    c = normalize_id_list(rec.get("c"), "c")
    if source == "archive":
        if window != 80 or execution != "cached":
            raise ValueError(f"request {index} archive must be t80/cached")
        if any(len(lst) > 10 for lst in (a, b, c)):
            raise ValueError(f"request {index} archive lists exceed 10")
        if rec.get("profileAvailable") or rec.get("trialAvailable"):
            raise ValueError(f"request {index} archive forbids profile/trial")
    else:
        if len(a) > 100 or len(b) > 100 or len(c) > 10:
            raise ValueError(f"request {index} list length exceeds contract")
    allowed = set(a) | set(b)
    if any(mid not in allowed for mid in c):
        raise ValueError(f"request {index} c must stay inside a/b")
    out = copy.deepcopy(rec)
    out.update({"requestId": rid.strip(), "uid": uid.strip(), "window": window,
                "edition": edition, "source": source, "execution": execution,
                "a": a, "b": b, "c": c})
    return out


def validate_snapshot_data(data):
    if not isinstance(data, dict):
        raise ValueError("snapshot must be a JSON object")
    for key in ("requests", "movies", "users"):
        if key not in data:
            raise ValueError(f"snapshot must contain {key}")
    if not isinstance(data["requests"], list) or not data["requests"]:
        raise ValueError("snapshot must contain a non-empty requests list")
    if not isinstance(data["movies"], list):
        raise ValueError("snapshot movies must be a list")
    if not isinstance(data["users"], list):
        raise ValueError("snapshot users must be a list")
    seen_requests = set()
    normalized_requests = []
    for idx, rec in enumerate(data["requests"]):
        out = normalize_record(rec, idx)
        if out["requestId"] in seen_requests:
            raise ValueError(f"duplicate requestId at request {idx}")
        seen_requests.add(out["requestId"])
        normalized_requests.append(out)
    seen_movies = set()
    movies = []
    for idx, movie in enumerate(data["movies"]):
        if not isinstance(movie, dict):
            raise ValueError(f"movie {idx} must be an object")
        mid = movie.get("movieId")
        if isinstance(mid, bool) or not isinstance(mid, (str, int)) or not str(mid).strip():
            raise ValueError(f"movie {idx} needs movieId")
        mid = str(mid).strip()
        if mid in seen_movies:
            raise ValueError(f"duplicate movieId at movie {idx}")
        seen_movies.add(mid)
        item = copy.deepcopy(movie)
        item["movieId"] = mid
        if "assetUrls" in item:
            del item["assetUrls"]
        movies.append(item)
    seen_users = set()
    users = []
    for idx, user in enumerate(data["users"]):
        if not isinstance(user, dict):
            raise ValueError(f"user {idx} must be an object")
        uid = user.get("uid")
        if isinstance(uid, bool) or not isinstance(uid, (str, int)) or not str(uid).strip():
            raise ValueError(f"user {idx} needs uid")
        uid = str(uid).strip()
        if uid in seen_users:
            raise ValueError(f"duplicate uid at user {idx}")
        seen_users.add(uid)
        item = copy.deepcopy(user)
        item["uid"] = uid
        users.append(item)
    defaults = data.get("contextDefaults")
    normalized_defaults = None
    if defaults is not None:
        if not isinstance(defaults, dict):
            raise ValueError("contextDefaults must be an object")
        normalized_defaults = copy.deepcopy(defaults)
        for key in ("uid", "requestId", "edition", "source"):
            if defaults.get(key) is not None and not isinstance(defaults.get(key), str):
                raise ValueError(f"contextDefaults {key} must be a string")
        if defaults.get("window") is not None and (isinstance(defaults.get("window"), bool) or defaults.get("window") not in (70, 80)):
            raise ValueError("contextDefaults window must be 70 or 80")
    raw_viewer = data.get("viewer")
    if raw_viewer is not None:
        if isinstance(raw_viewer, bool) or not isinstance(raw_viewer, (str, int)) or not str(raw_viewer).strip():
            raise ValueError("viewer must be a non-empty string")
        viewer_id = str(raw_viewer).strip()
    elif normalized_defaults is not None and isinstance(normalized_defaults.get("uid"), str) and normalized_defaults["uid"].strip():
        viewer_id = normalized_defaults["uid"].strip()
    else:
        viewer_id = None
    if normalized_defaults is not None and viewer_id is not None:
        default_uid = normalized_defaults.get("uid")
        if isinstance(default_uid, str) and default_uid.strip() and default_uid.strip() != viewer_id:
            raise ValueError("contextDefaults uid conflicts with viewer")
        default_request_id = normalized_defaults.get("requestId")
        if isinstance(default_request_id, str) and default_request_id.strip():
            by_id = next((rec for rec in normalized_requests if rec["requestId"] == default_request_id.strip()), None)
            if by_id is not None and by_id["uid"] != viewer_id:
                raise ValueError("contextDefaults requestId belongs to another viewer")
        selector = {}
        if isinstance(default_request_id, str) and default_request_id.strip():
            selector["requestId"] = default_request_id.strip()
        if isinstance(default_uid, str) and default_uid.strip():
            selector["uid"] = default_uid.strip()
        if normalized_defaults.get("window") in (70, 80):
            selector["window"] = normalized_defaults["window"]
        if isinstance(normalized_defaults.get("edition"), str) and normalized_defaults["edition"]:
            selector["edition"] = normalized_defaults["edition"]
        if isinstance(normalized_defaults.get("source"), str) and normalized_defaults["source"]:
            selector["source"] = normalized_defaults["source"]
        matched = [rec for rec in normalized_requests if all(rec.get(key) == value for key, value in selector.items())]
        if any(rec["uid"] != viewer_id for rec in matched):
            raise ValueError("contextDefaults binds another viewer's request")
    out = copy.deepcopy(data)
    out["requests"] = normalized_requests
    out["movies"] = movies
    out["users"] = users
    if normalized_defaults is not None:
        out["contextDefaults"] = normalized_defaults
    if "synthetic" in out and not isinstance(out["synthetic"], bool):
        raise ValueError("synthetic must be boolean")
    if "windows" in out and not isinstance(out["windows"], list):
        raise ValueError("windows must be a list")
    if "editions" in out and not isinstance(out["editions"], list):
        raise ValueError("editions must be a list")
    return out


def setup_synthetic():
    STATE.mode = "synthetic"
    STATE.snapshot = None
    STATE.projection = None
    STATE.asset_paths = {}
    STATE.manifest_assets = {}
    STATE.assets_base = None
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


def setup_snapshot(path, assets_dir=None, asset_manifest=None):
    raw = Path(path).read_text(encoding="utf-8")
    data = json.loads(raw)
    data = validate_snapshot_data(data)
    synthetic = bool(data.get("synthetic", False))
    STATE.mode = "snapshot"
    STATE.snapshot = data
    STATE.projection = None
    STATE.asset_paths = {}
    STATE.manifest_assets = {}
    STATE.assets_base = None
    if assets_dir and not synthetic:
        base, paths, entries = load_asset_manifest(assets_dir, asset_manifest)
        STATE.assets_base = base
        STATE.manifest_assets = entries
        STATE.asset_paths.update(paths)
        # Also accept per-movie relative asset paths declared in the snapshot.
        for movie in data["movies"]:
            mid = movie["movieId"]
            spec = movie.get("assets")
            if not isinstance(spec, dict):
                continue
            merged = dict(entries.get(mid, {}))
            for slot in ASSET_SLOTS:
                if slot in spec:
                    resolved = _resolve_asset(base, spec[slot])
                    if resolved is not None:
                        merged[slot] = resolved
                        STATE.asset_paths[(mid, slot)] = resolved
            if "stills" in spec:
                stills = spec["stills"]
                if not isinstance(stills, list):
                    raise ValueError("movie stills must be a list")
                for idx, rel in enumerate(stills[:MAX_STILLS]):
                    resolved = _resolve_asset(base, rel)
                    if resolved is not None:
                        merged[f"still{idx}"] = resolved
                        STATE.asset_paths[(mid, f"still{idx}")] = resolved
            if merged:
                entries[mid] = merged
            movie.pop("assets", None)
        for movie in data["movies"]:
            urls = asset_urls_for(movie["movieId"], entries)
            if urls:
                movie["assetUrls"] = urls
    else:
        for movie in data["movies"]:
            movie.pop("assets", None)
    defaults = data.get("contextDefaults") or {}
    windows = data.get("windows") if isinstance(data.get("windows"), list) else [70, 80]
    default_window = defaults.get("window") if defaults.get("window") in (70, 80) else None
    if default_window is None:
        valid_windows = [w for w in windows if w in (70, 80)]
        default_window = valid_windows[0] if len(valid_windows) == 1 else 80
    viewer = data.get("viewer")
    if viewer is None and isinstance(defaults.get("uid"), str):
        viewer = defaults.get("uid")
    editions = data.get("editions") if isinstance(data.get("editions"), list) and data.get("editions") else EDITIONS
    current_edition = (data.get("versions") or {}).get("currentEdition") or defaults.get("edition") or "ml32-display-1"
    STATE.info = {
        "mode": "snapshot",
        "synthetic": synthetic,
        "label": data.get("label") or "本机只读快照",
        "viewerUid": viewer,
        "window": default_window,
        "windows": windows or [70, 80],
        "edition": current_edition,
        "editions": editions,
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
    STATE.snapshot = None
    STATE.asset_paths = {}
    STATE.manifest_assets = {}
    STATE.assets_base = None
    if args.assets:
        base, paths, entries = load_asset_manifest(args.assets, args.asset_manifest)
        STATE.assets_base = base
        STATE.manifest_assets = entries
        STATE.asset_paths.update(paths)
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
    STATE.projection = {
        "schema": 1,
        "synthetic": False,
        "label": "本机只读投影（%s · %s）" % (args.engine, STATE.edition),
        "viewer": STATE.info.get("viewerUid"),
        "users": [],
        "movies": [],
        "themes": [],
        "explore": {"tasteTitle": "换换口味", "movieIds": []},
        "requests": [],
        "monitoring": None,
        "features": [],
        "featureLineage": None,
        "strategies": [],
        "experimentRecords": [],
        "versions": {"currentEdition": STATE.edition, "items": [], "comparisons": []},
        "editions": [STATE.edition],
        "windows": [STATE.window],
        "contextDefaults": None,
        "limits": STATE.info["limits"],
        "dataMode": args.engine,
    }
    STATE.initial_attempted = False
    STATE.initial_error = None
    STATE.ask_count = 0
    STATE.hidden_views = {}


def record_from_result(uid, result, window, edition):
    source = result.source
    if source not in ("live", "archive", "rebuild"):
        raise ValueError("response source invalid")
    if result.edition != edition or result.window != window:
        raise ValueError("response mismatch")
    ids = lambda seq: [str(x) for x in seq]
    rec = {
        "requestId": f"local:{source}:{window}:{edition}:{uid}",
        "requestIdOrigin": "local",
        "uid": str(uid),
        "window": int(window),
        "edition": result.edition,
        "source": source,
        "execution": result.execution,
        "historyCount": None,
        "hiddenCount": 0,
        "blockedInfoAvailable": None,
        "profileAvailable": source != "archive",
        "trialAvailable": False,
        "routes": dict(result.routes),
        "a": ids(result.a),
        "b": ids(result.b),
        "c": ids(result.c),
        "candidates": None,
        "timing": None,
        "evidence": {},
    }
    return normalize_record(rec)


def movie_entry(mid, meta=None):
    meta = meta or {}
    out = {
        "movieId": str(mid),
        "title": meta.get("title") or f"影片 {mid}",
        "titleEn": meta.get("titleEn") or "",
        "year": meta.get("year") if isinstance(meta.get("year"), int) else None,
        "genres": list(meta.get("genres") or []),
        "durationMin": None,
        "synopsis": "",
        "director": "",
        "cast": [],
        "stills": [],
        "art": None,
        "heroArt": None,
        "detailArt": None,
        "featured": False,
    }
    urls = asset_urls_for(str(mid), STATE.manifest_assets)
    if urls:
        out["assetUrls"] = urls
    return out


def add_record_to_projection(rec):
    proj = STATE.projection
    if proj is None:
        raise RuntimeError("projection missing")
    existing = next((r for r in proj["requests"] if r["requestId"] == rec["requestId"]), None)
    if existing is not None:
        return existing
    known_movies = {m["movieId"] for m in proj["movies"]}
    for mid in (*rec["a"], *rec["b"], *rec["c"]):
        if mid in known_movies:
            continue
        proj["movies"].append(movie_entry(mid, STATE.catalogue.get(mid)))
        known_movies.add(mid)
    if not any(u["uid"] == rec["uid"] for u in proj["users"]):
        proj["users"].append({"uid": rec["uid"], "name": f"观众 {rec['uid']}",
                              "historyCount": rec.get("historyCount"), "summary": None,
                              "ratings": []})
    proj["requests"].append(rec)
    if proj.get("contextDefaults") is None:
        proj["contextDefaults"] = {
            "uid": rec["uid"], "requestId": rec["requestId"],
            "window": rec["window"], "edition": rec["edition"], "source": rec["source"],
        }
    return rec


def perform_ask_locked(uid, hidden, window, edition):
    proj = STATE.projection
    if proj is None:
        raise RuntimeError("projection missing")
    uid_text = str(uid)
    existing = next((r for r in proj["requests"]
                     if r["uid"] == uid_text and r["window"] == window and r["edition"] == edition), None)
    if existing is None:
        # One shared unfiltered ask per selector. A non-empty hidden request is
        # derived below and never replaces or mutates the default projection.
        result = STATE.ask(uid, [], preview=False)
        STATE.ask_count += 1
        rec = record_from_result(uid, result, window, edition)
        existing = add_record_to_projection(rec)
    if not hidden:
        return existing
    key = (existing["requestId"], frozenset(hidden))
    cached = STATE.hidden_views.get(key)
    if cached is not None:
        return cached
    blocked = {str(mid) for mid in hidden}
    visible = lambda seq: [mid for mid in seq if mid not in blocked]
    a, b, c = visible(existing["a"]), visible(existing["b"]), visible(existing["c"])
    removed = sorted({mid for mid in (*existing["a"], *existing["b"], *existing["c"])
                      if mid in blocked})
    visible_ids = set(a) | set(b) | set(c)
    view = copy.deepcopy(existing)
    view["requestId"] = f"{existing['requestId']}:filtered-view-{len(STATE.hidden_views) + 1}"
    view["a"], view["b"], view["c"] = a, b, c
    view["hiddenCount"] = len(removed)
    view["blockedInfoAvailable"] = False
    if isinstance(view.get("evidence"), dict):
        view["evidence"] = {k: v for k, v in view["evidence"].items() if k in visible_ids}
    view = normalize_record(view)
    STATE.hidden_views[key] = view
    return view


def ensure_initial_projection():
    with STATE.lock:
        if STATE.projection is None:
            return
        if STATE.initial_attempted:
            return
        STATE.initial_attempted = True
        viewer = STATE.info.get("viewerUid")
        if STATE.mode in ("live", "archive") and viewer:
            try:
                uid = int(viewer) if re.fullmatch(r"[0-9]+", str(viewer)) else viewer
                perform_ask_locked(uid, [], STATE.window, STATE.edition)
            except KeyError as exc:
                STATE.initial_error = "unavailable-user" if exc.args == ("unknown snapshot user",) else "request-failed"
            except Exception:
                STATE.initial_error = "request-failed"


def projection_payload():
    ensure_initial_projection()
    with STATE.lock:
        data = copy.deepcopy(STATE.projection)
    if STATE.initial_error and not data.get("requests"):
        data["initialError"] = STATE.initial_error
    return data


def api_response(rec):
    out = copy.deepcopy(rec)
    ids = set(rec["a"]) | set(rec["b"]) | set(rec["c"])
    movies = {}
    for mid in ids:
        meta = STATE.catalogue.get(mid)
        if meta:
            movies[mid] = {"title": meta.get("title"), "year": meta.get("year"), "genres": meta.get("genres")}
    out["movies"] = movies
    return out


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
        raw_hidden = payload.get("hidden", [])
        if not isinstance(raw_hidden, list):
            return {"error": "invalid-request"}
        hidden = []
        seen_hidden = set()
        for item in raw_hidden:
            if isinstance(item, bool) or not isinstance(item, int) or not 0 < item < 2 ** 31:
                return {"error": "invalid-request"}
            if item not in seen_hidden:
                seen_hidden.add(item)
                hidden.append(item)
        with STATE.lock:
            rec = perform_ask_locked(uid, hidden, STATE.window, STATE.edition)
            return api_response(rec)
    except KeyError as exc:
        if exc.args == ("unknown snapshot user",):
            return {"error": "unavailable-user"}
        return {"error": "request-failed"}
    except ValueError as exc:
        if str(exc) in ("invalid-request", "invalid-response"):
            return {"error": str(exc)}
        return {"error": "request-failed"}
    except Exception:
        return {"error": "request-failed"}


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

    def send_asset(self, key):
        path = STATE.asset_paths.get(key)
        if path is None:
            self.send_json({"error": "not-found"}, 404)
            return
        try:
            body = path.read_bytes()
        except OSError:
            self.send_json({"error": "not-found"}, 404)
            return
        self.send_response(200)
        self.send_header("Content-Type", IMAGE_TYPES.get(path.suffix.lower(), "application/octet-stream"))
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path == "/api/info":
            self.send_json(STATE.info)
            return
        if parsed.path == "/api/snapshot":
            if STATE.mode == "snapshot" and STATE.snapshot is not None:
                self.send_json(STATE.snapshot)
            elif STATE.mode in ("live", "archive") and STATE.projection is not None:
                self.send_json(projection_payload())
            else:
                self.send_json({"error": "not-found"}, 404)
            return
        if parsed.path == "/api/projection":
            if STATE.mode in ("live", "archive") and STATE.projection is not None:
                self.send_json(projection_payload())
            elif STATE.mode == "snapshot" and STATE.snapshot is not None:
                self.send_json(STATE.snapshot)
            else:
                self.send_json({"error": "not-found"}, 404)
            return
        if parsed.path.startswith("/api/asset/"):
            rest = parsed.path[len("/api/asset/"):]
            parts = [unquote(part) for part in rest.split("/") if part]
            if len(parts) != 2:
                self.send_json({"error": "not-found"}, 404)
                return
            self.send_asset((parts[0], parts[1]))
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
    parser.add_argument("--assets", type=Path, help="local licensed asset directory containing assets.json")
    parser.add_argument("--asset-manifest", type=Path, help="explicit asset manifest JSON (defaults to <assets>/assets.json)")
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
            setup_snapshot(args.snapshot_file, args.assets, args.asset_manifest)
        else:
            setup_engine(args)
    except Exception as exc:
        print(json.dumps({"status": "blocked", "stage": args.engine,
                          "reason": type(exc).__name__, "detail": str(exc)[:240]}, ensure_ascii=False), flush=True)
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
