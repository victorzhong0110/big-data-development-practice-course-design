"""Independent stdlib consistency audit for 08-fraction and 09-census evidence.

Run from repository root: python3 stability/test_deepseek_fraction.py

This file reads only aggregate evidence logs and JSON on this branch; it never
touches private data, user identifiers, or the network. It complements (does
not replace) the original experiment scripts.

Rounding tolerances (measured against the archived logs):
- Integer counts / identities: exact.
- TOL_PAIR = 2e-8: OUTCOME deltas vs PAIR means and fraction.json means
  (both stored at 8 decimals; observed max 1.0e-8).
- TOL_WEIGHTED = 2e-7: overall deltas reconstructed from GROUP / MOVE means
  stored at 7 decimals (observed max 3.8e-8).
- TOL_MATCH = 2e-8: matched observed/expected vs MOVE-derived contributions
  (observed max 6.0e-9).
- TOL_ROUTE = 1e-7: route ratio / amortized saving arithmetic from 7-decimal
  means (observed max 4.6e-8).
- TOL_CENSUS = 1e-7: census.log ratio recomputation against its 7-decimal
  field (observed max 1.5e-8); reported tables use 3/4/6-decimal rounding.

Unverifiable from aggregate logs (documented, not asserted as replayed):
per-user outcomes, hash buckets, leaf membership, tree fits, per-user
bootstrap draws, matched 10,000-draw random quantiles, route timing samples,
census timing samples, the 512-sample transition counts (38 / 24), and exact
per-salt bootstrap interval lower bounds. Tests below only verify internal
arithmetic, identities, and the claims printed in FRACTION.md.
"""

from __future__ import annotations

import ast
import copy
import functools
import json
import re
import unittest
from pathlib import Path

import independent

ROOT = Path(__file__).resolve().parent
EVIDENCE = ROOT / "evidence"
REPORT = ROOT / "FRACTION.md"

USERS = {70: 6299, 80: 6542}
ACTIONS = {"ST", "ALS5", "ALS15", "ALS25", "ALS40", "DS", "B"}

TOL_PAIR = 2e-8
TOL_WEIGHTED = 2e-7
TOL_MATCH = 2e-8
TOL_ROUTE = 1e-7
TOL_CENSUS = 1e-7


def _int(x):
    return int(round(float(x)))


def _read(name):
    return (EVIDENCE / name).read_text()


@functools.lru_cache(maxsize=None)
def parse_fraction_log(text=None):
    text = _read("fraction.log") if text is None else text
    out, groups, moves, pair, salt = {}, {}, {}, {}, {}
    alloc, part, extra, screen = {}, {}, {}, {}
    for line in text.splitlines():
        t = line.split()
        if not t:
            continue
        head = t[0]
        if head == "OUTCOME":
            out[(int(t[1]), t[2])] = list(map(float, t[3:]))
        elif head == "GROUP":
            groups.setdefault((int(t[1]), t[2]), []).append(
                dict(
                    ix=int(t[3]),
                    n=int(t[4]),
                    moved=int(t[5]),
                    ch=int(t[6]),
                    neg=int(t[7]),
                    pos=int(t[8]),
                    ndcg=float(t[9]),
                    recall=float(t[10]),
                )
            )
        elif head == "MOVE":
            moves.setdefault((int(t[1]), t[2]), []).append(
                dict(
                    old=t[3],
                    new=t[4],
                    n=int(t[5]),
                    ch=int(t[6]),
                    neg=int(t[7]),
                    pos=int(t[8]),
                    ndcg=float(t[9]),
                    recall=float(t[10]),
                )
            )
        elif head == "PAIR":
            pair[(int(t[1]), t[2])] = list(map(float, t[3:]))
        elif head == "SALT":
            salt[(int(t[1]), t[2])] = (
                int(t[3]),
                int(t[4]),
                list(map(float, t[5:])),
            )
        elif head == "ALLOC":
            alloc[int(t[1])] = tuple(int(x) for x in t[2:5]) + (float(t[5]),)
        elif head == "PART":
            part[int(t[1])] = (int(t[2]), float(t[3]), int(t[4]))
        elif head == "EXTRA_MS":
            extra[int(t[1])] = float(t[2])
        elif head == "SCREEN":
            m = re.match(r"^SCREEN (\d+) (\S+) (\(.*?\)) (\(.*?\))$", line)
            assert m, line
            screen[(int(m.group(1)), m.group(2))] = (
                ast.literal_eval(m.group(3)),
                ast.literal_eval(m.group(4)),
            )
    return dict(
        out=out,
        groups=groups,
        moves=moves,
        pair=pair,
        salt=salt,
        alloc=alloc,
        part=part,
        extra=extra,
        screen=screen,
    )


