"""Independent stdlib consistency audit for 10-allocation / 11-noise / 12-report.

Run from repository root: python3 stability/test_deepseek_allocation.py

This file reads only aggregate evidence logs and JSON on this branch; it never
touches private data, user identifiers, or the network. It complements (does
not replace) the original experiment scripts.

Rounding tolerances (measured against the archived logs):
- Integer counts / identities: exact.
- TOL_PAIR = 2e-8: OUTCOME deltas vs PAIR means, SELECT vs MOVE contributions
  and REPS means, VERSUS_STICKY means vs SELECT differences, DIR vs SELECT
  differences (all stored at 8 decimals).
- TOL_WEIGHTED = 2e-7: overall deltas reconstructed from GROUP / MOVE means
  stored at 7 decimals; SELECT contribution rebuilt from MOVE mean * 382/6542.
- TOL_TIME = 1e-7: TIME ratio recomputation against its 7-decimal field and
  allocation.json CPU fields (identical 7-decimal strings).
- TOL_RATIO = 5e-7: p95_ratio rebuilt from 7-decimal p95 values.
- TOL_EXPECTED = 2e-8: EXPECTED vs POINT 727 * 382/727 (8-decimal storage).
- TOL_MEASURE = 0.01: LABEL_CPU_MS vs sum of six 6-decimal MEASURE means * 895.

Independent checks implemented here (pure standard library):
- exact hypergeometric expectation and 2.5% / 97.5% quantiles for the random
  382 selection among 727 (M=727, N=20 negative flips, K=382) using math.comb
  and fractions.Fraction, not scipy;
- exact-report rounding for the main table, CPU changes and stated intervals;
- every identity linking OUTCOME / GROUP / MOVE / PAIR / SELECT / REPS /
  VERSUS_STICKY / EXPECTED / TIME / frontier / noise / direction / measure;
- tamper negative cases for each validator and for the independent gate,
  including the G1 count-ordering rule (users >= switch >= changed10 >=
  negative, empty/base_empty <= users, base_coverage > 0).

Unverifiable from aggregate logs (documented, not asserted as replayed):
per-user outcomes, hash buckets, selected user lists, tree fits/predictions,
bootstrap resamples, raw timing samples, the direction model's selected set
and its overlap with Sticky, per-user t70/t80 route timings, and the exact
support sizes claimed for AUCs that are not printed in the logs (only counts
printed next to AUC lines are checked). Original scripts import numpy /
scikit-learn / scipy and need the private seed42 snapshots, so they are only
read statically here.
"""

from __future__ import annotations

import ast
import copy
import functools
import json
import math
import re
import unittest
from fractions import Fraction
from pathlib import Path

import independent

ROOT = Path(__file__).resolve().parent
EVIDENCE = ROOT / "evidence"
REPORT = ROOT / "ALLOCATION.md"
VERDICTS = ROOT / "verdicts" / "allocation.json"

USERS = 6542
PART = 727
K = 382
POLICIES = ("locked", "sticky", "risk", "cost", "joint")
SELECTED = ("sticky", "risk", "cost", "joint")

TOL_PAIR = 2e-8
TOL_WEIGHTED = 2e-7
TOL_TIME = 1e-7
TOL_RATIO = 5e-7
TOL_EXPECTED = 2e-8
TOL_MEASURE = 0.01


def _int(x):
    return int(round(float(x)))


def _read(name):
    return (EVIDENCE / name).read_text()


def _close(a, b, tol):
    if abs(a - b) > tol:
        raise AssertionError(f"{a!r} vs {b!r} exceeds {tol:g}")


def _require(cond, message):
    if not cond:
        raise AssertionError(message)


@functools.lru_cache(maxsize=None)
def parse_alloc_log(text=None):
    text = _read("allocation.log") if text is None else text
    out, groups, moves, pair, screen = {}, {}, {}, {}, {}
    select, reps, versus = {}, {}, {}
    expected, meta = None, {}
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
        elif head == "SELECT":
            select[t[1]] = dict(
                n=int(t[2]),
                overlap=int(t[3]),
                ndcg=float(t[4]),
                recall=float(t[5]),
                neg=_int(t[6]),
                pos=_int(t[7]),
                save=float(t[8]),
            )
        elif head == "REPS":
            reps[t[1]] = list(map(float, t[2:]))
        elif head == "VERSUS_STICKY":
            versus[t[1]] = list(map(float, t[2:]))
        elif head == "EXPECTED":
            expected = dict(
                k=int(t[1]),
                ndcg=float(t[2]),
                recall=float(t[3]),
                neg=float(t[4]),
                pos=float(t[5]),
                save=float(t[6]),
                lo=float(t[7]),
                hi=float(t[8]),
            )
        elif head == "SCREEN":
            m = re.match(r"^SCREEN (\S+) (\(.*?\)) (\(.*?\))$", line)
            _require(m is not None, f"malformed SCREEN line: {line}")
            screen[m.group(1)] = (
                ast.literal_eval(m.group(2)),
                ast.literal_eval(m.group(3)),
            )
        elif head == "MODEL":
            meta["model"] = (
                int(t[1]),
                int(t[2]),
                float(t[3]),
                float(t[4]),
                float(t[5]),
            )
        elif head == "TRAIN":
            meta["train"] = (int(t[1]), int(t[2]), float(t[3]))
        elif head == "BATCH_MS":
            meta["batch_ms"] = float(t[1])
        elif head == "LABEL_CPU_MS":
            meta["label_cpu_ms"] = float(t[1])
        elif head == "ALLOC":
            meta["alloc"] = tuple(map(float, t[1:]))
        elif head == "PART":
            meta["part"] = (int(t[1]), int(t[2]), float(t[3]), int(t[4]))
        elif head == "EXTRA_MS":
            meta["extra_ms"] = (int(t[1]), float(t[2]))
    return dict(
        out=out,
        groups=groups,
        moves=moves,
        pair=pair,
        screen=screen,
        select=select,
        reps=reps,
        versus=versus,
        expected=expected,
        meta=meta,
    )


@functools.lru_cache(maxsize=None)
def parse_alloc_json(text=None):
    text = _read("allocation.json") if text is None else text
    rows = json.loads(text)
    return {(r["window"], r["name"]): r for r in rows}


@functools.lru_cache(maxsize=None)
def parse_alloc_time(text=None):
    text = _read("allocation-time.log") if text is None else text
    rows = {}
    meta = {}
    for line in text.splitlines():
        t = line.split()
        if not t:
            continue
        if t[0] == "TIME":
            rows[t[2]] = dict(
                window=int(t[1]),
                users=int(t[3]),
                reps=int(t[4]),
                v=list(map(float, t[5:])),
            )
        elif t[0] in ("TRAIN", "BATCH_MS", "ALLOC", "PART", "EXTRA_MS"):
            meta[t[0]] = t[1:]
    return rows, meta


@functools.lru_cache(maxsize=None)
def parse_frontier(text=None):
    text = _read("frontier.log") if text is None else text
    points = {}
    for line in text.splitlines():
        t = line.split()
        if t and t[0] == "POINT":
            points[(int(t[1]), t[2])] = dict(
                neg=float(t[3]),
                pos=float(t[4]),
                ndcg=float(t[5]),
                recall=float(t[6]),
                save=float(t[7]),
            )
    return points


