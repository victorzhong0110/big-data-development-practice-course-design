#!/usr/bin/env python3
"""Independent stdlib consistency audit for the stability/workload branch.

Covers stability/17-headroom @ 7b7f587 (base main 8e1769f): WORKLOAD.md and
stability/evidence/workload/{probe,bench,check,cross,headroom}.log + work.json.
Pure standard library: no numpy/sklearn/private snapshots, no network.

What is checked (all derived from the aggregate logs):
  * 6 versions x 6542 users = 39,252 main requests; 6-row work.json invariants;
  * TIMEs vs locked and RELATIVE savings/ratios vs sticky: opposite signs,
    interval order, p95 ratio <= 1.05, rounding to the report table;
  * OUTCOME/GROUP/MOVE/PAIR identities; fixed 1+382+141=524 moves, 523 changed10,
    382/727 quota, B->DS always 2 negative / 4 positive flips;
  * two references: strict SCREEN (vs locked) = independent.py verdicts;
    likes vs locked CPU CI never guarantees 5%; vs sticky gain smaller;
  * likes and cal: EQUAL set, zero one-sided replacement vs likes, identical
    outcome fields in work.json; 362 discordant with sticky = 181 + 181;
  * six-round CROSS: path + dispatch = total, mean(SIX) = total mean,
    5 positive / 1 negative round, likes-cal path and quality exactly zero,
    NDCG/Recall diff and negative/positive flip counts vs sticky;
  * fit/cal: positive NNLS coefficients (near 0.00001167, tag 0), 1638.52 ms
    sample + 2.06 ms fit + both-window counting + sorting = ~1768 ms;
  * headroom: EMPIRICAL 0.023144 ms, overlap 200 <= 382, 0.565% of sticky
    4.09649 ms, 5% line 0.204825 ms, main-test point saving exceeds upper;
    HELD arithmetic (mean, CI, hindsight single-round upper >= held),
    CHURN 96/114/115, three lists pairwise replacement;
  * tampered negatives are exercised in test_deepseek_workload.py.

Not verifiable from aggregates (documented, not asserted): per-user lists,
raw timings, the 727 three-round action differences, the 128-person sample
identity, the 0.165246 ms all-B envelope and 0.142102 ms sticky starting point
(only the reported subtraction 0.165246 - 0.142102 = 0.023144 is consistent).
"""

from __future__ import annotations

import ast
import json
import math
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent
EVIDENCE = ROOT / "evidence"
WORKLOAD = EVIDENCE / "workload"
REPORT = ROOT / "WORKLOAD.md"
VERDICTS = ROOT / "verdicts" / "workload.json"

USERS = 6542
PART = 727
TRAIN = 895
K = 382
POLICIES = ("locked", "sticky", "cost", "likes", "work", "cal")
CANDIDATES = ("cost", "likes", "work", "cal")
FIXED_MOVES = 142            # 141 B->DS + 1 ST->ALS40
SWITCH = K + FIXED_MOVES     # 524
CHANGED = K + 141            # 523 (the single ST->ALS40 switch keeps top-10)
SAMPLE = 128                 # calibration subset size (code constant)
COUNTS = {"t70": 895, "t80": PART}

TOL_PAIR = 2e-8
TOL_WEIGHTED = 2e-7
TOL_TIME = 1e-7
TOL_RATIO = 5e-7
TOL_REL = 1e-7
TOL_MS = 1e-5
TOL_ROUND = 1e-6


def _require(cond, message):
    if not cond:
        raise AssertionError(message)


def _close(a, b, tol, what=""):
    if abs(a - b) > tol:
        raise AssertionError(f"{what}: {a!r} vs {b!r} exceeds {tol:g}")


def _read(name):
    return (WORKLOAD / name).read_text()


def _lines(text):
    return [line.split() for line in text.splitlines() if line.split()]


# --------------------------------------------------------------------------
# parsers
# --------------------------------------------------------------------------