@functools.lru_cache(maxsize=None)
def parse_fraction_json():
    rows = json.loads(_read("fraction.json"))
    return {(r["window"], r["name"]): r for r in rows}


@functools.lru_cache(maxsize=None)
def parse_matched():
    entries = {}
    no_part = set()
    for line in _read("matched.log").splitlines():
        t = line.split()
        if not t:
            continue
        if t[0] == "NO_PART":
            no_part.add(int(t[1]))
        elif t[0] == "MATCH":
            entries[(int(t[1]), t[2])] = dict(
                n=int(t[3]), nsel=int(t[4]), vals=list(map(float, t[5:]))
            )
    return entries, no_part


@functools.lru_cache(maxsize=None)
def parse_route():
    rows = {}
    for line in _read("route.log").splitlines():
        t = line.split()
        if t and t[0] == "ROUTE":
            rows[t[3]] = dict(
                old=t[1],
                new=t[2],
                n=int(t[4]),
                xm=float(t[5]),
                ym=float(t[6]),
                ratio=float(t[7]),
                lo=float(t[8]),
                hi=float(t[9]),
                wlo=float(t[10]),
                whi=float(t[11]),
                sav=float(t[12]),
            )
    return rows


@functools.lru_cache(maxsize=None)
def parse_fraction_time():
    rows = {}
    for line in _read("fraction-time.log").splitlines():
        t = line.split()
        if t and t[0] == "TIME":
            rows[(int(t[1]), t[2])] = list(map(float, t[5:]))
    return rows


@functools.lru_cache(maxsize=None)
def parse_census():
    times = {}
    meta = {}
    for line in _read("census.log").splitlines():
        t = line.split()
        if not t:
            continue
        if t[0] == "TIME":
            key = t[2]
            meta[key] = (int(t[1]), int(t[3]), int(t[4]))
            times[key] = list(map(float, t[5:]))
    screen = {}
    for line in _read("census-screen.log").splitlines():
        m = re.match(r"^CENSUS (\S+) ([\d.]+) (\(.*?\)) (\(.*?\))$", line)
        assert m, line
        screen[m.group(1)] = (
            float(m.group(2)),
            ast.literal_eval(m.group(3)),
            ast.literal_eval(m.group(4)),
        )
    return times, meta, screen


def validate_outcome_row(out, row, pair, base):
    if _int(out[2]) != row["switch"]:
        raise AssertionError("switch mismatch")
    if _int(out[3]) != row["changed10"]:
        raise AssertionError("changed10 mismatch")
    if _int(out[8]) != row["negative"]:
        raise AssertionError("negative mismatch")
    if abs(row["ndcg"][0] - (out[0] - base[0])) > TOL_PAIR:
        raise AssertionError("ndcg mean vs json")
    if abs(row["recall"][0] - (out[1] - base[1])) > TOL_PAIR:
        raise AssertionError("recall mean vs json")
    for field in ("ndcg", "recall", "cpu"):
        z = row[field]
        if not (len(z) == 3 and z[1] <= z[0] <= z[2]):
            raise AssertionError(f"interval order {field}")
    if not (len(pair) == 12 and abs(pair[0] - (out[0] - base[0])) <= TOL_PAIR):
        raise AssertionError("pair ndcg mean")
    if abs(pair[3] - (out[1] - base[1])) > TOL_PAIR:
        raise AssertionError("pair recall mean")