@functools.lru_cache(maxsize=None)
def parse_noise(text=None):
    text = _read("noise.log") if text is None else text
    auc, fit, replace, corr = {}, {}, {}, {}
    conditional = None
    for line in text.splitlines():
        t = line.split()
        if not t:
            continue
        if t[0] == "AUC":
            auc[t[1]] = (int(t[2]), float(t[3]))
        elif t[0] == "CONDITIONAL":
            conditional = (int(t[1]), float(t[2]))
        elif t[0] == "FIT":
            fit[(t[1], t[2])] = (
                float(t[3]),
                float(t[4]),
                int(t[5]),
                int(t[6]),
            )
        elif t[0] == "REPLACE":
            replace[(t[1], t[2], t[3])] = int(t[4])
        elif t[0] == "CORR":
            corr[(int(t[1]), int(t[2]))] = (float(t[3]), float(t[4]))
    return dict(auc=auc, conditional=conditional, fit=fit, replace=replace, corr=corr)


@functools.lru_cache(maxsize=None)
def parse_direction(text=None):
    text = _read("direction.log") if text is None else text
    support, flip, dirs, diff = None, None, {}, None
    for line in text.splitlines():
        t = line.split()
        if not t:
            continue
        if t[0] == "SUPPORT":
            support = (int(t[1]), int(t[2]))
        elif t[0] == "FLIP_DIRECTION_AUC":
            flip = (float(t[1]), float(t[2]))
        elif t[0] == "DIR":
            dirs[int(t[1])] = dict(
                neg=float(t[2]),
                pos=float(t[3]),
                ndcg=float(t[4]),
                recall=float(t[5]),
            )
        elif t[0] == "DIFF":
            diff = list(map(float, t[1:]))
    return dict(support=support, flip=flip, dirs=dirs, diff=diff)


@functools.lru_cache(maxsize=None)
def parse_direction_check(text=None):
    """Parse the 14-overlap re-run that additionally prints the list OVERLAP."""
    text = _read("direction-check.log") if text is None else text
    support, flip, dirs, diff, overlap = None, None, {}, None, None
    for line in text.splitlines():
        t = line.split()
        if not t:
            continue
        if t[0] == "SUPPORT":
            support = (int(t[1]), int(t[2]))
        elif t[0] == "FLIP_DIRECTION_AUC":
            flip = (float(t[1]), float(t[2]))
        elif t[0] == "DIR":
            dirs[int(t[1])] = dict(
                neg=float(t[2]),
                pos=float(t[3]),
                ndcg=float(t[4]),
                recall=float(t[5]),
            )
        elif t[0] == "DIFF":
            diff = list(map(float, t[1:]))
        elif t[0] == "OVERLAP":
            _require(overlap is None, "duplicate OVERLAP")
            _require(len(t) == 2, "OVERLAP fields")
            overlap = int(t[1])
    return dict(support=support, flip=flip, dirs=dirs, diff=diff, overlap=overlap)


@functools.lru_cache(maxsize=None)
def parse_measure(text=None):
    text = _read("measure.log") if text is None else text
    rows = {}
    for line in text.splitlines():
        t = line.split()
        if t and t[0] == "MEASURE":
            rows[int(t[1])] = dict(n=int(t[2]), vals=list(map(float, t[3:])))
    return rows


def hypergeom_pmf(m, n, k, x):
    if not (0 <= x <= n and 0 <= k - x <= m - n):
        return Fraction(0)
    return Fraction(math.comb(n, x) * math.comb(m - n, k - x), math.comb(m, k))


def hypergeom_cdf(m, n, k, x):
    lo = max(0, k - (m - n))
    hi = min(n, k, x)
    if hi < lo:
        return Fraction(0)
    return sum((hypergeom_pmf(m, n, k, i) for i in range(lo, hi + 1)), Fraction(0))


def hypergeom_ppf(m, n, k, q):
    """Smallest x with CDF(x) >= q (scipy hypergeom.ppf convention)."""
    q = Fraction(q)
    for x in range(max(0, k - (m - n)), min(n, k) + 1):
        if hypergeom_cdf(m, n, k, x) >= q:
            return x
    raise AssertionError("ppf out of support")


def validate_outcome_row(out, row, pair, base):
    _require(_int(out[2]) == row["switch"], "switch mismatch")
    _require(_int(out[3]) == row["changed10"], "changed10 mismatch")
    _require(_int(out[8]) == row["negative"], "negative mismatch")
    _close(row["ndcg"][0], out[0] - base[0], TOL_PAIR)
    _close(row["recall"][0], out[1] - base[1], TOL_PAIR)
    for i, field in enumerate(("ndcg", "recall")):
        z = row[field]
        _require(len(z) == 3 and z[1] <= z[0] <= z[2], f"interval order {field}")
        for j in range(3):
            _close(pair[3 * i + j], z[j], TOL_PAIR)
    _require(len(pair) == 12, "pair length")
    _close(pair[0], out[0] - base[0], TOL_PAIR)
    _close(pair[3], out[1] - base[1], TOL_PAIR)
    _require(row["cpu"][1] <= row["cpu"][0] <= row["cpu"][2], "cpu order")


def validate_groups(groups, users, out, base):
    _require([g["ix"] for g in groups] == [0, 1, 2], "group indices")
    _require(sum(g["n"] for g in groups) == users, "group size sum")
    for idx, pos in ((2, "moved"), (3, "ch"), (8, "neg"), (9, "pos")):
        _require(sum(g[pos] for g in groups) == _int(out[idx]), f"group {pos} sum")
    wn = sum(g["n"] * g["ndcg"] for g in groups) / users
    wr = sum(g["n"] * g["recall"] for g in groups) / users
    _close(wn, out[0] - base[0], TOL_WEIGHTED)
    _close(wr, out[1] - base[1], TOL_WEIGHTED)


ACTIONS = {"ST", "ALS5", "ALS15", "ALS25", "ALS40", "DS", "B"}


def validate_moves(moves, users, out, base, locked):
    if locked:
        _require(not moves, "locked policy must not move")
        return
    for m in moves:
        _require(m["old"] in ACTIONS and m["new"] in ACTIONS, "unknown action")
        _require(m["old"] != m["new"], "same action transition")
    for idx, key in ((2, "n"), (3, "ch"), (8, "neg"), (9, "pos")):
        _require(sum(m[key] for m in moves) == _int(out[idx]), f"move {key} sum")
    cn = sum(m["n"] * m["ndcg"] for m in moves) / users
    cr = sum(m["n"] * m["recall"] for m in moves) / users
    _close(cn, out[0] - base[0], TOL_WEIGHTED)
    _close(cr, out[1] - base[1], TOL_WEIGHTED)


