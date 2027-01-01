"""Single local entry point for archive, live recommendations and strict replay."""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
sys.path[:0] = [str(ROOT / d) for d in ("discovery", "stability", "adaptive", "roles", "research")]

from movie_engine import MODES, session


def serve(request, lines, emit):
    for line in lines:
        try:
            obj = json.loads(line)
            if not isinstance(obj, dict) or set(obj) - {"uid", "hidden", "policy", "preview"}:
                raise ValueError
            policy = obj.get("policy", "C")
            preview = obj.get("preview", False)
            hidden = obj.get("hidden", [])
            if ("uid" not in obj or policy not in ("A", "B", "C") or type(preview) is not bool
                    or (preview and policy != "C") or not isinstance(hidden, list)):
                raise ValueError
            from movie_engine import validate
            validate(obj["uid"], hidden)
        except (ValueError, TypeError):
            emit({"error": "invalid-request"})
            continue
        try:
            result = request(obj["uid"], hidden, preview=preview)
            out = dict(source=result.source, edition=result.edition, window=result.window,
                       execution=result.execution, routes=dict(result.routes), policy=policy,
                       movies=result.movies(policy))
            if preview:
                out["html"] = result.html
        except KeyError as exc:
            out = {"error": "unavailable-user" if exc.args == ("unknown snapshot user",)
                   else "request-failed"}
        except Exception:
            out = {"error": "request-failed"}
        emit(out)


def emit(value):
    print(json.dumps(value, ensure_ascii=False, allow_nan=False), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    archive = sub.add_parser("archive", help="P4 t80 top ten from the exported MovieLab-P4.html")
    archive.add_argument("file", type=Path)
    archive.add_argument("--check", action="store_true", help="validate all stored C lists and exit")
    for command in ("live", "preflight", "replay", "bench"):
        p = sub.add_parser(command)
        p.add_argument("installation", type=Path)
        if command != "preflight":
            p.add_argument("scratch", type=Path)
        if command == "live":
            p.add_argument("--window", type=int, choices=(70, 80), required=True)
            p.add_argument("--mode", choices=MODES, default="base")
            p.add_argument("--catalogue", type=Path, help="directory containing movies.csv")
        if command == "bench":
            p.add_argument("--candidate", choices=("w-only", "all"), required=True)
            p.add_argument("--pairs", type=int, default=3)
    args = parser.parse_args()
    try:
        if args.command == "archive":
            if args.check:
                from p4_archive import read_all
                rows = read_all(args.file)
                emit(dict(source="archive", window=80, matched=len(rows),
                          empty=sum(not lists[2] for lists in rows.values())))
                return 0
            params = dict(archive=args.file)
        elif args.command == "live":
            params = dict(installation=args.installation.resolve(), scratch=args.scratch.resolve(),
                          window=args.window, mode=args.mode,
                          catalogue=args.catalogue.resolve() if args.catalogue else None)
        elif args.command == "preflight":
            import replay_preflight as pf
            root = args.installation.resolve()
            rows = [pf.scan(root, w, n, pf.guard.pinned(w)) for w, n in pf.AUDIENCE.items()]
            emit(rows)
            return 2 if any(r["issues"] for r in rows) else int(any(r["selector"] == "absent" for r in rows))
        else:
            import checked_replay
            import paired_cost
            root, scratch = args.installation.resolve(), args.scratch.resolve()
            if args.command == "bench":
                code, report = paired_cost.run(root, scratch, args.pairs, args.candidate)
            else:
                code, report = checked_replay.run(root, scratch)
            emit(report)
            return code
        with session(**params) as request:
            serve(request, sys.stdin, emit)
        return 0
    except Exception:
        emit(dict(status="blocked", stage=args.command))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