def validate_groups(groups, users, out, base):
    if [g["ix"] for g in groups] != [0, 1, 2]:
        raise AssertionError("group indices")
    if sum(g["n"] for g in groups) != users:
        raise AssertionError("group size sum")
    for idx, pos in ((2, "moved"), (3, "ch"), (8, "neg"), (9, "pos")):
        if sum(g[pos] for g in groups) != _int(out[idx]):
            raise AssertionError(f"group {pos} sum")
    wn = sum(g["n"] * g["ndcg"] for g in groups) / users
    wr = sum(g["n"] * g["recall"] for g in groups) / users
    if abs(wn - (out[0] - base[0])) > TOL_WEIGHTED:
        raise AssertionError("group ndcg weighted mean")
    if abs(wr - (out[1] - base[1])) > TOL_WEIGHTED:
        raise AssertionError("group recall weighted mean")


def validate_moves(moves, users, out, base, locked):
    if locked:
        if moves:
            raise AssertionError("locked policy must not move")
        return
    for m in moves:
        if m["old"] not in ACTIONS or m["new"] not in ACTIONS:
            raise AssertionError("unknown action")
        if m["old"] == m["new"]:
            raise AssertionError("same action transition")
    for idx, key in ((2, "n"), (3, "ch"), (8, "neg"), (9, "pos")):
        if sum(m[key] for m in moves) != _int(out[idx]):
            raise AssertionError(f"move {key} sum")
    cn = sum(m["n"] * m["ndcg"] for m in moves) / users
    cr = sum(m["n"] * m["recall"] for m in moves) / users
    if abs(cn - (out[0] - base[0])) > TOL_WEIGHTED:
        raise AssertionError("move ndcg contribution")
    if abs(cr - (out[1] - base[1])) > TOL_WEIGHTED:
        raise AssertionError("move recall contribution")


def assert_claim_within_range(value, lo, hi):
    if not lo <= value <= hi:
        raise AssertionError(f"{value} outside [{lo}, {hi}]")


def validate_matched(entry, move_row, full_move, users):
    observed, expected, diff, lo, hi = entry["vals"][:5]
    obs_r, exp_r, diff_r, lo_r, hi_r = entry["vals"][5:10]
    obs_neg, exp_neg, diff_neg, lo_neg, hi_neg = entry["vals"][10:15]
    nsel = entry["nsel"]
    if entry["n"] != full_move["n"]:
        raise AssertionError("matched candidate count")
    if nsel != move_row["n"]:
        raise AssertionError("matched selected count")
    if abs(observed - move_row["ndcg"] * nsel / users) > TOL_MATCH:
        raise AssertionError("matched observed ndcg")
    if abs(obs_r - move_row["recall"] * nsel / users) > TOL_MATCH:
        raise AssertionError("matched observed recall")
    if abs(expected - full_move["ndcg"] * nsel / users) > TOL_MATCH:
        raise AssertionError("matched expected ndcg")
    if abs(exp_r - full_move["recall"] * nsel / users) > TOL_MATCH:
        raise AssertionError("matched expected recall")
    if abs(diff - (observed - expected)) > TOL_MATCH:
        raise AssertionError("matched ndcg diff")
    if abs(diff_r - (obs_r - exp_r)) > TOL_MATCH:
        raise AssertionError("matched recall diff")
    if abs(diff_neg - (obs_neg - exp_neg)) > TOL_MATCH:
        raise AssertionError("matched negative diff")
    if obs_neg != move_row["neg"]:
        raise AssertionError("matched negative count")
    for value, lo_, hi_ in (
        (observed, lo, hi),
        (obs_r, lo_r, hi_r),
        (obs_neg, lo_neg, hi_neg),
    ):
        assert_claim_within_range(value, lo_, hi_)


def validate_route(entry, users):
    if not (entry["lo"] <= entry["ratio"] <= entry["hi"]):
        raise AssertionError("route interval")
    if abs(entry["ratio"] - (entry["ym"] / entry["xm"] - 1)) > TOL_ROUTE:
        raise AssertionError("route ratio arithmetic")
    if abs(entry["sav"] - (entry["xm"] - entry["ym"]) * entry["n"] / users) > TOL_ROUTE:
        raise AssertionError("route amortized saving")
    if not (entry["wlo"] > 0 and entry["whi"] > 0):
        raise AssertionError("route wall p95")