def validate_select(log):
    sel = log["select"]
    _require(set(sel) == set(SELECTED), "select keys")
    base = sel["sticky"]
    _require(base["n"] == K and base["overlap"] == K, "sticky selects all 382")
    _require(base["save"] > 0, "sticky saving positive")
    for name, s in sel.items():
        _require(s["n"] == K, f"{name} quota")
        _require(0 <= s["overlap"] <= K, f"{name} overlap range")
        move = next(
            m
            for m in log["moves"][(80, name)]
            if m["old"] == "B" and m["new"] == "ST"
        )
        _require(move["n"] == K, f"{name} move B->ST size")
        _require(s["neg"] == move["neg"] and s["pos"] == move["pos"], f"{name} flips")
        _close(s["ndcg"], move["ndcg"] * K / USERS, TOL_WEIGHTED)
        _close(s["recall"], move["recall"] * K / USERS, TOL_WEIGHTED)
        reps = log["reps"][name]
        _require(len(reps) == 3, f"{name} reps length")
        _close(sum(reps) / 3, s["save"], TOL_PAIR)
        v = log["versus"][name]
        _require(len(v) == 15, f"{name} versus length")
        for j in range(5):
            mean, lo, hi = v[3 * j : 3 * j + 3]
            _require(lo <= mean <= hi, f"{name} versus interval {j}")
        _close(v[0], s["ndcg"] - base["ndcg"], TOL_PAIR)
        _close(v[3], s["recall"] - base["recall"], TOL_PAIR)
        _close(v[6], s["neg"] - base["neg"], TOL_PAIR)
        _close(v[9], s["pos"] - base["pos"], TOL_PAIR)
        _close(v[12], s["save"] - base["save"], TOL_PAIR)
        if name == "sticky":
            for x in v:
                _close(x, 0.0, TOL_PAIR)
    # overlaps recorded in the log are fixed in this run; only sanity-range
    # checked in the validator (exact values asserted in the tests).
    _require(sel["risk"]["overlap"] <= sel["sticky"]["overlap"], "overlap upper")


def validate_expected(log, points):
    exp_ = log["expected"]
    _require(exp_ is not None, "missing EXPECTED")
    _require(exp_["k"] == K, "expected quota")
    tot = points[(727, "random")]
    n_neg = _int(tot["neg"])
    n_pos = _int(tot["pos"])
    _require(n_neg == 20 and n_pos == 26, "727-group totals")
    _close(exp_["neg"], n_neg * K / PART, TOL_EXPECTED)
    _close(exp_["pos"], n_pos * K / PART, TOL_EXPECTED)
    for key in ("ndcg", "recall", "save"):
        _close(exp_[key], tot[key] * K / PART, TOL_EXPECTED)
    _require(exp_["lo"] == math.floor(exp_["lo"]), "lo integer")
    _require(exp_["hi"] == math.floor(exp_["hi"]), "hi integer")
    _close(exp_["lo"], hypergeom_ppf(PART, n_neg, K, Fraction(25, 1000)), 0)
    _close(exp_["hi"], hypergeom_ppf(PART, n_neg, K, Fraction(975, 1000)), 0)


def validate_time(time_rows, rows):
    _require(set(time_rows) == set(POLICIES), "time keys")
    base = time_rows["locked"]["v"]
    for name, entry in time_rows.items():
        _require(entry["window"] == 80, f"{name} time window")
        _require(entry["users"] == USERS, f"{name} time users")
        _require(entry["reps"] == 1, f"{name} time reps")
        v = entry["v"]
        _require(len(v) == 8, f"{name} time columns")
        ratio = v[0] / base[0] - 1
        _close(v[5], ratio, TOL_TIME)
        _require(v[6] <= v[5] <= v[7], f"{name} cpu interval")
        p95_ratio = v[4] / base[4]
        _require(p95_ratio <= 1.05, f"{name} p95 ratio")
        row = rows[(80, name)]
        for i in range(3):
            _close(row["cpu"][i], v[5 + i], TOL_TIME)
        _close(row["p95_ratio"], p95_ratio, TOL_RATIO)
    _close(base[5], 0.0, TOL_TIME)
    _close(base[6], 0.0, TOL_TIME)
    _close(base[7], 0.0, TOL_TIME)
    total = sum(e["users"] * e["reps"] for e in time_rows.values())
    _require(total == USERS * len(POLICIES) == 32710, "main request total")


def validate_frontier(points, log):
    quotas = (182, 364, 382, 545, 727)
    rules = ("random", "risk", "cost", "joint", "sticky")
    tot = points[(727, "random")]
    for n in quotas:
        for rule in rules:
            _require((n, rule) in points, f"missing POINT {n} {rule}")
        rnd = points[(n, "random")]
        for key in ("neg", "pos", "ndcg", "recall", "save"):
            _close(rnd[key], tot[key] * n / PART, TOL_EXPECTED)
    for rule in rules:
        for key in ("neg", "pos", "ndcg", "recall", "save"):
            _close(points[(727, rule)][key], tot[key], TOL_EXPECTED)
    for rule in SELECTED:
        p = points[(382, rule)]
        s = log["select"][rule]
        _require(_int(p["neg"]) == s["neg"] and _int(p["pos"]) == s["pos"], f"frontier {rule} flips")
        for key in ("ndcg", "recall", "save"):
            _close(p[key], s[key], TOL_PAIR)
    for rule in rules:
        negs = [_int(points[(n, rule)]["neg"]) for n in quotas]
        poss = [_int(points[(n, rule)]["pos"]) for n in quotas]
        _require(negs == sorted(negs), f"{rule} negative monotone")
        _require(poss == sorted(poss), f"{rule} positive monotone")


def validate_noise(noise, log, points):
    auc = noise["auc"]
    _require(set(auc) == {"loss", "gain", "flip", "old_hit"}, "auc keys")
    for name, (count, value) in auc.items():
        _require(count >= 0, f"{name} count")
        _require(0.0 <= value <= 1.0, f"{name} auc range")
    loss_n, loss_v = auc["loss"]
    gain_n, gain_v = auc["gain"]
    flip_n, flip_v = auc["flip"]
    old_n, old_v = auc["old_hit"]
    _require(loss_n + gain_n == flip_n, "flip support sum")
    cond_n, cond_v = noise["conditional"]
    _require(cond_n == old_n, "conditional support")
    _require(0.0 <= cond_v <= 1.0, "conditional auc range")
    tot = points[(727, "random")]
    _require(loss_n == _int(tot["neg"]) and gain_n == _int(tot["pos"]), "auc support vs 727 totals")
    # risk is not specific to losses: gain AUC close to loss AUC; flipped
    # subset direction AUC below 0.5 (checked numerically in tests).
    fit = noise["fit"]
    expected_fit = {(r, s) for r in ("cost", "joint") for s in ("rep1", "rep2", "rep3", "median")}
    _require(set(fit) == expected_fit, "fit keys")
    for (rule, source), (rho, save, neg, pos) in fit.items():
        _require(-1.0 <= rho <= 1.0, f"{rule} {source} rho range")
        _require(0 <= neg <= K and 0 <= pos <= K, f"{rule} {source} flips range")
    for rule in ("cost", "joint"):
        s = log["select"][rule]
        rho, save, neg, pos = fit[(rule, "median")]
        _close(save, s["save"], TOL_PAIR)
        _require(neg == s["neg"] and pos == s["pos"], f"{rule} median flips vs SELECT")
    _close(fit[("cost", "median")][0], log["meta"]["model"][3], 1e-6)
    sources = ("rep1", "rep2", "rep3", "median")
    expected_replace = {
        (r, a, b)
        for r in ("cost", "joint")
        for i, a in enumerate(sources)
        for b in sources[i + 1 :]
    }
    _require(set(noise["replace"]) == expected_replace, "replace keys")
    for key, count in noise["replace"].items():
        _require(0 <= count <= K, f"replace {key} range")
    corr = noise["corr"]
    _require(set(corr) == {(1, 2), (1, 3), (2, 3)}, "corr keys")
    for key, (t70, t80) in corr.items():
        _require(-1.0 <= t70 <= 1.0 and -1.0 <= t80 <= 1.0, f"corr {key} range")
    _close(corr[(1, 2)][1], log["meta"]["model"][4], 1e-6)


