#!/usr/bin/env python3
"""Independent release gate for the stability study (RAP independent-gate module).

Pure standard library, read-only: no training, no network, no deployment. It
reads a JSON array of candidate rows and prints a JSON array with one verdict
per row: REJECT, HOLD or REVIEW. REVIEW only means "worth further independent
follow-up"; it is never an automatic deployment decision.

Thresholds come from stability/README.md ("筛查示例", stability/00-study @
c738679e23ad9a175c5ca283f411fcd6c06b2a39):

  main line      ndcg 95% lower >= -0.001, recall 95% lower >= -0.002,
                 coverage >= 98% of base coverage, empty <= base_empty,
                 switch/users <= 15%, changed10/users <= 10%,
                 negative/users <= 1%, p95_ratio <= 1.05.
  relaxed line   only switch <= 30%, changed10 <= 20%, negative <= 2% are
                 relaxed; every other line keeps the main threshold.
  positive gain  at least one of: ndcg lower > 0, recall lower > 0 or
                 cpu 95% upper <= -0.05 (cpu is a relative change).

Each input row is an object with: window (70/80), name, users, switch,
changed10, negative, coverage, base_coverage, empty, base_empty (the last
eight are counts), ndcg, recall, cpu (each [mean diff, 95% lower, 95% upper])
and p95_ratio.

Verdict rules and their precedence (recorded for the independent reviewer):
  1. missing, None, non-numeric, NaN/Infinity, malformed interval, users <= 0,
     any count above users, negative counts, counts not satisfying
     users >= switch >= changed10 >= negative, empty/base_empty above users,
     base_coverage <= 0, invalid window/name/p95_ratio -> HOLD. Missing data
     never passes.
  2. a point estimate violating a quality or protection line -> REJECT:
       quality      ndcg mean < -0.001 or recall mean < -0.002 (the two
                    screening tolerances applied to the point estimate),
       protection   coverage < 98% of base, empty > base_empty,
                    switch / changed10 / negative rate above this line's caps,
                    p95_ratio > 1.05.
  3. no switch (switch == 0) -> HOLD ("no change is not released");
     a 95% lower bound below the quality floor (with an acceptable mean) ->
     HOLD ("interval insufficient");
     no positive gain evidence -> HOLD.
  4. otherwise -> REVIEW.

Interpretation notes:
  * The README states no CPU mean-difference protection line, so none is
    invented here; cpu only enters the positive-gain test.
  * Rates and the 98% coverage rule are compared with exact rational
    arithmetic; decimal fields are compared as Decimal(str(value)) so that
    boundary values such as -0.001, 1.05 or -0.05 behave exactly as written.
  * Counts must be JSON integers (not floats, strings or booleans).
  * Unknown extra keys in a row are ignored.

Usage:
  python3 stability/independent.py rows.json     # or '-' / no argument for stdin
  python3 stability/test_independent.py          # stdlib unittest suite
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from decimal import Decimal, InvalidOperation
from fractions import Fraction

WINDOWS = (70, 80)

QUALITY_FLOOR = {"ndcg": Decimal("-0.001"), "recall": Decimal("-0.002")}
COVERAGE_PERCENT = 98
P95_MAX = Decimal("1.05")
CPU_GAIN_MAX = Decimal("-0.05")

MAIN_LIMITS = {
    "switch": Fraction(15, 100),
    "changed10": Fraction(10, 100),
    "negative": Fraction(1, 100),
}
RELAXED_LIMITS = {
    "switch": Fraction(30, 100),
    "changed10": Fraction(20, 100),
    "negative": Fraction(2, 100),
}

COUNT_FIELDS = (
    "users",
    "switch",
    "changed10",
    "negative",
    "coverage",
    "base_coverage",
    "empty",
    "base_empty",
)
INTERVAL_FIELDS = ("ndcg", "recall", "cpu")
PER_USER_FIELDS = ("switch", "changed10", "negative")


def _decimal(value):
    """Return a finite Decimal for a JSON int/float (never bool), else None."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if isinstance(value, float) and not math.isfinite(value):
        return None
    try:
        return Decimal(str(value))
    except InvalidOperation:
        return None