def parse_probe(text=None):
    text = _read("probe.log") if text is None else text
    counts, ms, rounds = {}, {}, []
    for t in _lines(text):
        if t[0] == "COUNTS":
            w = int(t[1])
            _require(w not in counts, f"duplicate COUNTS {w}")
            nums = list(map(float, t[6:]))
            _require(len(nums) == 12, "COUNTS quantiles")
            counts[w] = dict(
                n=int(t[2]), catalog=int(t[3]), build=float(t[4]),
                elapsed=float(t[5]),
                quantiles={k: nums[3 * i:3 * i + 3]
                           for i, k in enumerate(("near", "tags", "likes", "prof"))},
            )
        elif t[0] == "MS":
            ms[int(t[1])] = list(map(float, t[2:]))
            _require(len(ms[int(t[1])]) == 9, "MS 9 means (3 stages x 3 reps)")
        elif t[0] == "ROUND":
            rounds.append((int(t[1]), int(t[2])))
    return dict(counts=counts, ms=ms, rounds=rounds)


def parse_bench(text=None):
    text = _read("bench.log") if text is None else text
    fit, sort, time_rows, relative, meta = None, {}, {}, {}, {}
    for t in _lines(text):
        if t[0] == "FIT_WORK":
            fit = dict(cpu=float(t[1]), fit=float(t[2]), near=float(t[3]), tag=float(t[4]))
        elif t[0] == "SORT":
            sort[t[1]] = float(t[2])
        elif t[0] == "TIME":
            time_rows[t[2]] = dict(window=int(t[1]), users=int(t[3]), reps=int(t[4]),
                                   v=list(map(float, t[5:])))
        elif t[0] == "RELATIVE":
            relative[t[1]] = list(map(float, t[2:]))
        elif t[0] in ("ALLOC", "PART", "TRAIN", "EXTRA_MS"):
            meta[t[0]] = t[1:]
    return dict(fit_work=fit, sort=sort, time=time_rows, relative=relative, meta=meta)


def parse_check(text=None):
    text = _read("check.log") if text is None else text
    fit, sort, degree = None, {}, {}
    repeat, train_assoc, pred, cal_replace = {}, {}, {}, {}
    equal, outcome, groups, moves, pair, screen, meta = None, {}, {}, {}, {}, {}, {}
    for line in text.splitlines():
        t = line.split()
        if not t:
            continue
        head = t[0]
        if head == "FIT_WORK":
            fit = dict(cpu=float(t[1]), fit=float(t[2]), near=float(t[3]), tag=float(t[4]))
        elif head == "SORT":
            sort[t[1]] = float(t[2])
        elif head == "DEGREE":
            degree[int(t[1])] = int(t[2])
        elif head == "REPEAT":
            repeat[(int(t[1]), int(t[2]), int(t[3]))] = list(map(float, t[4:]))
        elif head == "TRAIN_ASSOC":
            train_assoc[(int(t[1]), t[2])] = list(map(float, t[3:]))
        elif head == "PRED":
            pred[t[1]] = dict(
                rho_new=list(map(float, t[2:5])),
                rho_old=list(map(float, t[5:8])),
                vs_sticky=int(t[8]), vs_cost=int(t[9]), vs_likes=int(t[10]),
                reps=list(map(float, t[11:14])),
            )
        elif head == "CAL_REPLACE":
            cal_replace[(int(t[1]), int(t[2]))] = int(t[3])
        elif head == "EQUAL":
            equal = t[1] == "True"
        elif head == "OUTCOME":
            outcome[t[2]] = list(map(float, t[3:]))
        elif head == "GROUP":
            groups.setdefault(t[2], []).append(dict(
                ix=int(t[3]), n=int(t[4]), moved=int(t[5]), ch=int(t[6]),
                neg=int(t[7]), pos=int(t[8]), ndcg=float(t[9]), recall=float(t[10]),
            ))
        elif head == "MOVE":
            moves.setdefault(t[2], []).append(dict(
                old=t[3], new=t[4], n=int(t[5]), ch=int(t[6]), neg=int(t[7]),
                pos=int(t[8]), ndcg=float(t[9]), recall=float(t[10]),
            ))
        elif head == "PAIR":
            pair[t[2]] = list(map(float, t[3:]))
        elif head == "SCREEN":
            m = re.match(r"^SCREEN (\d+) (\S+) (\(.*?\)) (\(.*?\))$", line.strip())
            _require(m is not None, f"malformed SCREEN line: {line!r}")
            _require(int(m.group(1)) == 80, "SCREEN window")
            screen[m.group(2)] = (ast.literal_eval(m.group(3)), ast.literal_eval(m.group(4)))
        elif head in ("ALLOC", "PART", "TRAIN", "EXTRA_MS", "BATCH_MS"):
            meta[head] = t[1:]
    return dict(fit_work=fit, sort=sort, degree=degree, repeat=repeat,
                train_assoc=train_assoc, pred=pred, cal_replace=cal_replace,
                equal=equal, outcome=outcome, groups=groups, moves=moves,
                pair=pair, screen=screen, meta=meta)