def validate_direction(direction, log, points):
    support = direction["support"]
    _require(support is not None and support[0] >= 0 and support[1] >= 0, "support")
    _require(support[0] == log["meta"]["train"][1], "support negative vs TRAIN")
    flip = direction["flip"]
    _require(flip is not None and 0.0 <= flip[0] <= 1.0 and 0.0 <= flip[1] <= 1.0, "flip auc range")
    _require(direction["diff"] is not None and len(direction["diff"]) == 12, "diff length")
    quotas = (182, 364, 382, 545, 727)
    _require(set(direction["dirs"]) == set(quotas), "dir quotas")
    for n in quotas:
        v = direction["dirs"][n]
        _require(v["neg"] >= 0 and v["pos"] >= 0, f"dir {n} counts")
    negs = [_int(direction["dirs"][n]["neg"]) for n in quotas]
    poss = [_int(direction["dirs"][n]["pos"]) for n in quotas]
    _require(negs == sorted(negs), "dir negative monotone")
    _require(poss == sorted(poss), "dir positive monotone")
    tot = points[(727, "random")]
    v727 = direction["dirs"][727]
    _require(_int(v727["neg"]) == _int(tot["neg"]), "dir 727 negatives")
    _require(_int(v727["pos"]) == _int(tot["pos"]), "dir 727 positives")
    for key in ("ndcg", "recall"):
        _close(v727[key], tot[key], TOL_PAIR)
    v382 = direction["dirs"][382]
    s = log["select"]["sticky"]
    diff = direction["diff"]
    blocks = (
        (v382["neg"] - s["neg"], diff[0:3]),
        (v382["pos"] - s["pos"], diff[3:6]),
        (v382["ndcg"] - s["ndcg"], diff[6:9]),
        (v382["recall"] - s["recall"], diff[9:12]),
    )
    for expected_mean, (mean, lo, hi) in blocks:
        _close(mean, expected_mean, TOL_PAIR)
        _require(lo <= mean <= hi, "diff interval order")


def validate_direction_check(check, direction, log):
    """The 14-overlap re-run must agree with direction.log and bound OVERLAP."""
    overlap = check["overlap"]
    _require(overlap is not None, "missing OVERLAP")
    _require(0 <= overlap <= K, "overlap out of range")
    # Both 382-name lists are subsets of the same 727-person B->ST cohort, so
    # their union cannot exceed the cohort (inclusion-exclusion, no hand count).
    _require(2 * K - overlap <= PART, "overlap union exceeds cohort")
    for key in ("support", "flip", "dirs", "diff"):
        _require(check[key] == direction[key], f"direction-check {key} differs")


def validate_measure(measure, log):
    _require(set(measure) == {70, 80}, "measure windows")
    m70, m80 = measure[70], measure[80]
    _require(m70["n"] == 895 and m80["n"] == 727, "measure cohort sizes")
    for w, entry in measure.items():
        _require(len(entry["vals"]) == 6, f"measure {w} columns")
        _require(all(v > 0 for v in entry["vals"]), f"measure {w} positive times")
    _close(sum(m70["vals"]) * m70["n"], log["meta"]["label_cpu_ms"], TOL_MEASURE)
    _require(m70["n"] * 2 * 3 == 5370 and m80["n"] * 2 * 3 == 4362, "path request totals")


def validate_roi(log, time_rows):
    cost_v = log["versus"]["cost"]
    save_mean, save_lo, save_hi = cost_v[12], cost_v[13], cost_v[14]
    _require(save_mean > 0, "cost point saving positive")
    _require(save_lo < 0 < save_hi, "cost saving interval crosses zero")
    label_ms = log["meta"]["label_cpu_ms"]
    requests = label_ms / save_mean
    _require(abs(requests / 1e4 - 881) < 1.0, "break-even order 881 wan")
    _require(save_mean < label_ms / 1e6, "one million requests check")
    cost_cpu = time_rows["cost"]["v"][0]
    sticky_cpu = time_rows["sticky"]["v"][0]
    joint_cpu = time_rows["joint"]["v"][0]
    _require(cost_cpu - sticky_cpu > 0, "end-to-end cost slower than sticky")
    _require(joint_cpu - sticky_cpu > 0, "end-to-end joint slower than sticky")


class TestAllocationVerdicts(unittest.TestCase):
    def setUp(self):
        self.rows = parse_alloc_json()
        self.log = parse_alloc_log()

    def test_independent_verdicts(self):
        strict, relaxed = {}, {}
        verdicts = {}
        for key, row in self.rows.items():
            j = independent.judge(row)
            verdicts[key] = j
            strict[j["verdict"]] = strict.get(j["verdict"], 0) + 1
            v = j["relaxed"]["verdict"]
            relaxed[v] = relaxed.get(v, 0) + 1
        self.assertEqual(strict, {"HOLD": 2, "REVIEW": 3})
        self.assertEqual(relaxed, {"HOLD": 2, "REVIEW": 3})
        self.assertEqual(verdicts[(80, "locked")]["verdict"], "HOLD")
        self.assertEqual(verdicts[(80, "risk")]["verdict"], "HOLD")
        self.assertIn("no positive gain evidence", " ".join(verdicts[(80, "risk")]["reasons"]).lower())
        for key in ((80, "sticky"), (80, "cost"), (80, "joint")):
            j = verdicts[key]
            self.assertEqual(j["verdict"], "REVIEW")
            self.assertEqual(j["relaxed"]["verdict"], "REVIEW")
            joined = " ".join(j["reasons"] + j["relaxed"]["reasons"]).lower()
            self.assertIn("ndcg", joined)
            self.assertNotIn("cpu", joined)
            self.assertNotIn("recall", joined)
            self.assertIn("no automatic deployment", " ".join(j["reasons"]).lower())

    def test_verdict_file_and_log_screen(self):
        raw = json.loads(_read("allocation.json"))
        saved = json.loads(VERDICTS.read_text())
        fresh = independent.judge_all(raw)
        self.assertEqual(saved, fresh)
        for (window, name), row in self.rows.items():
            j = independent.judge(row)
            strict, relaxed = self.log["screen"][name]
            self.assertEqual(strict[0], j["verdict"], name)
            self.assertEqual(relaxed[0], j["relaxed"]["verdict"], name)
        self.assertEqual(self.log["screen"]["locked"][0], ("HOLD", ["unchanged"]))
        self.assertEqual(self.log["screen"]["risk"][0], ("HOLD", ["no_gain"]))
        for key in ("sticky", "cost", "joint"):
            self.assertEqual(self.log["screen"][key][0], ("REVIEW", ["ndcg"]))

    def test_gate_g1_count_invariants_on_allocation_rows(self):
        base = copy.deepcopy(self.rows[(80, "sticky")])
        # tampered switch below changed10 must be treated as invalid -> HOLD
        bad = copy.deepcopy(base)
        bad["switch"] = 1
        self.assertEqual(independent.judge(bad)["verdict"], "HOLD")
        # changed10 above users -> HOLD
        bad2 = copy.deepcopy(base)
        bad2["changed10"] = 6000
        self.assertEqual(independent.judge(bad2)["verdict"], "HOLD")
        # negative above changed10 -> HOLD
        bad3 = copy.deepcopy(base)
        bad3["negative"] = 524
        self.assertEqual(independent.judge(bad3)["verdict"], "HOLD")
        # empty/base_empty above users -> HOLD
        bad4 = copy.deepcopy(base)
        bad4["empty"] = 7000
        self.assertEqual(independent.judge(bad4)["verdict"], "HOLD")
        # base_coverage 0 -> HOLD
        bad5 = copy.deepcopy(base)
        bad5["base_coverage"] = 0
        self.assertEqual(independent.judge(bad5)["verdict"], "HOLD")
        # p95 ratio above 1.05 -> REJECT with p95 reason
        bad6 = copy.deepcopy(base)
        bad6["p95_ratio"] = 1.06
        j = independent.judge(bad6)
        self.assertEqual(j["verdict"], "REJECT")
        self.assertIn("p95", " ".join(j["reasons"]))