def _count(value):
    """Return a non-negative JSON integer (never bool or float), else None."""
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        return None
    return value


def _fmt(number):
    """Plain decimal string without trailing zeros or exponent."""
    text = format(number.normalize(), "f")
    return "0" if text == "-0" else text


def _percent(fraction):
    return f"{float(fraction) * 100:.2f}%"


def parse_row(row):
    """Validate one row. Returns (parsed, problems); parsed is None for non-objects."""
    if not isinstance(row, dict):
        return None, ["invalid: row is not a JSON object"]
    problems = []
    parsed = {}

    if "name" not in row:
        problems.append("missing: name")
        parsed["name"] = None
    elif not isinstance(row["name"], str) or not row["name"].strip():
        problems.append("invalid: name (expected a non-empty string)")
        parsed["name"] = row["name"]
    else:
        parsed["name"] = row["name"]

    if "window" not in row:
        problems.append("missing: window")
        parsed["window"] = None
    elif (
        isinstance(row["window"], bool)
        or not isinstance(row["window"], int)
        or row["window"] not in WINDOWS
    ):
        problems.append(f"invalid: window {row['window']!r} (expected 70 or 80)")
        parsed["window"] = row["window"]
    else:
        parsed["window"] = row["window"]

    for field in COUNT_FIELDS:
        if field not in row:
            problems.append(f"missing: {field}")
            continue
        value = _count(row[field])
        if value is None:
            problems.append(f"invalid: {field} (expected a non-negative integer)")
            continue
        parsed[field] = value

    if "users" in parsed and parsed["users"] <= 0:
        problems.append("invalid: users must be a positive integer")
    else:
        if "users" in parsed:
            for field in ("empty", "base_empty"):
                if field in parsed and parsed[field] > parsed["users"]:
                    problems.append(
                        f"invalid: {field} {parsed[field]} exceeds users {parsed['users']}"
                    )
            if all(field in parsed for field in ("users",) + PER_USER_FIELDS):
                if not (
                    parsed["users"]
                    >= parsed["switch"]
                    >= parsed["changed10"]
                    >= parsed["negative"]
                ):
                    problems.append(
                        "invalid: counts must satisfy "
                        "users >= switch >= changed10 >= negative"
                    )

    if "base_coverage" in parsed and parsed["base_coverage"] <= 0:
        problems.append("invalid: base_coverage must be a positive integer")

    for field in INTERVAL_FIELDS:
        if field not in row:
            problems.append(f"missing: {field}")
            continue
        value = row[field]
        if not isinstance(value, list) or len(value) != 3:
            problems.append(f"invalid: {field} (expected [mean, lower, upper])")
            continue
        numbers = [_decimal(item) for item in value]
        if any(item is None for item in numbers):
            problems.append(
                f"invalid: {field} contains a missing, non-numeric or non-finite value"
            )
            continue
        mean, lower, upper = numbers
        if not lower <= mean <= upper:
            problems.append(
                f"invalid: {field} must satisfy lower <= mean <= upper"
            )
            continue
        parsed[field] = (mean, lower, upper)

    if "p95_ratio" not in row:
        problems.append("missing: p95_ratio")
    else:
        ratio = _decimal(row["p95_ratio"])
        if ratio is None or ratio <= 0:
            problems.append("invalid: p95_ratio (expected a positive number)")
        else:
            parsed["p95_ratio"] = ratio

    return parsed, problems