def parse_cross(text=None):
    text = _read("cross.log") if text is None else text
    fit, sort, disagree, cross, six, meta = None, {}, None, {}, {}, {}
    for t in _lines(text):
        if t[0] == "FIT_WORK":
            fit = dict(cpu=float(t[1]), fit=float(t[2]), near=float(t[3]), tag=float(t[4]))
        elif t[0] == "SORT":
            sort[t[1]] = float(t[2])
        elif t[0] == "DISAGREE":
            disagree = (int(t[1]), int(t[2]))
        elif t[0] == "CROSS":
            cross[(t[1], t[2])] = list(map(float, t[3:]))
        elif t[0] == "SIX":
            six[(t[1], t[2])] = list(map(float, t[3:]))
        elif t[0] in ("ALLOC", "PART", "TRAIN", "EXTRA_MS", "BATCH_MS"):
            meta[t[0]] = t[1:]
    return dict(fit_work=fit, sort=sort, disagree=disagree, cross=cross, six=six, meta=meta)


def parse_headroom(text=None):
    text = _read("headroom.log") if text is None else text
    empirical, held, churn, mean_held = None, {}, {}, None
    for t in _lines(text):
        if t[0] == "EMPIRICAL":
            empirical = dict(k=int(t[1]), upper=float(t[2]), overlap=int(t[3]))
        elif t[0] == "HELD":
            held[int(t[1])] = dict(train=float(t[2]), held=float(t[3]), single=float(t[4]))
        elif t[0] == "CHURN":
            churn[(int(t[1]), int(t[2]))] = int(t[3])
        elif t[0] == "MEAN_HELD":
            mean_held = list(map(float, t[1:]))
    return dict(empirical=empirical, held=held, churn=churn, mean_held=mean_held)


def parse_work_json(text=None):
    text = _read("work.json") if text is None else text
    return json.loads(text)


def parse_allocation_json():
    return json.loads((EVIDENCE / "allocation.json").read_text())


def parse_legacy_noise():
    """Previous allocation noise.log REPLACE cost rows (cross-round baseline)."""
    out = {}
    for t in _lines((EVIDENCE / "noise.log").read_text()):
        if (t[0] == "REPLACE" and t[1] == "cost"
                and t[2].startswith("rep") and t[3].startswith("rep")):
            out[(t[2], t[3])] = int(t[4])
    return out


# --------------------------------------------------------------------------
# validators
# --------------------------------------------------------------------------

def validate_work_rows(rows):
    _require(isinstance(rows, list) and len(rows) == len(POLICIES), "work.json row count")
    _require([r["name"] for r in rows] == list(POLICIES), "work.json order/names")
    by = {}
    for r in rows:
        name = r["name"]
        _require(r["window"] == 80, f"{name} window")
        _require(r["users"] == USERS, f"{name} users")
        for f in ("switch", "changed10", "negative", "coverage", "base_coverage", "empty", "base_empty"):
            _require(type(r[f]) is int and r[f] >= 0, f"{name} {f} int/range")
        _require(r["users"] >= r["switch"] >= r["changed10"] >= r["negative"], f"{name} count nesting")
        _require(r["empty"] <= r["users"] and r["base_empty"] <= r["users"], f"{name} empty range")
        _require(r["base_coverage"] > 0, f"{name} base_coverage")
        _require(r["coverage"] <= r["users"], f"{name} coverage range")
        for k in ("ndcg", "recall", "cpu"):
            z = r[k]
            _require(isinstance(z, list) and len(z) == 3, f"{name} {k} interval")
            _require(all(isinstance(x, (int, float)) and math.isfinite(x) for x in z), f"{name} {k} finite")
            _require(z[1] <= z[0] <= z[2], f"{name} {k} order")
        _require(isinstance(r["p95_ratio"], (int, float)) and math.isfinite(r["p95_ratio"]) and r["p95_ratio"] > 0, f"{name} p95_ratio")
        by[name] = r
    locked = by["locked"]
    _require(locked["switch"] == 0 and locked["changed10"] == 0 and locked["negative"] == 0, "locked unchanged")
    _require(all(x == 0 for x in locked["ndcg"] + locked["recall"] + locked["cpu"]), "locked zero deltas")
    _close(locked["p95_ratio"], 1.0, 1e-12, "locked p95 ratio")
    _require(locked["coverage"] == locked["base_coverage"] and locked["empty"] == locked["base_empty"], "locked base")
    for name in POLICIES[1:]:
        r = by[name]
        _require(r["switch"] == SWITCH, f"{name} switch == 382+142")
        _require(r["changed10"] == CHANGED, f"{name} changed10 == 382+141")
        _require(r["base_coverage"] == locked["base_coverage"] and r["base_empty"] == locked["base_empty"], f"{name} base fields")
    return by