class TestAllocationAggregates(unittest.TestCase):
    def setUp(self):
        self.rows = parse_alloc_json()
        self.log = parse_alloc_log()
        self.time_rows, self.time_meta = parse_alloc_time()
        self.points = parse_frontier()

    def test_outcomes_groups_moves(self):
        L = self.log
        self.assertEqual(len(self.rows), 5)
        base = L["out"][(80, "locked")]
        for name in POLICIES:
            key = (80, name)
            out = L["out"][key]
            row = self.rows[key]
            validate_outcome_row(out, row, L["pair"][key], base)
            validate_groups(L["groups"][key], USERS, out, base)
            validate_moves(L["moves"].get(key, []), USERS, out, base, name == "locked")
            self.assertEqual(row["users"], USERS)
            self.assertEqual(row["empty"], 9)
            self.assertEqual(row["base_empty"], 9)
            self.assertEqual(row["base_coverage"], 1341)
            self.assertEqual(_int(out[2]), row["switch"])
            self.assertEqual(_int(out[3]), row["changed10"])
        self.assertEqual([g["n"] for g in L["groups"][(80, "locked")]], [292, 464, 5786])
        for name in ("sticky", "risk", "cost", "joint"):
            self.assertEqual(self.rows[(80, name)]["switch"], 524)
            self.assertEqual(self.rows[(80, name)]["changed10"], 523)
            moves = {m["old"] + "->" + m["new"]: m for m in L["moves"][(80, name)]}
            self.assertEqual(set(moves), {"ST->ALS40", "B->ST", "B->DS"})
            self.assertEqual(
                (moves["ST->ALS40"]["n"], moves["ST->ALS40"]["ch"]), (1, 0)
            )
            self.assertEqual((moves["B->ST"]["n"], moves["B->ST"]["ch"]), (382, 382))
            self.assertEqual((moves["B->DS"]["n"], moves["B->DS"]["ch"]), (141, 141))
            self.assertEqual(moves["B->DS"]["neg"], 2)
            self.assertEqual(moves["B->DS"]["pos"], 4)

    def test_select_reps_versus_and_overlaps(self):
        L = self.log
        validate_select(L)
        sel = L["select"]
        self.assertEqual(
            {k: v["overlap"] for k, v in sel.items()},
            {"sticky": 382, "risk": 205, "cost": 204, "joint": 200},
        )
        # SELECT values are the per-full-window contributions printed in report
        self.assertAlmostEqual(sel["sticky"]["ndcg"], 0.00040562, delta=5e-9)
        self.assertAlmostEqual(sel["sticky"]["recall"], -0.00012329, delta=5e-9)
        self.assertAlmostEqual(sel["sticky"]["save"], 0.18134007, delta=5e-9)
        self.assertAlmostEqual(sel["cost"]["save"], 0.18316592, delta=5e-9)
        self.assertAlmostEqual(sel["joint"]["save"], 0.17721478, delta=5e-9)
        self.assertAlmostEqual(sel["risk"]["save"], 0.17878904, delta=5e-9)
        # every updated policy: other transitions add exactly 2 negative / 4 positive
        for name in SELECTED:
            s, out = sel[name], L["out"][(80, name)]
            self.assertEqual(_int(out[8]) - s["neg"], 2)
            self.assertEqual(_int(out[9]) - s["pos"], 4)
        # VERSUS_STICKY cost interval crosses zero
        v = L["versus"]["cost"]
        self.assertAlmostEqual(v[12], 0.00182586, delta=5e-9)
        self.assertLess(v[13], 0)
        self.assertGreater(v[14], 0)

    def test_expected_hypergeometric_exact(self):
        L = self.log
        validate_expected(L, self.points)
        exp_ = L["expected"]
        self.assertEqual(self.points[(727, "random")]["neg"], 20.0)
        self.assertEqual(self.points[(727, "random")]["pos"], 26.0)
        self.assertEqual(hypergeom_ppf(727, 20, 382, Fraction(25, 1000)), 6)
        self.assertEqual(hypergeom_ppf(727, 20, 382, Fraction(975, 1000)), 15)
        self.assertAlmostEqual(exp_["neg"], 7640 / 727, delta=1e-8)
        self.assertAlmostEqual(exp_["pos"], 26 * 382 / 727, delta=1e-8)
        self.assertEqual((exp_["lo"], exp_["hi"]), (6.0, 15.0))
        for name in SELECTED:
            self.assertTrue(exp_["lo"] <= L["select"][name]["neg"] <= exp_["hi"])

    def test_frontier_quotas(self):
        validate_frontier(self.points, self.log)
        p = self.points
        self.assertEqual((_int(p[(182, "risk")]["neg"]), _int(p[(182, "risk")]["pos"])), (3, 5))
        self.assertEqual((_int(p[(182, "sticky")]["neg"]), _int(p[(182, "sticky")]["pos"])), (5, 4))
        self.assertEqual((_int(p[(382, "risk")]["neg"]), _int(p[(382, "sticky")]["neg"])), (8, 8))
        self.assertEqual((_int(p[(545, "joint")]["neg"]), _int(p[(545, "joint")]["pos"])), (12, 18))
        self.assertEqual((_int(p[(545, "sticky")]["neg"]), _int(p[(545, "sticky")]["pos"])), (15, 19))
        self.assertEqual(
            _int(p[(545, "joint")]["pos"]) - _int(p[(545, "joint")]["neg"]), 6
        )
        self.assertEqual(
            _int(p[(545, "sticky")]["pos"]) - _int(p[(545, "sticky")]["neg"]), 4
        )
        for n in (182, 364, 545):
            for rule in ("risk", "cost", "joint"):
                self.assertNotEqual(
                    (p[(n, rule)]["neg"], p[(n, rule)]["pos"]),
                    (p[(n, "sticky")]["neg"], p[(n, "sticky")]["pos"]),
                )

    def test_time_and_report_table(self):
        rows = self.rows
        validate_time(self.time_rows, rows)
        L = self.log
        report = REPORT.read_text()
        norm = report.replace("−", "-")
        for name in POLICIES:
            out = L["out"][(80, name)]
            r = rows[(80, name)]
            t = self.time_rows[name]["v"]
            verdict = independent.judge(r)["verdict"]
            ndcg = f"{out[0]:.6f}"[1:]
            recall = f"{out[1]:.6f}"[1:]
            row = (
                f"| {name} | {ndcg} | {recall} | {r['coverage']} | "
                f"{_int(out[8])}/{_int(out[9])} | {t[0]:.3f} | {t[4]:.3f} | {verdict} |"
            )
            self.assertIn(row, report, name)
        # CPU change sentence relative to locked from TIME ratios
        expected = {
            "sticky": "-3.77% [-4.98%, -2.52%]",
            "risk": "-2.27% [-3.85%, -0.51%]",
            "cost": "-2.25% [-3.98%, -0.46%]",
            "joint": "-3.29% [-4.65%, -1.97%]",
        }
        for name, text in expected.items():
            v = self.time_rows[name]["v"]
            built = (
                f"{v[5] * 100:+.2f}% "
                f"[{v[6] * 100:+.2f}%, {v[7] * 100:+.2f}%]"
            )
            self.assertEqual(built, text, name)
            self.assertIn(text, norm, name)
        self.assertIn("Sticky -3.77% [-4.98%, -2.52%]", norm)

    def test_training_cost_measure_and_roi(self):
        measure = parse_measure()
        L = self.log
        validate_measure(measure, L)
        validate_roi(L, self.time_rows)
        m70 = measure[70]["vals"]
        self.assertAlmostEqual(sum(m70), 17.967421, delta=1e-6)
        self.assertAlmostEqual(L["meta"]["label_cpu_ms"], 16080.8425, delta=1e-4)
        self.assertAlmostEqual(L["meta"]["label_cpu_ms"] / 1000.0, 16.081, delta=0.001)
        # report quotes allocation-time.log batch for forest/batch cost
        self.assertAlmostEqual(float(self.time_meta["TRAIN"][2]), 159.5973, delta=1e-4)
        self.assertAlmostEqual(float(self.time_meta["BATCH_MS"][0]), 66.544, delta=1e-4)
        self.assertIn("约 160 ms", REPORT.read_text())
        self.assertIn("约 67 ms", REPORT.read_text())
        # main-run end-to-end differences vs Sticky
        T = {k: v["v"][0] for k, v in self.time_rows.items()}
        self.assertAlmostEqual(T["cost"] - T["sticky"], 0.0644007, delta=1e-7)
        self.assertAlmostEqual(T["joint"] - T["sticky"], 0.020418, delta=1e-7)
        self.assertEqual(f"{T['cost'] - T['sticky']:.3f}", "0.064")
        self.assertEqual(f"{T['joint'] - T['sticky']:.3f}", "0.020")
        norm = REPORT.read_text().replace("−", "-")
        self.assertIn("约 0.064 ms", norm)
        self.assertIn("约 0.020 ms", norm)
        self.assertIn("881 万次请求", norm)
        self.assertIn("0.001826", norm)
        self.assertIn("[-0.027021, +0.025592]", norm)
        self.assertIn("27.75%", norm)
        self.assertEqual(f"{106 / 382 * 100:.2f}", "27.75")