def validate_census(times, meta, screen):
    if set(times) != {"locked", "budget", "sticky", "target"}:
        raise AssertionError("census versions")
    for key, (w, count, reps) in meta.items():
        if (w, count, reps) != (80, 6542, 1):
            raise AssertionError("census window/users/reps")
        if len(times[key]) != 8:
            raise AssertionError("census column count")
    base = times["locked"]
    for key, v in times.items():
        if abs(v[5] - (v[0] / base[0] - 1)) > TOL_CENSUS:
            raise AssertionError("census cpu ratio")
        if not (v[6] <= v[5] <= v[7]):
            raise AssertionError("census cpu interval")
        p95_ratio = v[4] / base[4]
        reported, strict, relaxed = screen[key]
        if abs(reported - p95_ratio) > 5e-7:
            raise AssertionError("census p95 ratio")
        row = dict(parse_fraction_json()[(80, key)], cpu=v[5:], p95_ratio=p95_ratio)
        j = independent.judge(row)
        if j["verdict"] != strict[0] or j["relaxed"]["verdict"] != relaxed[0]:
            raise AssertionError(f"census verdict {key}")


class TestFractionVerdicts(unittest.TestCase):
    def setUp(self):
        self.rows = parse_fraction_json()
        self.log = parse_fraction_log()

    def test_independent_verdicts(self):
        verdicts = {
            k: independent.judge(r) for k, r in self.rows.items()
        }
        strict = {}
        relaxed = {}
        for k, j in verdicts.items():
            strict[j["verdict"]] = strict.get(j["verdict"], 0) + 1
            v = j["relaxed"]["verdict"]
            relaxed[v] = relaxed.get(v, 0) + 1
        self.assertEqual(strict, {"HOLD": 7, "REJECT": 1, "REVIEW": 2})
        self.assertEqual(relaxed, {"HOLD": 7, "REVIEW": 3})
        for key in ((80, "sticky"), (80, "target")):
            j = verdicts[key]
            self.assertEqual(j["verdict"], "REVIEW")
            self.assertEqual(j["relaxed"]["verdict"], "REVIEW")
            for reasons in (j["reasons"], j["relaxed"]["reasons"]):
                joined = " ".join(reasons).lower()
                self.assertIn("ndcg", joined)
                self.assertNotIn("cpu", joined)
                self.assertNotIn("recall", joined)
        self.assertEqual(verdicts[(80, "free_margin")]["verdict"], "REJECT")
        self.assertEqual(verdicts[(80, "free_margin")]["relaxed"]["verdict"], "REVIEW")
        self.assertEqual(verdicts[(70, "sticky")]["verdict"], "HOLD")

    def test_fraction_log_screen_matches_independent(self):
        for key, row in self.rows.items():
            j = independent.judge(row)
            strict, relaxed = self.log["screen"][key]
            self.assertEqual(strict[0], j["verdict"], key)
            self.assertEqual(relaxed[0], j["relaxed"]["verdict"], key)
        self.assertEqual(self.log["screen"][(80, "sticky")][0], ("REVIEW", ["ndcg"]))
        self.assertEqual(self.log["screen"][(80, "target")][0], ("REVIEW", ["ndcg"]))
        self.assertEqual(self.log["screen"][(80, "free_margin")][0], ("REJECT", ["changed10"]))
        self.assertEqual(self.log["screen"][(80, "locked")][0], ("HOLD", ["unchanged"]))