def validate_outcomes(log, rows):
    out, pair = log["outcome"], log["pair"]
    _require(set(out) == set(POLICIES) and set(pair) == set(POLICIES), "OUTCOME/PAIR keys")
    base = out["locked"]
    for name in POLICIES:
        o, r, p = out[name], rows[name], pair[name]
        _require(len(o) == 14, f"{name} OUTCOME fields")
        _require(len(p) == 12, f"{name} PAIR fields")
        _require(int(round(o[2])) == r["switch"], f"{name} switch")
        _require(int(round(o[3])) == r["changed10"], f"{name} changed10")
        _require(int(round(o[8])) == r["negative"], f"{name} negative")
        _close(o[0] - base[0], r["ndcg"][0], TOL_PAIR, f"{name} ndcg mean")
        _close(o[1] - base[1], r["recall"][0], TOL_PAIR, f"{name} recall mean")
        for j in range(3):
            _close(p[j], r["ndcg"][j], TOL_PAIR, f"{name} ndcg interval {j}")
            _close(p[3 + j], r["recall"][j], TOL_PAIR, f"{name} recall interval {j}")
        _require(r["ndcg"][1] <= o[0] - base[0] <= r["ndcg"][2], f"{name} ndcg mean inside interval")
        _require(r["recall"][1] <= o[1] - base[1] <= r["recall"][2], f"{name} recall mean inside interval")


def validate_groups_moves(log, rows):
    out, groups, moves = log["outcome"], log["groups"], log["moves"]
    base = out["locked"]
    _require(set(groups) == set(POLICIES) and set(moves) == set(POLICIES[1:]), "GROUP/MOVE keys")
    for name in POLICIES:
        o, r = out[name], rows[name]
        g, m = groups[name], moves.get(name, [])
        _require([x["ix"] for x in g] == [0, 1, 2], f"{name} group indices")
        _require(sum(x["n"] for x in g) == USERS, f"{name} group sum")
        for idx, key in ((2, "moved"), (3, "ch"), (8, "neg"), (9, "pos")):
            _require(sum(x[key] for x in g) == int(round(o[idx])), f"{name} group {key} sum")
        wn = sum(x["n"] * x["ndcg"] for x in g) / USERS
        wr = sum(x["n"] * x["recall"] for x in g) / USERS
        _close(wn, o[0] - base[0], TOL_WEIGHTED, f"{name} group ndcg")
        _close(wr, o[1] - base[1], TOL_WEIGHTED, f"{name} group recall")
        if name == "locked":
            _require(not m, "locked must not move")
            _require(all(x["moved"] == 0 and x["ch"] == 0 for x in g), "locked groups unchanged")
            continue
        for x in m:
            _require(x["old"] in ("ST", "B") and x["new"] in ("ST", "ALS40", "DS"), f"{name} move action")
            _require(x["old"] != x["new"], f"{name} move self")
        for idx, key in ((2, "n"), (3, "ch"), (8, "neg"), (9, "pos")):
            _require(sum(x[key] for x in m) == int(round(o[idx])), f"{name} move {key} sum")
        cn = sum(x["n"] * x["ndcg"] for x in m) / USERS
        cr = sum(x["n"] * x["recall"] for x in m) / USERS
        _close(cn, o[0] - base[0], TOL_WEIGHTED, f"{name} move ndcg")
        _close(cr, o[1] - base[1], TOL_WEIGHTED, f"{name} move recall")
        # fixed structure: 1 ST->ALS40 (0 changed), 382 B->ST, 141 B->DS
        sig = sorted((x["old"], x["new"], x["n"], x["ch"]) for x in m)
        _require(sig == [("B", "DS", FIXED_MOVES - 1, FIXED_MOVES - 1),
                         ("B", "ST", K, K),
                         ("ST", "ALS40", 1, 0)], f"{name} move structure {sig}")
        other = [x for x in m if (x["old"], x["new"]) != ("B", "ST")]
        _require(sum(x["neg"] for x in other) == 2 and sum(x["pos"] for x in other) == 4,
                 f"{name} other moves contribute 2 negative / 4 positive")
        _require(sum(x["n"] for x in other) == FIXED_MOVES, f"{name} fixed moves")
        # the 382-name slot contributes the flips on top of the fixed moves
        bs = next(x for x in m if (x["old"], x["new"]) == ("B", "ST"))
        _require(bs["neg"] == int(round(o[8])) - 2 and bs["pos"] == int(round(o[9])) - 4,
                 f"{name} B->ST flips vs OUTCOME")
        _require(sum(x["n"] for x in m) == SWITCH and sum(x["ch"] for x in m) == CHANGED, f"{name} totals")