class TestCrossLogConsistency(unittest.TestCase):
    def test_all_logs_share_cohort_and_label_size(self):
        for name in (
            "allocation.log",
            "allocation-time.log",
            "frontier.log",
            "noise.log",
            "direction.log",
        ):
            text = _read(name)
            self.assertIn("ALLOC 80 6299 2 139 ", text, name)
            self.assertIn("PART 80 895 0.547486033519553 4", text, name)
            self.assertIn("TRAIN 895 22 ", text, name)
        self.assertIn("ROUND 80 0 6542", _read("allocation-time.log"))


class TestNoiseDirectionReport(unittest.TestCase):
    def setUp(self):
        self.rows = parse_alloc_json()
        self.log = parse_alloc_log()
        self.points = parse_frontier()
        self.time_rows, _ = parse_alloc_time()
        self.noise = parse_noise()
        self.direction = parse_direction()
        self.direction_check = parse_direction_check()
        self.measure = parse_measure()
        self.report = REPORT.read_text()
        self.norm = self.report.replace("−", "-")

    def test_noise_invariants(self):
        validate_noise(self.noise, self.log, self.points)
        auc = self.noise["auc"]
        fit = self.noise["fit"]
        self.assertEqual(auc["loss"], (20, 0.604314))
        self.assertEqual(auc["gain"], (26, 0.609048))
        self.assertEqual(auc["flip"], (46, 0.610531))
        self.assertEqual(auc["old_hit"], (405, 0.475493))
        self.assertEqual(self.noise["conditional"], (405, 0.618571))
        # risk not specific to negative flips: gain AUC ~= loss AUC and is
        # slightly higher; flipped-subset direction AUC below 0.5
        self.assertLess(abs(auc["gain"][1] - auc["loss"][1]), 0.01)
        self.assertGreater(auc["gain"][1], auc["loss"][1])
        self.assertLess(self.direction["flip"][1], 0.5)
        # FIT median reproduces SELECT cost/joint exactly
        for rule in ("cost", "joint"):
            sel = self.log["select"][rule]
            rho, save, neg, pos = fit[(rule, "median")]
            self.assertAlmostEqual(save, sel["save"], delta=5e-9)
            self.assertEqual((neg, pos), (sel["neg"], sel["pos"]))
            self.assertGreaterEqual(rho, 0.0)
        # training timing noise ranges
        cost_pw = [
            self.noise["replace"][("cost", a, b)]
            for a, b in (("rep1", "rep2"), ("rep1", "rep3"), ("rep2", "rep3"))
        ]
        joint_pw = [
            self.noise["replace"][("joint", a, b)]
            for a, b in (("rep1", "rep2"), ("rep1", "rep3"), ("rep2", "rep3"))
        ]
        self.assertEqual((min(cost_pw), max(cost_pw)), (69, 106))
        self.assertEqual((min(joint_pw), max(joint_pw)), (56, 70))
        cost_med = [
            self.noise["replace"][("cost", a, "median")] for a in ("rep1", "rep2", "rep3")
        ]
        joint_med = [
            self.noise["replace"][("joint", a, "median")] for a in ("rep1", "rep2", "rep3")
        ]
        self.assertEqual((min(cost_med), max(cost_med)), (42, 76))
        self.assertEqual((min(joint_med), max(joint_med)), (41, 60))
        t70 = [v[0] for v in self.noise["corr"].values()]
        t80 = [v[1] for v in self.noise["corr"].values()]
        self.assertAlmostEqual(min(t70), 0.030713, delta=5e-9)
        self.assertAlmostEqual(max(t70), 0.112067, delta=5e-9)
        self.assertAlmostEqual(min(t80), -0.031509, delta=5e-9)
        self.assertAlmostEqual(max(t80), 0.103558, delta=5e-9)
        # report claims for the noise section
        for phrase in (
            "Spearman 相关仅 .187",
            "t70 为 .031–.112，t80 为 -.032–.104",
            "替换 69–106 个名额，joint 为 56–70 个",
            "106/382 约 27.75%",
        ):
            self.assertIn(phrase, self.norm)

    def test_direction_invariants_and_claims(self):
        d = self.direction
        validate_direction(d, self.log, self.points)
        self.assertEqual(d["support"], (22, 42))
        self.assertEqual(d["flip"], (0.573077, 0.484615))
        v382 = d["dirs"][382]
        self.assertEqual((_int(v382["neg"]), _int(v382["pos"])), (8, 12))
        s = self.log["select"]["sticky"]
        self.assertEqual((s["neg"], s["pos"]), (8, 16))
        diff = d["diff"]
        self.assertEqual(diff[0], 0.0)  # loss difference mean
        self.assertLess(diff[1], 0)
        self.assertGreater(diff[2], 0)
        self.assertEqual(diff[3], -4.0)  # gain difference mean
        self.assertLess(diff[6], 0)
        self.assertGreater(diff[8], 0)  # NDCG difference CI crosses zero
        self.assertLess(diff[7], 0)
        # direction model stays diagnostic: not in json or SCREEN
        for (w, name) in self.rows:
            self.assertNotIn("direction", name)
        self.assertNotIn("direction", set(self.log["screen"]))
        # 14-overlap errata: the list overlap is printed and bounded; the
        # direction re-run must reproduce every direction.log quantity.
        validate_direction_check(self.direction_check, d, self.log)
        self.assertEqual(self.direction_check["overlap"], 203)
        # report phrases for the direction section
        for phrase in (
            "选 382 人出现 8 负、12 正，Sticky 在自己选的 382 人中为 8 负、16 正。",
            f"两份名单[重合 {self.direction_check['overlap']} 人](evidence/direction-check.log)",
            "相对 Sticky 的 NDCG 差 -0.000234 [-0.000653, +0.000154]",
            "翻转方向 AUC 变成 .573",
            "方向模型停在质量诊断，未测完整服务成本，不参加发布筛查。",
        ):
            self.assertIn(phrase, self.norm)
        self.assertNotIn("Sticky 在该组", self.report)
        # report numbers derive from logs
        self.assertEqual(f"{diff[6]:+.6f}", "-0.000234")
        self.assertEqual(f"{diff[7]:+.6f}", "-0.000653")
        self.assertEqual(f"{diff[8]:+.6f}", "+0.000154")
        self.assertEqual(f"{d['flip'][0]:.3f}"[1:], ".573")

    def test_errata_14_overlap(self):
        """The six non-blocking issues raised in DEEPSEEK_ALLOCATION.md are
        addressed in the 14-overlap text; numbers must come from the logs."""
        c = self.direction_check
        validate_direction_check(c, self.direction, self.log)
        self.assertEqual(c["overlap"], 203)
        # timing caveat: 160/67 ms belong to the allocation-time batch only
        _, tmeta = parse_alloc_time()
        train_ms = float(tmeta["TRAIN"][2])
        batch_ms = float(tmeta["BATCH_MS"][0])
        self.assertEqual(round(train_ms), 160)
        self.assertEqual(round(batch_ms), 67)
        self.assertIn(
            "主计时批次另有森林拟合合计约 160 ms 和一次批量名单构建约 67 ms（其他诊断批次另计）",
            self.norm,
        )
        # 226 ms combined overhead => about 12.4 wan extra requests at the
        # local point saving (derived, not copied from the report)
        save = self.log["versus"]["cost"][12]
        wan = (train_ms + batch_ms) / save / 1e4
        self.assertAlmostEqual(wan, 12.4, delta=0.05)
        self.assertIn(
            "若在假设情景中另计主测约 226 ms 的建模和批量开销，按同一局部点估计还需要约 12.4 万次请求",
            self.norm,
        )
        for phrase in (
            "若与三轮中位数训练的名单比较，cost 换出 42–76 人、joint 换出 41–60 人",
            "翻转 AUC 只报点估计，未估计其区间",
            "旧全窗计时未保留对 Sticky 的逐人差值区间，不能做显著性推断",
            "旧 SCREEN 行省略了唯一的 t80 窗口编号",
        ):
            self.assertIn(phrase, self.norm)

    def test_risk_section_claims(self):
        auc = self.noise["auc"]
        phrases = {
            "风险打分预测负翻转的 AUC 为 .604": f"{auc['loss'][1]:.3f}"[1:],
            "预测正翻转为 .609": f"{auc['gain'][1]:.3f}"[1:],
            "预测任意翻转为 .611": f"{auc['flip'][1]:.3f}"[1:],
            "预测原有命中为 .475": f"{auc['old_hit'][1]:.3f}"[1:],
            "预测失去命中的 AUC 为 .619": f"{self.noise['conditional'][1]:.3f}"[1:],
        }
        for phrase, value in phrases.items():
            self.assertIn(phrase, self.report)
            self.assertTrue(phrase.endswith(value), phrase)
        self.assertIn("只在原有命中的 405 人里", self.report)
        self.assertIn("只在 46 位发生翻转的人里", self.report)
        self.assertIn("以低风险预测新增命中的 AUC 为 .485", self.report)
        self.assertAlmostEqual(self.direction["flip"][1], 0.484615, delta=5e-9)
        exp_ = self.log["expected"]
        self.assertIn("期望 10.51，中央 95% 范围 6–15", self.report)
        self.assertEqual(f"{exp_['neg']:.2f}", "10.51")
        self.assertEqual((_int(exp_["lo"]), _int(exp_["hi"])), (6, 15))
        sel = self.log["select"]
        values = [sel[k]["neg"] for k in ("sticky", "risk", "cost", "joint")]
        self.assertEqual(values, [8, 8, 9, 7])
        self.assertIn("Sticky、risk、cost、joint 分别为 8、8、9、7", self.report)
        self.assertIn("其他转移共同贡献额外 2 次负翻转与 4 次正翻转", self.report)
        self.assertIn("相对 Sticky，目前没有可支持的正向回本周期", self.report)