class TestFractionAggregates(unittest.TestCase):
    def setUp(self):
        self.rows = parse_fraction_json()
        self.log = parse_fraction_log()
        self.users = USERS

    def test_outcomes_groups_moves(self):
        L = self.log
        self.assertEqual(len(self.rows), 10)
        for w in (70, 80):
            base = L["out"][(w, "locked")]
            sizes = None
            for k in ("locked", "free_margin", "budget", "sticky", "target"):
                key = (w, k)
                out = L["out"][key]
                validate_outcome_row(out, self.rows[key], L["pair"][key], base)
                gs = L["groups"][key]
                validate_groups(gs, self.users[w], out, base)
                gsizes = [g["n"] for g in gs]
                sizes = gsizes if sizes is None else sizes
                self.assertEqual(gsizes, sizes)
                validate_moves(
                    L["moves"].get(key, []), self.users[w], out, base, k == "locked"
                )
        self.assertEqual(
            [g["n"] for g in L["groups"][(70, "locked")]], [287, 546, 5466]
        )
        self.assertEqual(
            [g["n"] for g in L["groups"][(80, "locked")]], [292, 464, 5786]
        )

    def test_t70_degenerate_and_part(self):
        L = self.log
        keys = ("free_margin", "budget", "sticky", "target")
        for a in keys:
            for b in keys:
                self.assertEqual(L["out"][(70, a)], L["out"][(70, b)])
                self.assertEqual(
                    [g["ndcg"] for g in L["groups"][(70, a)]],
                    [g["ndcg"] for g in L["groups"][(70, b)]],
                )
        for k in ("sticky", "target"):
            z = L["salt"][(70, k)][2]
            self.assertTrue(len(z) == 12)
            for a, b, c in ((0, 1, 2), (3, 4, 5), (6, 7, 8), (9, 10, 11)):
                self.assertEqual(z[a], z[b])
                self.assertEqual(z[b], z[c])
        self.assertNotIn(70, L["part"])
        self.assertEqual(L["alloc"][70], (4061, 3, 153, L["alloc"][70][3]))
        self.assertEqual(L["alloc"][80][:3], (6299, 2, 139))
        part = L["part"][80]
        self.assertEqual(part[0], 895)
        self.assertEqual(part[2], 4)
        left = 6299 // 10 - 139
        self.assertEqual(left, 490)
        self.assertAlmostEqual(part[1], left / 895, delta=1e-12)
        self.assertAlmostEqual(part[1], 0.547486033519553, delta=1e-12)
        self.assertIn(70, L["extra"])
        self.assertIn(80, L["extra"])

    def test_t80_transitions(self):
        L = self.log
        def move(w, k, old, new):
            return next(
                m for m in L["moves"][(w, k)] if m["old"] == old and m["new"] == new
            )
        self.assertEqual(move(80, "free_margin", "B", "ST")["n"], 727)
        self.assertEqual(move(80, "budget", "B", "DS")["n"], 141)
        self.assertEqual(move(80, "sticky", "B", "ST")["n"], 382)
        self.assertEqual(move(80, "sticky", "B", "DS")["n"], 141)
        self.assertEqual(move(80, "target", "B", "ST")["n"], 267)
        self.assertEqual(move(80, "target", "B", "DS")["n"], 141)
        self.assertEqual(move(80, "free_margin", "ST", "ALS40")["n"], 1)
        self.assertEqual(move(80, "sticky", "ST", "ALS40")["n"], 1)

    def test_salt_ranges(self):
        L = self.log
        self.assertEqual(set(L["salt"]), {(w, k) for w in (80,) for k in ("sticky", "target")} | {(70, "sticky"), (70, "target")})
        for (w, k), (count, over, vals) in L["salt"].items():
            self.assertEqual(count, 64)
            self.assertEqual(over, 0)
            self.assertEqual(len(vals), 12)
            ch = vals[0:3]
            neg = vals[9:12]
            self.assertLessEqual(ch[0], ch[1])
            self.assertLessEqual(ch[1], ch[2])
            self.assertLessEqual(neg[0], neg[1])
            self.assertLessEqual(neg[1], neg[2])
            self.assertLess(ch[2], 0.10)
        s_sticky = L["salt"][(80, "sticky")][2]
        s_target = L["salt"][(80, "target")][2]
        self.assertAlmostEqual(s_sticky[0], 0.07918068, delta=1e-8)
        self.assertAlmostEqual(s_sticky[2], 0.0868236, delta=1e-8)
        self.assertEqual((s_sticky[9], s_sticky[11]), (8.0, 19.0))
        self.assertAlmostEqual(s_target[0], 0.06236625, delta=1e-8)
        self.assertAlmostEqual(s_target[2], 0.06404769, delta=1e-8)
        self.assertEqual((s_target[9], s_target[11]), (4.0, 5.0))


