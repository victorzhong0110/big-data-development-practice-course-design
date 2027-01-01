#!/usr/bin/env python3
"""Build a minimal local read-only snapshot from offline ml32-mac-rebuild-1 asks.

Input is JSON Lines produced once on the verified M4 external working copy, one
object per requested uid with: uid, source=rebuild, edition=ml32-mac-rebuild-1,
window, execution, routes, and ordered a/b/c lists. This tool is a pure local
transform: it never loads a model, never calls a service, and never changes the
protected engine, P4 archive, frozen reference, or t90. The output is validated
with the same snapshot contract as frontend/serve.py.
"""
import argparse
import csv
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import serve  # noqa: E402

VERSION = "ml32-mac-rebuild-1"


def parse_catalogue(path):
    if path is None:
        return {}
    file_path = path / "movies.csv" if path.is_dir() else path
    out = {}
    with file_path.open("r", encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            mid = (row.get("movieId") or "").strip()
            if not mid:
                continue
            title = (row.get("title") or "").strip()
            year = None
            match = re.search(r"\s*\((\d{4})\)\s*$", title)
            if match:
                year = int(match.group(1))
                title = title[:match.start()].strip()
            genres = [g.strip() for g in (row.get("genres") or "").split("|")
                      if g.strip() and g.strip() != "(no genres listed)"]
            out[mid] = {"title": title, "year": year, "genres": genres}
    return out


def read_ask_lines(path):
    records = []
    with path.open("r", encoding="utf-8") as handle:
        for lineno, raw in enumerate(handle, 1):
            line = raw.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(f"line {lineno}: invalid JSON: {exc.msg}") from None
            if not isinstance(obj, dict):
                raise ValueError(f"line {lineno}: object required")
            uid = obj.get("uid")
            if isinstance(uid, bool) or not isinstance(uid, (str, int)) or not str(uid).strip():
                raise ValueError(f"line {lineno}: uid required")
            if obj.get("source") != "rebuild":
                raise ValueError(f"line {lineno}: source must be rebuild")
            if obj.get("edition") != VERSION:
                raise ValueError(f"line {lineno}: edition must be {VERSION}; do not mix ml32-display-1")
            window = obj.get("window")
            if isinstance(window, bool) or window not in (70, 80):
                raise ValueError(f"line {lineno}: window must be 70 or 80")
            uid_text = str(uid).strip()
            rec = {
                "requestId": f"local:rebuild:{window}:{VERSION}:{uid_text}",
                "requestIdOrigin": "local",
                "uid": uid_text,
                "window": window,
                "edition": VERSION,
                "source": "rebuild",
                "execution": obj.get("execution"),
                "historyCount": None,
                "hiddenCount": 0,
                "blockedInfoAvailable": None,
                "profileAvailable": False,
                "trialAvailable": False,
                "routes": obj.get("routes") if obj.get("routes") is not None else {},
                "a": obj.get("a"),
                "b": obj.get("b"),
                "c": obj.get("c"),
                "candidates": None,
                "timing": None,
                "evidence": {},
            }
            records.append(serve.normalize_record(rec, len(records)))
    if not records:
        raise ValueError("ask output contains no requests")
    return records


def build_snapshot(records, catalogue, viewer):
    ids = []
    seen = set()
    for rec in records:
        for mid in (*rec["a"], *rec["b"], *rec["c"]):
            if mid not in seen:
                seen.add(mid)
                ids.append(mid)
    movies = []
    for mid in ids:
        meta = catalogue.get(mid)
        if not meta:
            continue
        movies.append({
            "movieId": mid,
            "title": meta["title"],
            "titleEn": "",
            "year": meta["year"],
            "genres": meta["genres"],
            "durationMin": None,
            "synopsis": "",
            "director": "",
            "cast": [],
            "stills": [],
            "art": None,
            "heroArt": None,
            "detailArt": None,
            "featured": False,
        })
    users = []
    seen_users = set()
    for rec in records:
        if rec["uid"] in seen_users:
            continue
        seen_users.add(rec["uid"])
        users.append({
            "uid": rec["uid"],
            "name": f"观众 {rec['uid']}",
            "historyCount": None,
            "summary": None,
            "ratings": [],
        })
    chosen = records[0]
    if viewer is not None:
        chosen = next((r for r in records if r["uid"] == str(viewer)), None)
        if chosen is None:
            raise ValueError(f"viewer {viewer} has no request in this ask output")
    windows = sorted({r["window"] for r in records})
    snapshot = {
        "schema": 1,
        "synthetic": False,
        "label": "本机重建最小只读快照（ml32-mac-rebuild-1）",
        "viewer": chosen["uid"],
        "users": users,
        "movies": movies,
        "themes": [],
        "explore": {"tasteTitle": "换换口味", "movieIds": []},
        "requests": records,
        "monitoring": None,
        "features": [],
        "featureLineage": None,
        "strategies": [],
        "experimentRecords": [],
        "versions": {
            "currentEdition": VERSION,
            "items": [{"edition": VERSION, "name": "本机重建快照", "role": "baseline"}],
            "comparisons": [],
        },
        "editions": [VERSION],
        "windows": windows,
        "contextDefaults": {
            "uid": chosen["uid"],
            "requestId": chosen["requestId"],
            "window": chosen["window"],
            "edition": chosen["edition"],
            "source": chosen["source"],
        },
        "limits": {
            "note": "最小只读快照：只含本机离线单次计算的有序榜与目录元信息；不含模型、训练数据或真实 HTML。",
        },
    }
    return serve.validate_snapshot_data(snapshot)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ask-output", type=Path, required=True, help="JSONL from one-shot offline rebuild asks")
    parser.add_argument("--catalogue", type=Path, help="movies.csv or its directory (metadata only)")
    parser.add_argument("--viewer", help="uid of the default viewer/request (default: first request)")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--force", action="store_true", help="overwrite existing output file")
    args = parser.parse_args(argv)
    try:
        catalogue = parse_catalogue(args.catalogue)
        records = read_ask_lines(args.ask_output)
        snapshot = build_snapshot(records, catalogue, args.viewer)
        if args.out.exists() and not args.force:
            raise ValueError("output exists; pass --force to overwrite")
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps({
            "status": "ok",
            "out": str(args.out),
            "requests": len(snapshot["requests"]),
            "movies": len(snapshot["movies"]),
            "users": len(snapshot["users"]),
            "windows": snapshot["windows"],
            "edition": VERSION,
        }, ensure_ascii=False))
        return 0
    except Exception as exc:
        print(json.dumps({"status": "blocked", "reason": type(exc).__name__, "detail": str(exc)[:240]}, ensure_ascii=False))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
