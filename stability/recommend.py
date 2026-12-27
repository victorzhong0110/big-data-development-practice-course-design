"""Local, private JSON Lines adapter for the pinned A/B/C replay. Does not persist requests."""

import argparse
import json
import sys

from unified import VERSION, Worker, open_index


def respond(worker, line):
    try:
        request = json.loads(line)
        if (
            not isinstance(request, dict)
            or set(request) - {"uid", "policy"}
            or type(request.get("uid")) is not int
        ):
            raise ValueError
        policy = request.get("policy", "C")
        if policy not in ("A", "B", "C"):
            raise ValueError
        uid = request["uid"]
        if not 0 < uid < 2**31:
            raise ValueError
    except (ValueError, TypeError):
        return {"error": "invalid request"}
    try:
        result = worker.recommend(uid)
    except KeyError as exc:
        if exc.args != ("unknown snapshot user",):
            raise
        return {"error": "unavailable user"}
    return {
        "edition": result.edition,
        "window": result.window,
        "execution": result.execution,
        "policy": policy,
        "movies": result.movies(policy),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--edition", choices=[VERSION], required=True)
    parser.add_argument("--window", type=int, choices=[70, 80], required=True)
    parser.add_argument("--mode", choices=["base", "all"], default="base")
    args = parser.parse_args()
    worker = Worker(open_index(args.window, args.edition), args.mode)
    for line in sys.stdin:
        print(json.dumps(respond(worker, line), separators=(",", ":")), flush=True)


if __name__ == "__main__":
    main()