class TestNegativeCases(unittest.TestCase):
    def setUp(self):
        self.rows = parse_alloc_json()
        self.log = parse_alloc_log()
        self.time_rows, _ = parse_alloc_time()
        self.points = parse_frontier()
        self.noise = parse_noise()
        self.direction = parse_direction()
        self.measure = parse_measure()
        self.direction_check = parse_direction_check()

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
        bad = copy.deepcopy(row)
        bad["cpu"] = [bad["cpu"][0], bad["cpu"][2] + 1, bad["cpu"][1]]
        with self.assertRaises(AssertionError):
            validate_outcome_row(
                list(self.log["out"][(80, "sticky")]), bad, pair, base
            )

    def test_tampered_groups_and_moves_rejected(self):
        out = self.log["out"][(80, "sticky")]
        base = self.log["out"][(80, "locked")]
        gs = copy.deepcopy(self.log["groups"][(80, "sticky")])
        validate_groups(gs, USERS, out, base)
        gs[0]["n"] += 1
        with self.assertRaises(AssertionError):
            validate_groups(gs, USERS, out, base)
        gs2 = copy.deepcopy(self.log["groups"][(80, "sticky")])
        gs2[1]["ndcg"] += 0.01
        with self.assertRaises(AssertionError):
            validate_groups(gs2, USERS, out, base)
        mv = copy.deepcopy(self.log["moves"][(80, "sticky")])
        validate_moves(mv, USERS, out, base, False)
        mv[0]["n"] += 1
        with self.assertRaises(AssertionError):
            validate_moves(mv, USERS, out, base, False)
        mv2 = copy.deepcopy(self.log["moves"][(80, "sticky")])
        mv2[0]["new"] = mv2[0]["old"]
        with self.assertRaises(AssertionError):
            validate_moves(mv2, USERS, out, base, False)
        # locked must have no moves
        with self.assertRaises(AssertionError):
            validate_moves(copy.deepcopy(mv), USERS, out, base, True)

    def test_tampered_select_rejected(self):
        log = copy.deepcopy(self.log)
        validate_select(log)
        log["select"]["cost"]["ndcg"] += 1e-3
        with self.assertRaises(AssertionError):
            validate_select(log)
        log2 = copy.deepcopy(self.log)
        log2["select"]["sticky"]["overlap"] = 381
        with self.assertRaises(AssertionError):
            validate_select(log2)
        log3 = copy.deepcopy(self.log)
        log3["reps"]["joint"][0] += 1e-3
        with self.assertRaises(AssertionError):
            validate_select(log3)
        log4 = copy.deepcopy(self.log)
        log4["versus"]["risk"][12] += 1e-3
        with self.assertRaises(AssertionError):
            validate_select(log4)
        log5 = copy.deepcopy(self.log)
        log5["select"]["cost"]["neg"] += 1
        with self.assertRaises(AssertionError):
            validate_select(log5)

    def test_tampered_expected_and_times_rejected(self):
        log = copy.deepcopy(self.log)
        validate_expected(log, self.points)
        log["expected"]["lo"] = 5.0
        with self.assertRaises(AssertionError):
            validate_expected(log, self.points)
        log2 = copy.deepcopy(self.log)
        log2["expected"]["neg"] += 0.1
        with self.assertRaises(AssertionError):
            validate_expected(log2, self.points)
        log3 = copy.deepcopy(self.log)
        log3["expected"]["hi"] = 16.0
        with self.assertRaises(AssertionError):
            validate_expected(log3, self.points)
        # exact stdlib hypergeometric rejects a wrong quantile
        self.assertEqual(hypergeom_ppf(727, 20, 382, Fraction(25, 1000)), 6)
        self.assertNotEqual(hypergeom_ppf(727, 20, 382, Fraction(25, 1000)), 5)
        tr = copy.deepcopy(self.time_rows)
        validate_time(tr, self.rows)
        tr["cost"]["v"][5] += 0.01
        with self.assertRaises(AssertionError):
            validate_time(tr, self.rows)
        tr2 = copy.deepcopy(self.time_rows)
        tr2["sticky"]["users"] = 6299
        with self.assertRaises(AssertionError):
            validate_time(tr2, self.rows)
        tr3 = copy.deepcopy(self.time_rows)
        tr3["joint"]["reps"] = 2
        with self.assertRaises(AssertionError):
            validate_time(tr3, self.rows)
        tr4 = copy.deepcopy(self.time_rows)
        tr4["risk"]["v"][4] = 9.5
        with self.assertRaises(AssertionError):
            validate_time(tr4, self.rows)
        # p95 ratio over 1.05 rejected by the independent gate as well
        bad_row = copy.deepcopy(self.rows[(80, "cost")])
        bad_row["p95_ratio"] = 1.06
        self.assertEqual(independent.judge(bad_row)["verdict"], "REJECT")

    def test_tampered_frontier_noise_direction_rejected(self):
        pts = copy.deepcopy(self.points)
        validate_frontier(pts, self.log)
        pts[(182, "random")]["neg"] += 1.0
        with self.assertRaises(AssertionError):
            validate_frontier(pts, self.log)
        pts2 = copy.deepcopy(self.points)
        pts2[(364, "risk")]["neg"] = 1.0
        with self.assertRaises(AssertionError):
            validate_frontier(pts2, self.log)
        pts3 = copy.deepcopy(self.points)
        pts3[(382, "cost")]["save"] += 0.01
        with self.assertRaises(AssertionError):
            validate_frontier(pts3, self.log)
        noise = copy.deepcopy(self.noise)
        validate_noise(noise, self.log, self.points)
        noise["auc"]["loss"] = (20, 1.2)
        with self.assertRaises(AssertionError):
            validate_noise(noise, self.log, self.points)
        noise2 = copy.deepcopy(self.noise)
        noise2["auc"]["flip"] = (47, 0.610531)
        with self.assertRaises(AssertionError):
            validate_noise(noise2, self.log, self.points)
        noise3 = copy.deepcopy(self.noise)
        del noise3["replace"][("joint", "rep1", "median")]
        with self.assertRaises(AssertionError):
            validate_noise(noise3, self.log, self.points)
        noise4 = copy.deepcopy(self.noise)
        noise4["fit"][("cost", "median")] = (0.187488, 0.19, 9, 14)
        with self.assertRaises(AssertionError):
            validate_noise(noise4, self.log, self.points)
        d = copy.deepcopy(self.direction)
        validate_direction(d, self.log, self.points)
        d["diff"][6] = 0.5
        with self.assertRaises(AssertionError):
            validate_direction(d, self.log, self.points)
        d2 = copy.deepcopy(self.direction)
        d2["diff"][8] = -0.2  # interval no longer contains the mean
        with self.assertRaises(AssertionError):
            validate_direction(d2, self.log, self.points)
        d3 = copy.deepcopy(self.direction)
        d3["flip"] = (1.2, 0.484615)
        with self.assertRaises(AssertionError):
            validate_direction(d3, self.log, self.points)
        c = copy.deepcopy(self.direction_check)
        validate_direction_check(c, self.direction, self.log)
        c["overlap"] = K + 1  # more than the 382-name quota
        with self.assertRaises(AssertionError):
            validate_direction_check(c, self.direction, self.log)
        c2 = copy.deepcopy(self.direction_check)
        c2["overlap"] = 0  # 764 > 727 cohort: union cannot fit, but still <= K?
        with self.assertRaises(AssertionError):
            validate_direction_check(c2, self.direction, self.log)
        c3 = copy.deepcopy(self.direction_check)
        c3["diff"][6] += 1e-6  # re-run disagrees with direction.log
        with self.assertRaises(AssertionError):
            validate_direction_check(c3, self.direction, self.log)

    def test_tampered_measure_and_roi_rejected(self):
        m = copy.deepcopy(self.measure)
        validate_measure(m, self.log)
        m[70]["n"] = 894
        with self.assertRaises(AssertionError):
            validate_measure(m, self.log)
        m2 = copy.deepcopy(self.measure)
        m2[70]["vals"][0] += 1.0
        with self.assertRaises(AssertionError):
            validate_measure(m2, self.log)
        log = copy.deepcopy(self.log)
        validate_roi(log, self.time_rows)
        log["versus"]["cost"][13] = 0.001  # positive lower bound: no longer crosses zero
        with self.assertRaises(AssertionError):
            validate_roi(log, self.time_rows)
        tr = copy.deepcopy(self.time_rows)
        tr["cost"]["v"][0] = tr["sticky"]["v"][0] - 0.1  # would look faster end-to-end
        with self.assertRaises(AssertionError):
            validate_roi(self.log, tr)


if __name__ == "__main__":
    unittest.main()