def validate_timing(bench, rows):
    times, rel = bench["time"], bench["relative"]
    _require(set(times) == set(POLICIES) and set(rel) == set(POLICIES), "TIME/RELATIVE keys")
    base = times["locked"]["v"]
    sticky = times["sticky"]["v"]
    _require(times["sticky"]["v"][0] < base[0], "sticky faster than locked (new batch)")
    for name, e in times.items():
        _require(e["window"] == 80 and e["users"] == USERS and e["reps"] == 1, f"{name} TIME header")
        v = e["v"]
        _require(len(v) == 8, f"{name} TIME fields")
        ratio = v[0] / base[0] - 1
        _close(v[5], ratio, TOL_TIME, f"{name} TIME ratio")
        _require(v[6] <= v[5] <= v[7], f"{name} TIME interval order")
        p95 = v[4] / base[4]
        _require(p95 <= 1.05, f"{name} p95 ratio <= 1.05")
        row = rows[name]
        for i in range(3):
            _close(row["cpu"][i], v[5 + i], TOL_TIME, f"{name} row cpu {i}")
        _close(row["p95_ratio"], p95, TOL_RATIO, f"{name} row p95_ratio")
    _close(base[5], 0.0, TOL_TIME, "locked ratio zero")
    total = sum(e["users"] * e["reps"] for e in times.values())
    _require(total == USERS * len(POLICIES) == 39252, "main request total 6 x 6542")
    for name, r in rel.items():
        _require(len(r) == 4, f"{name} RELATIVE fields")
        v = times[name]["v"]
        save = sticky[0] - v[0]
        ratio = v[0] / sticky[0] - 1
        _close(r[0], save, TOL_REL, f"{name} RELATIVE save")
        _close(r[1], ratio, TOL_REL, f"{name} RELATIVE ratio")
        _require(r[2] <= r[1] <= r[3], f"{name} RELATIVE interval order")
        if name == "sticky":
            _require(all(x == 0.0 for x in r), "sticky RELATIVE zeros")
        else:
            _require((r[0] > 0) == (r[1] < 0), f"{name} saving and ratio signs opposite")


def validate_stability(check, rows, probe):
    repeat, pred, assoc = check["repeat"], check["pred"], check["train_assoc"]
    _require(set(repeat) == {(w, i, j) for w in (70, 80)
                             for i in range(3) for j in range(i + 1, 3)}, "REPEAT pairs")
    for key, z in repeat.items():
        _require(len(z) == 9, f"REPEAT {key} fields")
        for k, a, b in ((0, 0, 3), (3, 3, 6), (6, 6, 9)):
            _require(z[a + 1] <= z[a] <= z[a + 2], f"REPEAT {key} block {k} order")
            _require(-1.0 <= z[a] <= 1.0, f"REPEAT {key} block {k} range")
    _require(set(check["degree"]) == {70, 80}, "DEGREE windows")
    _require(probe["counts"][70]["n"] == TRAIN and probe["counts"][80]["n"] == PART, "COUNTS cohort sizes")
    _require(set(pred) == set(CANDIDATES), "PRED candidates")
    for name, p in pred.items():
        _require(len(p["rho_new"]) == 3 and len(p["rho_old"]) == 3 and len(p["reps"]) == 3, f"PRED {name} fields")
        for z in (p["rho_new"], p["rho_old"]):
            _require(-1.0 <= z[1] <= z[0] <= z[2] <= 1.0, f"PRED {name} rho order/range")
        for count in (p["vs_sticky"], p["vs_cost"], p["vs_likes"]):
            _require(0 <= count <= K, f"PRED {name} replacement range")
    _require(set(assoc) == {(70, "likes"), (70, "work")}, "TRAIN_ASSOC keys")
    for key, z in assoc.items():
        _require(-1.0 <= z[1] <= z[0] <= z[2] <= 1.0, f"TRAIN_ASSOC {key} order/range")
    _require(set(check["cal_replace"]) == {(0, 1), (0, 2), (1, 2)}, "CAL_REPLACE pairs")
    for v in check["cal_replace"].values():
        _require(0 <= v <= K, "CAL_REPLACE range")
    _require(check["equal"] is True, "EQUAL likes == cal")