def evaluate(parsed, limits):
    """Return (verdict, reasons) for one screen line on a fully valid row."""
    violations = []
    for field in ("ndcg", "recall"):
        mean, _, _ = parsed[field]
        floor = QUALITY_FLOOR[field]
        if mean < floor:
            violations.append(
                f"reject_quality: {field} mean {_fmt(mean)} < {_fmt(floor)}"
            )

    coverage, base_coverage = parsed["coverage"], parsed["base_coverage"]
    if coverage * 100 < COVERAGE_PERCENT * base_coverage:
        needed = -(-COVERAGE_PERCENT * base_coverage // 100)
        violations.append(
            "reject_protection: coverage "
            f"{coverage} < {COVERAGE_PERCENT}% of base {base_coverage} (needs >= {needed})"
        )

    if parsed["empty"] > parsed["base_empty"]:
        violations.append(
            f"reject_protection: empty {parsed['empty']} > base_empty {parsed['base_empty']}"
        )

    users = parsed["users"]
    for field in PER_USER_FIELDS:
        rate = Fraction(parsed[field], users)
        limit = limits[field]
        if rate > limit:
            violations.append(
                f"reject_protection: {field} rate {parsed[field]}/{users} "
                f"= {_percent(rate)} > {_percent(limit)}"
            )

    if parsed["p95_ratio"] > P95_MAX:
        violations.append(
            f"reject_protection: p95_ratio {_fmt(parsed['p95_ratio'])} > {_fmt(P95_MAX)}"
        )

    if violations:
        return "REJECT", violations

    holds = []
    if parsed["switch"] == 0:
        holds.append("hold: no_switch (0 users switched; no change is not released)")

    for field in ("ndcg", "recall"):
        mean, lower, _ = parsed[field]
        floor = QUALITY_FLOOR[field]
        if lower < floor:
            holds.append(
                f"hold: interval insufficient: {field} lower {_fmt(lower)} < "
                f"{_fmt(floor)} (mean {_fmt(mean)})"
            )

    gains = []
    if parsed["ndcg"][1] > 0:
        gains.append(f"gain: ndcg lower {_fmt(parsed['ndcg'][1])} > 0")
    if parsed["recall"][1] > 0:
        gains.append(f"gain: recall lower {_fmt(parsed['recall'][1])} > 0")
    if parsed["cpu"][2] <= CPU_GAIN_MAX:
        gains.append(
            f"gain: cpu upper {_fmt(parsed['cpu'][2])} <= {_fmt(CPU_GAIN_MAX)}"
        )
    if not gains:
        holds.append(
            "hold: no positive gain evidence "
            "(need ndcg lower > 0, recall lower > 0 or cpu upper <= -0.05)"
        )

    if holds:
        return "HOLD", holds

    return "REVIEW", gains + [
        "review: passes this screen line; worth follow-up only, no automatic deployment"
    ]


def judge(row):
    """Judge one input row against the main line and the relaxed sensitivity line."""
    parsed, problems = parse_row(row)
    window = None if parsed is None else parsed.get("window")
    name = None if parsed is None else parsed.get("name")
    if problems:
        reasons = ["hold: missing or invalid input never passes"] + problems
        return {
            "window": window,
            "name": name,
            "verdict": "HOLD",
            "reasons": reasons,
            "relaxed": {"verdict": "HOLD", "reasons": list(reasons)},
        }
    verdict, reasons = evaluate(parsed, MAIN_LIMITS)
    relaxed_verdict, relaxed_reasons = evaluate(parsed, RELAXED_LIMITS)
    return {
        "window": window,
        "name": name,
        "verdict": verdict,
        "reasons": reasons,
        "relaxed": {"verdict": relaxed_verdict, "reasons": relaxed_reasons},
    }


def judge_all(rows):
    return [judge(row) for row in rows]


def load_rows(stream):
    rows = json.load(stream)
    if not isinstance(rows, list):
        raise ValueError("input must be a JSON array of row objects")
    return rows


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Independent release gate: JSON array in, verdicts out."
    )
    parser.add_argument(
        "input",
        nargs="?",
        default="-",
        help="JSON array file; '-' or omitted reads standard input",
    )
    args = parser.parse_args(argv)
    try:
        if args.input == "-":
            rows = load_rows(sys.stdin)
        else:
            with open(args.input, encoding="utf-8") as handle:
                rows = load_rows(handle)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"independent gate: cannot read input: {exc}", file=sys.stderr)
        return 2
    json.dump(judge_all(rows), sys.stdout, ensure_ascii=False, indent=2)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
