#!/usr/bin/env python3
"""Capture one verified offline rebuild ask per uid as JSON Lines.

Run this in a fresh private interpreter on the verified M4 working copy, from
the repository root, after `discovery/mac_candidate.py compare SHA` printed
MATCHED. It follows the same staging and digest checks as mac_candidate.py,
calls one and only one ask(uid, hidden, preview=False) per uid, and emits the
a/b/c/routes/source/edition fields consumed by make_rebuild_snapshot.py.

This tool is offline only: frontend/serve.py never imports it and the
candidate is never loaded into the long-running local server. It writes no
model files, never changes the protected engine, P4 archive, frozen reference
or t90, and must not be run in the public sandbox without the verified
external working copy.
"""
import argparse
import hashlib
import json
import os
import sys
from pathlib import Path

VERSION = "ml32-mac-rebuild-1"


def read_uids(args):
    uids = []
    for value in args.uid or []:
        uids.append(value)
    if args.uids_file:
        for lineno, raw in enumerate(args.uids_file.read_text(encoding="utf-8").splitlines(), 1):
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            try:
                uids.append(int(line))
            except ValueError:
                raise ValueError(f"uids file line {lineno}: integer uid required") from None
    out = []
    seen = set()
    for uid in uids:
        if isinstance(uid, bool) or not isinstance(uid, int) or not 0 < uid < 2**31:
            raise ValueError("uid must be a positive 32-bit integer")
        if uid not in seen:
            seen.add(uid)
            out.append(uid)
    if not out:
        raise ValueError("at least one --uid or --uids-file entry is required")
    return out


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--digest", required=True, help="LOCAL ONLY sha256 printed by mac_candidate build")
    parser.add_argument("--window", type=int, choices=(70, 80), required=True)
    parser.add_argument("--uid", type=int, action="append", help="repeatable audience uid")
    parser.add_argument("--uids-file", type=Path, help="one positive integer uid per line (# comments allowed)")
    parser.add_argument("--out", type=Path, required=True, help="output JSONL path")
    parser.add_argument("--force", action="store_true", help="overwrite existing output file")
    args = parser.parse_args(argv)
    try:
        if args.out.exists() and not args.force:
            raise ValueError("output exists; pass --force to overwrite")
        uids = read_uids(args)
        for name in ("ML32", "TMPDIR"):
            if not os.environ.get(name):
                raise ValueError(f"{name} environment variable is required")
        repo = Path.cwd()
        sys.path[:0] = [str(repo / d) for d in ("research", "adaptive", "roles", "stability", "discovery")]
        import movie_engine
        import replay_preflight as pf
        import unified as engine
        import loader_guard as guard

        # Process-local study namespace, matching discovery/mac_candidate.py.
        engine.VERSION = VERSION
        engine.EXPECTED = engine.STORE / "mac-display.json"
        pf.DISPLAY = str(engine.EXPECTED)

        raw = (engine.STORE / "mac-candidate.json").read_bytes()
        if hashlib.sha256(raw).hexdigest() != args.digest:
            raise ValueError("local candidate changed")
        pins = json.loads(raw)
        pin = pins[str(args.window)]
        if pin["edition"] != VERSION or set(pin["files"]) != set(map(str, engine.required(args.window))):
            raise ValueError("candidate layout")

        records = []
        scratch = Path(os.environ["TMPDIR"])
        with guard.stage(repo, scratch, pin, engine.required(args.window)) as root:
            index = engine.Index(args.window, VERSION, pin, root)
            worker = engine.Worker(index, "base")
            ask = movie_engine.projector(worker, index, args.window, VERSION,
                                         Path(os.environ["ML32"]), source="rebuild")
            for uid in uids:
                # Single calculation per uid; never call ask three times for A/B/C.
                result = ask(uid, movie_engine.validate(uid, []), False)
                if result.source != "rebuild" or result.edition != VERSION or result.window != args.window:
                    raise ValueError("unexpected rebuild response metadata")
                records.append({
                    "uid": str(uid),
                    "source": result.source,
                    "edition": result.edition,
                    "window": result.window,
                    "execution": result.execution,
                    "routes": dict(result.routes),
                    "a": [str(x) for x in result.a],
                    "b": [str(x) for x in result.b],
                    "c": [str(x) for x in result.c],
                })
                del result_uid
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(
            "".join(json.dumps(record, ensure_ascii=False) + "\n" for record in records),
            encoding="utf-8",
        )
        print(json.dumps({
            "status": "ok",
            "out": str(args.out),
            "requests": len(records),
            "window": args.window,
            "edition": VERSION,
        }, ensure_ascii=False))
        return 0
    except Exception as exc:
        print(json.dumps({"status": "blocked", "reason": type(exc).__name__, "detail": str(exc)[:240]}, ensure_ascii=False))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