def validate_cross(cross, check, rows):
    _require(cross["disagree"] is not None, "DISAGREE missing")
    dis_t, dis_lc = cross["disagree"]
    _require(0 <= dis_lc <= dis_t <= USERS, "DISAGREE range")
    _require(dis_lc == 0, "likes/cal switch decisions identical on all 6542")
    _require(set(cross["cross"]) == {("sticky", "likes"), ("sticky", "cal"), ("likes", "cal")}, "CROSS pairs")
    _require(set(cross["six"]) == set(cross["cross"]), "SIX pairs")
    for key, z in cross["cross"].items():
        _require(len(z) == 15, f"CROSS {key} fields")
        for g in range(5):
            mean, lo, hi = z[3 * g:3 * g + 3]
            _require(lo <= mean <= hi, f"CROSS {key} interval {g}")
        _require(len(cross["six"][key]) == 6, f"SIX {key} fields")
        _close(z[6], z[0] + z[3], 2e-8, f"CROSS {key} total = path + dispatch")
        six = cross["six"][key]
        _close(sum(six) / 6, z[6], 2e-8, f"SIX {key} mean = total mean")
    # likes-cal: zero path and zero quality differences
    lc = cross["cross"][("likes", "cal")]
    _require(all(x == 0.0 for x in lc[0:3] + lc[9:15]), "likes-cal path and quality differences zero")
    six_lc = cross["six"][("likes", "cal")]
    _close(sum(six_lc) / 6, lc[6], 2e-8, "SIX likes-cal mean")


def validate_fit(probe, bench, check, cross):
    fits = [bench["fit_work"], check["fit_work"], cross["fit_work"]]
    _require(all(f is not None for f in fits), "FIT_WORK present")
    cpu, fit_ms, near, tag = fits[0]["cpu"], fits[0]["fit"], fits[0]["near"], fits[0]["tag"]
    for f in fits:
        _require(f["cpu"] == cpu, "FIT_WORK sample CPU identical across logs")
        _require(f["near"] == near and f["tag"] == tag, "FIT_WORK coefficients identical across logs")
    _require(near > 0 and tag == 0.0, "NNLS coefficients nonnegative, tag zero")
    _require(abs(fit_ms - 2.06) < 0.005, "bench FIT_WORK fit ~ 2.06 ms")
    c70, c80 = probe["counts"][70], probe["counts"][80]
    total = (cpu + fit_ms
             + c70["build"] + c70["elapsed"]
             + c80["build"] + c80["elapsed"]
             + sum(bench["sort"].values()))
    _require(abs(total - 1768.0) < 1.0, f"collection total ~1768 ms, got {total}")
    _require(abs(total / 1e6 - 0.00177) < 0.00001, f"per-request amortization ~0.00177, got {total / 1e6}")
    return total