class TestMatchedRouteCensus(unittest.TestCase):
    def setUp(self):
        self.rows = parse_fraction_json()
        self.log = parse_fraction_log()
        self.matched, self.no_part = parse_matched()
        self.route = parse_route()
        self.ftime = parse_fraction_time()
        self.census, self.cmeta, self.cscreen = parse_census()
        self.report = REPORT.read_text()

    def test_matched_invariants(self):
        self.assertIn(70, self.no_part)
        self.assertEqual(set(self.matched), {(80, "sticky"), (80, "target")})
        full = next(
            m for m in self.log["moves"][(80, "free_margin")]
            if m["old"] == "B" and m["new"] == "ST"
        )
        for key in ("sticky", "target"):
            move_row = next(
                m for m in self.log["moves"][(80, key)]
                if m["old"] == "B" and m["new"] == "ST"
            )
            validate_matched(self.matched[(80, key)], move_row, full, 6542)
        self.assertEqual(self.matched[(80, "sticky")]["nsel"], 382)
        self.assertEqual(self.matched[(80, "target")]["nsel"], 267)
        target = self.matched[(80, "target")]["vals"]
        self.assertEqual(target[10], target[13])  # negative at lower boundary 3
        self.assertLess(target[7], 0)  # recall difference is negative
        self.assertEqual(round(-target[7], 6), 0.000189)
        for key in ("sticky", "target"):
            v = self.matched[(80, key)]["vals"]
            self.assertLessEqual(v[3], v[0])
            self.assertLessEqual(v[0], v[4])
            self.assertLessEqual(v[8], v[5])
            self.assertLessEqual(v[5], v[9])

    def test_route_invariants_and_extrapolation(self):
        self.assertEqual(set(self.route), {"all", "sticky", "target"})
        for key, n in (("all", 727), ("sticky", 382), ("target", 267)):
            e = self.route[key]
            self.assertEqual((e["old"], e["new"], e["n"]), ("B", "ST", n))
            validate_route(e, 6542)
        self.assertEqual(self.route["sticky"]["n"], self.matched[(80, "sticky")]["nsel"])
        self.assertEqual(self.route["target"]["n"], self.matched[(80, "target")]["nsel"])
        # local saving is large, but amortized and uncertain at full-window level
        self.assertLess(self.route["all"]["ratio"], -0.5)
        self.assertAlmostEqual(self.route["sticky"]["sav"], 0.1287357, delta=1e-6)
        self.assertAlmostEqual(self.route["target"]["sav"], 0.0905527, delta=1e-6)
        self.assertEqual(round(self.route["sticky"]["sav"], 3), 0.129)
        self.assertEqual(round(self.route["target"]["sav"], 3), 0.091)
        sticky = self.census["sticky"]
        self.assertGreater(sticky[7], -0.05)  # census upper CI does not reach -5%
        self.assertGreater(abs(sticky[5]), 0.0)
        self.assertLess(abs(sticky[5]), abs(self.route["sticky"]["ratio"]) / 10)
        # naive substitution of local route ratio as full-window interval would
        # cross the CPU benefit threshold, which is why the report prohibits it
        self.assertTrue(self.route["sticky"]["hi"] <= -0.05)
        self.assertFalse(sticky[7] <= -0.05)

    def test_census_invariants_and_verdicts(self):
        validate_census(self.census, self.cmeta, self.cscreen)
        total = sum(self.cmeta[k][1] for k in self.cmeta)
        self.assertEqual(total, 6542 * 4)
        self.assertEqual(total, 26168)
        base = self.census["locked"]
        for key in ("locked", "budget", "sticky", "target"):
            self.assertLessEqual(self.census[key][4] / base[4], 1.05)
            row = dict(self.rows[(80, key)], cpu=self.census[key][5:],
                       p95_ratio=self.census[key][4] / base[4])
            j = independent.judge(row)
            strict, relaxed = self.cscreen[key][1], self.cscreen[key][2]
            self.assertEqual(j["verdict"], strict[0], key)
            self.assertEqual(j["relaxed"]["verdict"], relaxed[0], key)
        for key in ("sticky", "target"):
            row = dict(self.rows[(80, key)], cpu=self.census[key][5:],
                       p95_ratio=self.census[key][4] / base[4])
            j = independent.judge(row)
            self.assertEqual(j["verdict"], "REVIEW")
            joined = " ".join(j["reasons"] + j["relaxed"]["reasons"]).lower()
            self.assertIn("ndcg", joined)
            self.assertNotIn("cpu", joined)
            self.assertNotIn("recall", joined)
        for key in ("budget", "sticky", "target"):
            self.assertGreater(self.census[key][7], -0.05)
        self.assertEqual(round(base[0] - self.census["sticky"][0], 3), 0.092)
        self.assertEqual(round(self.census["sticky"][2] - base[2], 3), 0.028)

    def test_report_tables_and_claims(self):
        # fraction quality/cost table from fraction-time.log and OUTCOME
        for name, label in (
            ("locked", "locked"),
            ("free_margin", "free_margin"),
            ("budget", "budget"),
            ("sticky", "sticky"),
            ("target", "target"),
        ):
            out = self.log["out"][(80, name)]
            r = self.rows[(80, name)]
            t = self.ftime[(80, name)]
            verdict = independent.judge(r)["verdict"]
            row = (
                f"| {label} | {out[0]:.6f}".replace("0.", ".")
                + f" | {out[1]:.6f}".replace("0.", ".")
                + f" | {r['coverage']} | {_int(out[3])} | {_int(out[8])}/{_int(out[9])}"
                + f" | {t[0]:.3f} | {t[4]:.3f} | {verdict} |"
            )
            self.assertIn(row, self.report)
        # census table from census.log
        for key in ("locked", "budget", "sticky", "target"):
            v = self.census[key]
            base = self.census["locked"]
            def p(x):
                return f"{x * 100:+.2f}%"
            change = (
                "基准" if key == "locked"
                else f"{p(v[5])} [{p(v[6])}, {p(v[7])}]"
            )
            sched = f"{v[2]:.4f}"
            if sched.startswith("0."):
                sched = sched[1:]
            row = f"| {key} | {v[0]:.3f} | {change} | {v[4]:.3f} | {sched} |"
            norm = self.report.replace("−", "-")
            self.assertIn(row, norm)
        ft = _read("fraction-time.log").splitlines()
        alloc80 = next(l.split() for l in ft if l.startswith("ALLOC 80 "))
        extra80 = next(l.split() for l in ft if l.startswith("EXTRA_MS 80 "))
        self.assertAlmostEqual(float(alloc80[5]), 70.88309499999923, delta=1e-6)
        self.assertAlmostEqual(float(extra80[2]), 46.73632600000133, delta=1e-6)
        self.assertIn("70.9 ms", self.report)
        self.assertIn("46.7 ms", self.report)
        for phrase in (
            "两者都在随机范围内",
            "尚不能认定特征树具有组内选人优势",
            "不能将局部百分比外推为系统收益",
            "没有方案可靠节省至少 5%",
            "两种分流进入 REVIEW 的依据仍是 NDCG",
            "未证明两者质量差异显著",
            "两次独立计时不能精确相减归因",
        ):
            self.assertIn(phrase, self.report)


