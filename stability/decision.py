"""Offline screening, never promotes traffic. Each row is one paired window."""

import json
import math
import sys


def screen(r, relaxed=False):
    try:
        fields = (
            "users",
            "switch",
            "changed10",
            "negative",
            "coverage",
            "base_coverage",
            "empty",
            "base_empty",
        )
        if any(type(r[k]) != int or r[k] < 0 for k in fields):
            raise ValueError
        n = r["users"]
        if not (
            n >= r["switch"] >= r["changed10"] >= r["negative"]
            and n > 0
            and r["base_coverage"] > 0
            and max(r["empty"], r["base_empty"]) <= n
        ):
            raise ValueError
        for k in ("cpu", "recall", "ndcg"):
            if (
                len(r[k]) != 3
                or any(
                    not math.isfinite(x) or type(x) not in (int, float) for x in r[k]
                )
                or r[k][1] > r[k][2]
            ):
                raise ValueError
        if (
            type(r["p95_ratio"]) not in (float, int)
            or not math.isfinite(r["p95_ratio"])
            or r["p95_ratio"] <= 0
        ):
            raise ValueError
    except (KeyError, ValueError, TypeError, OverflowError):
        return "HOLD", ["missing_or_invalid"]
    if not r["switch"]:
        return "HOLD", ["unchanged"]
    caps = {"switch": 0.15, "changed10": 0.1, "negative": 0.01}
    limits = {"ndcg": -0.001, "recall": -0.002}
    bad = [k for k, t in caps.items() if r[k] / n > t * (2 if relaxed else 1)]
    bad.extend(k for k, t in limits.items() if r[k][0] < t)
    if r["coverage"] / r["base_coverage"] < 0.98:
        bad.append("coverage")
    if r["empty"] > r["base_empty"]:
        bad.append("empty")
    if r["p95_ratio"] > 1.05:
        bad.append("p95")
    if bad:
        return "REJECT", bad
    uncertain = [k + "_CI" for k, t in limits.items() if r[k][1] < t]
    benefit = [k for k in limits if r[k][1] > 0]
    if r["cpu"][2] <= -0.05:
        benefit.append("cpu")
    if not benefit:
        uncertain.append("no_gain")
    return ("HOLD", uncertain) if uncertain else ("REVIEW", benefit)


if __name__ == "__main__":
    with open(sys.argv[1]) as f:
        rows = json.load(f)
    for r in rows:
        for relax in (False, True):
            status, why = screen(r, relax)
            print(
                "GATE",
                r["window"],
                r["name"],
                "relaxed" if relax else "strict",
                status,
                ",".join(why),
            )