def validate_headroom(head, bench):
    emp, held, churn, mean = head["empirical"], head["held"], head["churn"], head["mean_held"]
    _require(emp is not None and emp["k"] == K, "EMPIRICAL quota")
    _require(0 <= emp["overlap"] <= K, "EMPIRICAL overlap range")
    _require(emp["upper"] > 0, "EMPIRICAL upper positive")
    _require(set(held) == {0, 1, 2}, "HELD rounds")
    for h, e in held.items():
        _require(e["single"] >= -1e-12, f"HELD {h} single-round upper nonnegative")
        _require(e["single"] + 1e-9 >= abs(e["held"]), f"HELD {h} single >= absorbed selection gain")
        _require(math.isfinite(e["held"]) and math.isfinite(e["train"]), f"HELD {h} finite")
    _require(set(churn) == {(0, 1), (0, 2), (1, 2)}, "CHURN pairs")
    for v in churn.values():
        _require(0 <= v <= K, "CHURN range")
    _require(mean is not None and len(mean) == 3, "MEAN_HELD")
    _require(mean[1] <= mean[0] <= mean[2], "MEAN_HELD interval order")
    _close(mean[0], sum(e["held"] for e in held.values()) / 3, TOL_PAIR, "MEAN_HELD mean")
    _close(mean[0], sum(held[h]["held"] for h in (0, 1, 2)) / 3, TOL_PAIR, "MEAN_HELD held mean")
    sticky_cpu = bench["time"]["sticky"]["v"][0]
    share = emp["upper"] / sticky_cpu
    _require(abs(share - 0.00565) < 0.00001, f"headroom share ~0.565%, got {share}")
    _require(abs(sticky_cpu * 0.05 - 0.204825) < 1e-5, "5% line ~0.204825 ms")
    return share, sticky_cpu * 0.05


def validate_cross_section(check, rows):
    """Claims connecting CROSS / PRED / OUTCOME / report numbers."""
    out = check["outcome"]
    pred = check["pred"]
    # likes vs cal: equal sets => EQUAL True, zero replacement vs likes
    _require(pred["cal"]["vs_likes"] == 0 and pred["likes"]["vs_likes"] == 0, "cal/likes replacement zero")
    _require(pred["cal"]["reps"] == pred["likes"]["reps"], "cal/likes identical three-round path savings")
    for k in ("ndcg", "recall", "negative", "coverage", "switch", "changed10"):
        _require(rows["cal"][k] == rows["likes"][k], f"cal/likes identical outcome field {k}")
    # flips vs sticky from OUTCOME (positive counts are not stored in work.json)
    _require(int(round(out["likes"][8] - out["sticky"][8])) == 3, "likes +3 negative flips vs sticky")
    _require(int(round(out["likes"][9] - out["sticky"][9])) == -3, "likes -3 positive flips vs sticky")
    # replacement numbers stated in WORKLOAD.md
    expect = {"cost": (178, 0, 33), "likes": (181, 33, 0), "work": (177, 42, 26), "cal": (181, 33, 0)}
    for name, triple in expect.items():
        p = pred[name]
        _require((p["vs_sticky"], p["vs_cost"], p["vs_likes"]) == triple, f"PRED {name} replacement {triple}")


# --------------------------------------------------------------------------
# one-shot audit used by tests and CLI
# --------------------------------------------------------------------------

def audit(report=True):
    probe = parse_probe()
    bench = parse_bench()
    check = parse_check()
    cross = parse_cross()
    head = parse_headroom()
    raw = parse_work_json()
    rows = validate_work_rows(raw)
    validate_outcomes(check, rows)
    validate_groups_moves(check, rows)
    validate_timing(bench, rows)
    validate_stability(check, rows, probe)
    validate_cross(cross, check, rows)
    total = validate_fit(probe, bench, check, cross)
    share, five = validate_headroom(head, bench)
    validate_cross_section(check, rows)
    # cross-log header consistency
    for name, log in (("bench", bench), ("check", check), ("cross", cross)):
        m = log["meta"]
        _require(m["ALLOC"][0] == "80", f"{name} ALLOC window")
        _require(m["PART"][0] == "80" and m["PART"][1] == str(TRAIN), f"{name} PART")
        _require(m["PART"][3] == "4", f"{name} PART margin 4")
        _require(m["TRAIN"][0] == str(TRAIN) and m["TRAIN"][1] == "22", f"{name} TRAIN support 22")
    _require(probe["counts"][70]["catalog"] == 36529 and probe["counts"][80]["catalog"] == 50977, "catalog sizes")
    _require(len(probe["rounds"]) == 8, "ROUND lines 2 windows x (pre + 3 reps)")
    return dict(rows=rows, probe=probe, bench=bench, check=check, cross=cross,
                head=head, total_ms=total, share=share, five=five)


if __name__ == "__main__":
    result = audit()
    print(json.dumps({
        "rows": [f"{r['name']}:{r['switch']}/{r['changed10']}/{r['negative']}" for r in result["rows"].values()],
        "requests": sum(e["users"] * e["reps"] for e in result["bench"]["time"].values()),
        "collection_ms": round(result["total_ms"], 2),
        "headroom_share": round(result["share"], 6),
    }, ensure_ascii=False, indent=2))