class TestNegativeCases(unittest.TestCase):
    def setUp(self):
        self.rows = parse_fraction_json()
        self.log = parse_fraction_log()
        self.matched, _ = parse_matched()
        self.route = parse_route()
        self.census, self.cmeta, self.cscreen = parse_census()

    def test_tampered_outcome_rejected(self):
        out = list(self.log["out"][(80, "sticky")])
        row = self.rows[(80, "sticky")]
        base = self.log["out"][(80, "locked")]
        pair = self.log["pair"][(80, "sticky")]
        validate_outcome_row(out, row, pair, base)
        out[2] += 1
        with self.assertRaises(AssertionError):
            validate_outcome_row(out, row, pair, base)
        with self.assertRaises(AssertionError):
            validate_outcome_row(
                list(self.log["out"][(80, "sticky")]),
                row,
                [pair[0] + 1e-4] + pair[1:],
                base,
            )

    def test_tampered_groups_and_moves_rejected(self):
        users = 6542
        out = self.log["out"][(80, "sticky")]
        base = self.log["out"][(80, "locked")]
        gs = copy.deepcopy(self.log["groups"][(80, "sticky")])
        validate_groups(gs, users, out, base)
        gs[0]["n"] += 1
        with self.assertRaises(AssertionError):
            validate_groups(gs, users, out, base)
        gs2 = copy.deepcopy(self.log["groups"][(80, "sticky")])
        gs2[1]["ndcg"] += 0.01
        with self.assertRaises(AssertionError):
            validate_groups(gs2, users, out, base)
        mv = copy.deepcopy(self.log["moves"][(80, "sticky")])
        validate_moves(mv, users, out, base, False)
        mv[0]["n"] += 1
        with self.assertRaises(AssertionError):
            validate_moves(mv, users, out, base, False)
        mv2 = copy.deepcopy(self.log["moves"][(80, "sticky")])
        mv2[0]["new"] = mv2[0]["old"]
        with self.assertRaises(AssertionError):
            validate_moves(mv2, users, out, base, False)

    def test_tampered_matched_rejected(self):
        full = next(
            m for m in self.log["moves"][(80, "free_margin")]
            if m["old"] == "B" and m["new"] == "ST"
        )
        move_row = next(
            m for m in self.log["moves"][(80, "sticky")]
            if m["old"] == "B" and m["new"] == "ST"
        )
        entry = copy.deepcopy(self.matched[(80, "sticky")])
        validate_matched(entry, move_row, full, 6542)
        entry["vals"][0] = 0.01  # outside random range and observed identity broken
        with self.assertRaises(AssertionError):
            validate_matched(entry, move_row, full, 6542)
        with self.assertRaises(AssertionError):
            assert_claim_within_range(0.001, 0.000035, 0.000582)
        entry2 = copy.deepcopy(self.matched[(80, "sticky")])
        entry2["vals"][1] += 0.001  # expected no longer full-group mean * share
        with self.assertRaises(AssertionError):
            validate_matched(entry2, move_row, full, 6542)

    def test_tampered_route_and_census_rejected(self):
        e = dict(self.route["sticky"])
        validate_route(e, 6542)
        e["sav"] += 0.01
        with self.assertRaises(AssertionError):
            validate_route(e, 6542)
        e2 = dict(self.route["sticky"])
        e2["ratio"] += 0.01
        with self.assertRaises(AssertionError):
            validate_route(e2, 6542)
        times = copy.deepcopy(self.census)
        meta = dict(self.cmeta)
        validate_census(times, meta, self.cscreen)
        meta_bad = dict(meta)
        meta_bad["sticky"] = (80, 6299, 1)
        with self.assertRaises(AssertionError):
            validate_census(times, meta_bad, self.cscreen)
        meta_bad2 = dict(meta)
        meta_bad2["sticky"] = (80, 6542, 2)
        with self.assertRaises(AssertionError):
            validate_census(times, meta_bad2, self.cscreen)
        times_bad = copy.deepcopy(times)
        times_bad["sticky"][5] += 0.01
        with self.assertRaises(AssertionError):
            validate_census(times_bad, meta, self.cscreen)
        times_bad2 = copy.deepcopy(times)
        times_bad2["locked"][5] = 0.01
        with self.assertRaises(AssertionError):
            validate_census(times_bad2, meta, self.cscreen)

    def test_negative_screen_and_cpu_extrapolation(self):
        row = copy.deepcopy(self.rows[(80, "sticky")])
        # without positive NDCG lower the same stability profile is not REVIEW
        row["ndcg"] = [0.0, -0.0001, 0.0001]
        row["recall"] = [0.0, -0.0001, 0.0001]
        row["cpu"] = [0.0, -0.01, 0.01]
        self.assertNotEqual(independent.judge(row)["verdict"], "REVIEW")
        row2 = copy.deepcopy(self.rows[(80, "sticky")])
        row2["p95_ratio"] = 1.06
        self.assertEqual(independent.judge(row2)["verdict"], "REJECT")
        # substituting the local route ratio for full-window CPU would look
        # like a CPU gain; the census upper interval must reject that claim
        local_cpu = [
            self.route["sticky"]["ratio"],
            self.route["sticky"]["lo"],
            self.route["sticky"]["hi"],
        ]
        self.assertTrue(local_cpu[2] <= -0.05)
        self.assertGreater(self.census["sticky"][7], -0.05)


if __name__ == "__main__":
    unittest.main()
