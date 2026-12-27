#!/usr/bin/env python3
"""Pure standard-library independent audit of discovery/39-drift evidence.

Includes independent small-sample implementations (no NumPy/SciPy/pandas) for
uniform-tie NDCG expectation, matched-random bucket sampling, dynamic seat
policy, cold-start cutoffs and early-feedback age buckets. Also cross-checks all
public aggregate logs and source guards.
"""

from __future__ import annotations

import hashlib
import math
import random
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EV = "discovery/evidence"
SEEDS = (7, 23, 79, 191, 503)
CUT = {70: 1476381981, 80: 1538547585}
END = {70: 1538547585, 80: 1604590052}


class AuditError(AssertionError):
    pass


def need(cond, msg):
    if not cond:
        raise AuditError(msg)


def text(root, rel, overrides=None):
    if overrides and rel in overrides:
        return overrides[rel]
    p = Path(root) / rel
    need(p.is_file(), "missing file: " + rel)
    return p.read_text(encoding="utf-8")


def rows(src, tag):
    return [line.split()[1:] for line in src.splitlines() if line.split() and line.split()[0] == tag]


def exactly(rs, n, label):
    need(len(rs) == n, "%s: expected %d rows, got %d" % (label, n, len(rs)))
    return rs


def ints(row, start, n, label):
    out = []
    for x in row[start : start + n]:
        try:
            out.append(int(x))
        except ValueError as exc:
            raise AuditError("%s: not integer %r" % (label, x)) from exc
    need(len(out) == n, label + ": short int row")
    return out


def floats(row, start, n, label):
    out = []
    for x in row[start : start + n]:
        try:
            out.append(float(x))
        except ValueError as exc:
            raise AuditError("%s: not float %r" % (label, x)) from exc
    need(len(out) == n, label + ": short float row")
    return out


# ---- independent small-sample algorithms ---------------------------------

def ideal_discounts(k=10):
    return [1.0 / math.log2(i + 2) for i in range(k)]


def expected_ndcg(y, scores, positives):
    """Expected binary NDCG@10 with uniform order inside every equal-score block."""
    need(len(y) == len(scores), "y/scores length")
    need(positives > 0, "positive count")
    ideal = ideal_discounts(10)
    denom = sum(ideal[: min(10, positives)])
    total = 0.0
    start = 0
    for value in sorted(set(scores), reverse=True):
        members = [i for i, s in enumerate(scores) if s == value]
        size = len(members)
        hits = sum(1 for i in members if y[i])
        end = min(10, start + size)
        if start < 10:
            mass = sum(ideal[start:end])
            total += (hits / size) * mass
        start += size
    return total / denom


def ndcg_for_order(y, order, positives):
    ideal = ideal_discounts(10)
    denom = sum(ideal[: min(10, positives)])
    dcg = sum(ideal[pos] for pos, i in enumerate(order[:10]) if y[i])
    return dcg / denom


def shortlist_indices(volume, seen, width=10):
    need(len(volume) == len(seen), "shortlist length")
    avail = [i for i, s in enumerate(seen) if not s]
    if len(avail) <= width:
        return avail
    ordered = sorted((volume[i] for i in avail), reverse=True)
    threshold = ordered[width - 1]
    return [i for i in avail if volume[i] >= threshold]


def log2_bucket(count):
    need(count > 0, "bucket count must be positive")
    return count.bit_length() - 1


def matched_pick(unfamiliar, anchors, bucket, rng):
    """Sequential without-replacement draw in each anchor's floor(log2) bucket."""
    available = list(unfamiliar)
    selected = []
    for anchor in anchors:
        band = bucket[anchor]
        same = [x for x in available if bucket[x] == band]
        need(bool(same), "empty bucket for anchor")
        mid = rng.choice(same)
        available.remove(mid)
        selected.append(mid)
    return selected


def prepare_policy(c, b, known, n_known_liked, code):
    original = [x for x in c if x > 0]
    extras = [x for x in b if x > 0 and x not in original]
    if not known:
        return original, extras, [], [], 0
    inside = known
    outside = ((1 << 32) - 1) & ~inside
    unfamiliar = [x for x in extras if code[x] & outside]
    linked = [x for x in unfamiliar if code[x] & inside]
    seats = 0
    if n_known_liked >= 5 and not any(code[x] & outside for x in original):
        seats = 2 if n_known_liked >= 20 and known.bit_count() >= 5 else 1
    return original, extras, unfamiliar, linked, seats


def choose_policy(original, chosen, limit, extra_candidates):
    k = min(limit, len(chosen), len(original))
    if not k:
        return list(original)
    picked = list(chosen[:k])
    return list(original[:-k]) + picked


def is_cold(first_ts, cut):
    return first_ts >= cut - 90 * 86400


def early_bucket(age_seconds, k):
    return age_seconds < k * 86400


def full_utc_days_after(day_index, end_timestamp, days=30):
    return day_index + days < end_timestamp // 86400


def decay_weight(ts, tmax, half_life_days=365):
    return 2.0 ** ((ts - tmax) / (half_life_days * 86400))


# ---- aggregate validators ------------------------------------------------

def validate_cold(root, ov=None):
    src = text(root, EV + "/cold.log", ov)
    doc = text(root, "discovery/COLD.md", ov)
    cats = exactly(rows(src, "CATALOG"), 2, "CATALOG")
    cat = {}
    for r in cats:
        need(len(r) == 13, "CATALOG width")
        w = r[0]
        need(w in ("70", "80") and w not in cat, "CATALOG window")
        n, cold, miss_g, miss_y, recent, future, eligible = ints(r, 1, 7, "CATALOG")
        batch_pos, total_pos, absent_items, absent_pos = ints(r, 8, 4, "CATALOG")
        wall = float(r[12])
        need(n == {"70": 6299, "80": 6542}[w], "CATALOG n")
        need(0 < cold <= n and 0 <= miss_g <= cold and 0 <= miss_y <= cold, "CATALOG cold/missing")
        need(0 <= recent <= cold and 0 <= future <= cold, "CATALOG year dates")
        earlier = cold - miss_y - recent - future
        need(earlier >= 0, "CATALOG year partition")
        need(0 < eligible <= n and 0 < batch_pos <= total_pos, "CATALOG positives")
        need(0 <= absent_items <= total_pos and 0 <= absent_pos <= total_pos, "CATALOG absent")
        need(wall > 0, "CATALOG wall")
        cat[w] = (n, cold, miss_g, miss_y, recent, future, earlier, eligible, batch_pos, total_pos, absent_items, absent_pos)
    need(cat["70"][1] == 1331 and cat["70"][7] == 3012 and cat["70"][8] == 6570 and cat["70"][9] == 222908, "CATALOG 70 values")
    need(cat["80"][1] == 1877 and cat["80"][7] == 2037 and cat["80"][8] == 4399 and cat["80"][9] == 226357, "CATALOG 80 values")
    need(cat["70"][2] == 191 and cat["70"][4] == 454 and cat["70"][5] == 0 and cat["70"][6] == 861, "CATALOG 70 year/missing")
    need(cat["80"][2] == 215 and cat["80"][4] == 569 and cat["80"][5] == 0 and cat["80"][6] == 1289, "CATALOG 80 year/missing")
    for w in ("70", "80"):
        need(round(cat[w][11] / cat[w][9] * 100, 1) == {"70": 14.6, "80": 14.8}[w], "invisible positive share")
    need("14.6%" in doc and "14.8%" in doc, "COLD doc invisible share")
    profiles = exactly(rows(src, "PROFILE"), 2, "PROFILE")
    prof = {}
    for r in profiles:
        need(len(r) == 6, "PROFILE width")
        w = r[0]
        empty = int(r[1])
        cpu, p50, p95, p99 = floats(r, 2, 4, "PROFILE")
        need(empty >= 0 and cpu > 0 and 0 < p50 <= p95 <= p99, "PROFILE values")
        prof[w] = empty
    need(prof == {"70": 11, "80": 9}, "PROFILE empty counts")

    cold_rows = exactly(rows(src, "COLD"), 18, "COLD")
    methods = {"global", "personal", "recent", "warm", "7", "23", "79", "191", "503"}
    arms = {}
    for r in cold_rows:
        need(len(r) == 12, "COLD width")
        w, method = r[0], r[1]
        need((w, method) not in arms, "COLD duplicate")
        ndcg, recall, hit_rate = floats(r, 2, 3, "COLD")
        hit_count, cover, empty = ints(r, 5, 3, "COLD")
        cpu, p50, p95, p99 = floats(r, 8, 4, "COLD")
        n = cat[w][0]
        need(method in methods and 0 <= ndcg <= 1 and 0 <= recall <= 1 and 0 <= hit_rate <= 1, "COLD metrics")
        need(0 <= hit_count <= n and 0 <= cover <= cat[w][1] and 0 <= empty <= n, "COLD counts")
        need(abs(hit_count - hit_rate * cat[w][7]) <= 1.0, "COLD hit count/rate " + w + method)
        need(cpu > 0 and 0 < p50 <= p95 <= p99, "COLD costs")
        arms[(w, method)] = (ndcg, recall, hit_rate)
    need(set(arms) == {(w, m) for w in ("70", "80") for m in methods}, "COLD coverage")
    for w in ("70", "80"):
        seed_rows = [arms[(w, str(s))] for s in SEEDS]
        rand = rows(src, "RANDOM")
        rr = [r for r in rand if r[0] == w]
        need(len(rr) == 1 and len(rr[0]) == 4, "RANDOM row")
        vals = floats(rr[0], 1, 3, "RANDOM")
        mean_seed = [sum(x[i] for x in seed_rows) / 5 for i in range(3)]
        for i in range(3):
            need(abs(mean_seed[i] - vals[i]) <= 1e-7, "RANDOM != seed mean " + w)
        arms[(w, "random")] = tuple(vals)
    gaps = {}
    for r in rows(src, "GAP"):
        need(len(r) == 9, "GAP width")
        w, a, b = r[0], r[1], r[2]
        vals = floats(r, 3, 6, "GAP")
        need((w, a, b) not in gaps, "GAP duplicate")
        need(vals[1] <= vals[0] <= vals[2] and vals[4] <= vals[3] <= vals[5], "GAP CI")
        da = arms[(w, a)]
        db = arms[(w, b)]
        need(abs(vals[0] - (da[0] - db[0])) <= 1e-7, "GAP ndcg mean")
        need(abs(vals[3] - (da[1] - db[1])) <= 1e-7, "GAP recall mean")
        gaps[(w, a, b)] = vals
    for w in ("70", "80"):
        need(gaps[(w, "personal", "global")][1] > 0, "personal-global NDCG lower positive")
        need(gaps[(w, "personal", "random")][1] < 0 < gaps[(w, "personal", "random")][2], "personal-random NDCG crosses zero")
        need(gaps[(w, "recent", "personal")][1] < 0 < gaps[(w, "recent", "personal")][2], "recent-personal NDCG crosses zero")
    need(gaps[("80", "personal", "random")][4] > 0, "t80 personal recall lower positive")
    need(gaps[("70", "personal", "random")][4] < 0 < gaps[("70", "personal", "random")][5], "t70 personal recall crosses zero")
    return {"cat": cat, "arms": arms, "gaps": gaps, "profile": prof}


def validate_early(root, ov=None):
    src = text(root, EV + "/early.log", ov)
    doc = text(root, "discovery/COLD.md", ov)
    early = exactly(rows(src, "EARLY"), 2, "EARLY")
    coh = {}
    for r in early:
        need(len(r) == 7, "EARLY width")
        w = r[0]
        need(w in ("70", "80") and w not in coh, "EARLY window")
        vals = ints(r, 1, 6, "EARLY")
        need(vals[0] > 0 and vals[1] <= {"70": 6299, "80": 6542}[w] and vals[2] > 0, "EARLY counts")
        need(0 < vals[3] <= vals[4] <= vals[5] <= vals[0], "EARLY gt1 monotonic")
        coh[w] = vals
    need(coh["70"] == [892, 1620, 2832, 78, 143, 220], "EARLY 70 values")
    need(coh["80"] == [1411, 1617, 2861, 101, 171, 264], "EARLY 80 values")
    need("78 / 101" in doc and "143 / 171" in doc and "220 / 264" in doc, "COLD early count claim")

    scores = {}
    for r in rows(src, "SCORE"):
        need(len(r) == 11, "SCORE width")
        w, arm = r[0], r[1]
        ndcg, recall = floats(r, 2, 2, "SCORE")
        hit, cover, empty = ints(r, 4, 3, "SCORE")
        cpu, p50, p95, p99 = floats(r, 7, 4, "SCORE")
        need((w, arm) not in scores, "SCORE duplicate")
        need(0 <= ndcg <= 1 and 0 <= recall <= 1, "SCORE metrics")
        need(0 <= hit <= coh[w][1] and 0 <= cover <= coh[w][0] and 0 <= empty <= coh[w][1], "SCORE counts")
        need(cpu > 0 and 0 < p50 <= p95 <= p99, "SCORE costs")
        scores[(w, arm)] = (ndcg, recall)
    arms = {"0p", "1v", "1p", "7v", "7p", "28v", "28p"}
    need(set(scores) == {(w, a) for w in ("70", "80") for a in arms}, "SCORE coverage")
    diffs = {}
    for r in rows(src, "DIFF"):
        need(len(r) == 9, "DIFF width")
        w, a, b = r[0], r[1], r[2]
        vals = floats(r, 3, 6, "DIFF")
        need((w, a, b) not in diffs, "DIFF duplicate")
        need(vals[1] <= vals[0] <= vals[2] and vals[4] <= vals[3] <= vals[5], "DIFF CI")
        sa, sb = scores[(w, a)], scores[(w, b)]
        need(abs(vals[0] - (sa[0] - sb[0])) <= 1e-7, "DIFF ndcg mean")
        need(abs(vals[3] - (sa[1] - sb[1])) <= 1e-7, "DIFF recall mean")
        diffs[(w, a, b)] = vals
    expect_pairs = {("1v", "0p"), ("7v", "1v"), ("28v", "7v"), ("1p", "1v"), ("7p", "7v"), ("28p", "28v")}
    need(set(diffs) == {(w, a, b) for w in ("70", "80") for a, b in expect_pairs}, "DIFF coverage")
    for w in ("70", "80"):
        need(diffs[(w, "1p", "1v")][1] > 0, "1p-1v NDCG user interval positive")
        need(diffs[(w, "7p", "7v")][1] < 0 < diffs[(w, "7p", "7v")][2], "7p-7v NDCG crosses zero")
        need(diffs[(w, "7v", "1v")][1] > 0, "7v-1v positive")
    need("首日个性化增益为 .00316 / .01537" in doc, "COLD early gain claim")
    return {"early": coh, "scores": scores, "diffs": diffs}


def validate_ties(root, ov=None):
    src = text(root, EV + "/tie.log", ov)
    doc = text(root, "discovery/TIES.md", ov)
    exact = {}
    for r in rows(src, "EXACT"):
        need(len(r) == 11, "EXACT width")
        w, k = r[0], r[1]
        vals = floats(r, 2, 9, "EXACT")
        need((w, k) not in exact, "EXACT duplicate")
        need(all(0 <= x <= 1 for x in vals[:3]), "EXACT metric range")
        need(abs(vals[3] - (vals[2] - vals[0])) <= 1e-7, "EXACT personal-volume mean")
        need(abs(vals[6] - (vals[2] - vals[1])) <= 1e-7, "EXACT personal-global mean")
        need(vals[4] <= vals[3] <= vals[5] and vals[7] <= vals[6] <= vals[8], "EXACT CI order")
        exact[(w, k)] = vals
    need(set(exact) == {(w, k) for w in ("70", "80") for k in ("1", "7", "28")}, "EXACT coverage")
    targets = {}
    for r in rows(src, "TARGET"):
        need(len(r) == 5, "TARGET width")
        w, k = r[0], r[1]
        need((w, k) not in targets, "TARGET duplicate")
        n = int(r[2])
        v, p = floats(r, 3, 2, "TARGET")
        need(n == {"70": 1620, "80": 1617}[w], "TARGET n")
        targets[(w, k)] = (n, v, p)
    need(set(targets) == set(exact), "TARGET coverage")
    checks = {}
    for r in rows(src, "CHECK"):
        need(len(r) == 10, "CHECK width")
        w, k, kind = r[0], r[1], r[2]
        vals = floats(r, 3, 3, "CHECK")
        count = int(r[6])
        ci = floats(r, 7, 3, "CHECK")
        need(kind in ("order", "shuffle") and (w, k, kind) not in checks, "CHECK duplicate/kind")
        need(vals[0] <= vals[1] <= vals[2], "CHECK min/median/max")
        need(0 <= count <= 50 and ci[1] <= ci[0] <= ci[2], "CHECK count/CI")
        checks[(w, k, kind)] = (vals, count, ci)
    need(set(checks) == {(w, k, kind) for w in ("70", "80") for k in ("1", "7", "28") for kind in ("order", "shuffle")}, "CHECK coverage")
    # TARGET reproduces the early fixed-seed 12 NDCG values verbatim.
    early = validate_early(root, ov)["scores"]
    for (w, k), (n, v, p) in targets.items():
        need(abs(v - early[(w, k + "v")][0]) <= 1e-12, "TARGET v != early SCORE " + w + k)
        need(abs(p - early[(w, k + "p")][0]) <= 1e-12, "TARGET p != early SCORE " + w + k)
    need(checks[("70", "1", "order")][1] == 45 and checks[("80", "1", "order")][1] == 49, "TIES order win counts")
    need(checks[("70", "1", "order")][0][0] == 0.03253073 and checks[("70", "1", "order")][0][2] == 0.0935879, "TIES order range")
    need(abs(exact[("70", "1")][0] - 0.03819643) <= 1e-8 and abs(exact[("80", "1")][0] - 0.02893637) <= 1e-8, "TIES exact row")
    need("45 次" in doc and "49 次" in doc and ".038196" in doc, "TIES doc claims")
    return {"exact": exact, "target": targets, "checks": checks}


def validate_tails(root, ov=None):
    src = text(root, EV + "/tails.log", ov)
    doc = text(root, "discovery/TAILS.md", ov)
    info = {}
    for r in rows(src, "INFO"):
        need(len(r) == 12, "INFO width")
        w = r[0]
        n, eligible, one, known0, alltypes = ints(r, 1, 5, "INFO")
        brecall = float(r[6])
        prep = float(r[7])
        cpu, p50, p95, p99 = floats(r, 8, 4, "INFO")
        need(w in ("70", "80") and w not in info, "INFO window")
        need(n == {"70": 6299, "80": 6542}[w] and 0 < eligible <= n and 0 < one <= eligible, "INFO counts")
        need(0 <= known0 <= n and 0 <= alltypes <= n and 0 <= brecall <= 1 and prep > 0, "INFO metrics")
        need(cpu > 0 and 0 < p50 <= p95 <= p99, "INFO costs")
        info[w] = dict(n=n, eligible=eligible, one=one, known0=known0, alltypes=alltypes, brecall=brecall)
    need(info["70"]["eligible"] == 3274 and info["70"]["one"] == 1663 and info["70"]["known0"] == 10 and info["70"]["alltypes"] == 2079, "INFO 70 values")
    need(info["80"]["eligible"] == 3225 and info["80"]["one"] == 1629 and info["80"]["known0"] == 9 and info["80"]["alltypes"] == 2169, "INFO 80 values")
    # INFO `known == 0` counts users with no valid high-score genre; COLD PROFILE
    # empty vectors are a different construction (11/9) and are checked separately.
    cold = validate_cold(root, ov)
    need(cold["profile"] == {"70": 11, "80": 9}, "COLD empty profile counts")

    follows = {}
    for r in rows(src, "FOLLOW"):
        need(len(r) == 6, "FOLLOW width")
        w, label = r[0], r[1]
        nn, cens, mature, anytime = ints(r, 2, 4, "FOLLOW")
        need((w, label) not in follows, "FOLLOW duplicate")
        need(nn > 0 and 0 <= cens <= nn and 0 < mature <= nn and 0 <= anytime <= mature, "FOLLOW range")
        follows[(w, label)] = (nn, cens, mature, anytime)
    need(set(follows) == {(w, l) for w in ("70", "80") for l in ("C", "link1", "dyn")}, "FOLLOW coverage")
    need(follows[("70", "C")] == (381, 5, 227, 53) and follows[("80", "C")] == (491, 10, 252, 63), "FOLLOW C values")
    need(follows[("70", "link1")] == (582, 7, 392, 76) and follows[("80", "link1")] == (652, 10, 398, 73), "FOLLOW link1 values")
    need("53/227" in doc and "63/252" in doc and "76/392" in doc and "73/398" in doc, "TAILS follow claim")

    arms = {}
    for r in rows(src, "ARM"):
        need(len(r) == 25, "ARM width")
        w, name = r[0], r[1]
        vals = floats(r, 2, 15, "ARM")
        need(r[17] == "COVER" and r[20] == "TIME", "ARM embedded labels")
        cover, empty = floats(r, 18, 2, "ARM")
        tcost = floats(r, 21, 4, "ARM")
        need((w, name) not in arms, "ARM duplicate")
        for i in (0, 1, 2, 3, 4, 6, 7):
            need(0 <= vals[i] <= 1, "ARM rate range " + name)
        for i in (5, 8, 9, 10, 11, 12, 13, 14):
            need(vals[i] >= 0, "ARM count mean nonnegative " + name)
        need(vals[8] <= 5.0001 + 1e-9 and vals[9] <= 10 and vals[10] <= 10 and vals[13] <= vals[9] + 1e-9, "ARM per-user ranges " + name)
        need(0 <= cover <= info[w]["n"] and 0 <= empty <= info[w]["n"], "ARM cover/empty")
        need(tcost[0] > 0 and 0 < tcost[1] <= tcost[2] <= tcost[3], "ARM time order")
        arms[(w, name)] = (vals, cover, empty, tcost)
    arm_names = {"C", "link1", "link2", "link3", "link5", "dyn", "matched", "random", "diverse", "dm"}
    need(set(arms) == {(w, a) for w in ("70", "80") for a in arm_names}, "ARM coverage")

    counts = {}
    for r in rows(src, "COUNTS"):
        need(len(r) == 11, "COUNTS width")
        w, name = r[0], r[1]
        vals = floats(r, 2, 9, "COUNTS")
        need((w, name) not in counts, "COUNTS duplicate")
        vals_m = arms[(w, name)][0]
        for j, idx in enumerate((4, 5, 7, 8, 9, 10, 11, 12, 13)):
            need(abs(vals_m[idx] * info[w]["n"] - vals[j]) <= 0.05, "COUNTS vs ARM " + w + name)
        counts[(w, name)] = vals
    need(set(counts) == set(arms), "COUNTS coverage")
    for w in ("70", "80"):
        c = counts[(w, "C")]
        need(c[0] == {"70": 229.0, "80": 256.0}[w] and c[2] == 0 and c[3] == 0, "C baseline counts")
        l1 = counts[(w, "link1")]
        need(l1[2] == {"70": 3274.0, "80": 3225.0}[w] and l1[3] == l1[2], "link1 positions")
        need(l1[0] == {"70": 396.0, "80": 403.0}[w] and l1[4] == {"70": 235.0, "80": 208.0}[w], "link1 gains")
        need(l1[5] == {"70": 386.0, "80": 361.0}[w] and l1[6] == {"70": 56.0, "80": 34.0}[w], "link1 losses")
        need(l1[7] == {"70": 28.0, "80": 22.0}[w] and l1[8] == l1[4], "link1 first gain")
        for name in ("link2", "link3", "link5", "dyn", "matched", "random", "diverse", "dm"):
            base = counts[(w, name)]
            need(base[4] <= base[3] * 1.01, "new hits <= positions " + name)
            need(base[6] <= info[w]["n"] and base[7] <= info[w]["n"], "loss bounds " + name)

    # VS_C diffs and PAIRED gates.
    vsc = {}
    for r in rows(src, "VS_C"):
        need(len(r) == 8, "VS_C width")
        w, name = r[0], r[1]
        vals = floats(r, 2, 6, "VS_C")
        need((w, name) not in vsc, "VS_C duplicate")
        need(vals[1] <= vals[0] <= vals[2] and vals[4] <= vals[3] <= vals[5], "VS_C CI")
        need(name in arm_names - {"C"}, "VS_C arm")
        a, c = arms[(w, name)][0], arms[(w, "C")][0]
        need(abs(vals[0] - (a[0] - c[0])) <= 1e-7, "VS_C ndcg mean " + w + name)
        need(abs(vals[3] - (a[4] - c[4])) <= 1e-7, "VS_C discovery mean " + w + name)
        vsc[(w, name)] = vals
    need(set(vsc) == {(w, a) for w in ("70", "80") for a in arm_names - {"C"}}, "VS_C coverage")
    for w in ("70", "80"):
        need(vsc[(w, "link1")][1] >= -0.005 and vsc[(w, "link1")][4] > 0, "link1 primary gate")
        need(vsc[(w, "link1")][1] < 0 and vsc[(w, "link1")][3] > 0, "link1 NDCG drops but discovery rises")
    paired = {}
    for r in rows(src, "PAIRED"):
        need(len(r) == 13, "PAIRED width")
        w, a, ctrl = r[0], r[1], r[2]
        vals = floats(r, 3, 9, "PAIRED")
        gate = int(r[12])
        need((w, a) not in paired, "PAIRED duplicate")
        need(vals[1] <= vals[0] <= vals[2] and vals[4] <= vals[3] <= vals[5] and vals[7] <= vals[6] <= vals[8], "PAIRED CI")
        aa, cc = arms[(w, a)][0], arms[(w, ctrl)][0]
        need(abs(vals[0] - (aa[0] - cc[0])) <= 1e-7, "PAIRED ndcg mean " + w + a)
        need(abs(vals[3] - (aa[4] - cc[4])) <= 1e-7, "PAIRED discovery mean " + w + a)
        need(abs(vals[6] - (aa[6] - cc[6])) <= 1e-7, "PAIRED lowfreq mean " + w + a)
        quality_lo = vsc[(w, a)][1]
        want_gate = int(quality_lo >= -0.005 and vals[4] > 0)
        need(gate == want_gate, "PAIRED gate mismatch " + w + a)
        paired[(w, a)] = (vals, gate)
    need(set(paired) == {(w, a) for w in ("70", "80") for a in ("link1", "dyn")}, "PAIRED coverage")
    need(paired[("70", "link1")][1] == 1 and paired[("80", "link1")][1] == 1, "link1 checks")
    need(paired[("70", "dyn")][1] == 1 and paired[("80", "dyn")][1] == 0, "dyn checks")
    need(paired[("80", "dyn")][0][3] > 0 and paired[("80", "dyn")][0][4] < 0, "dyn t80 boundary")

    groups = {}
    group_names = {"short", "mid", "long", "eligible", "choice", "popular", "other", "tags_sparse", "tags_dense"}
    for r in rows(src, "GROUP"):
        need(len(r) == 9, "GROUP width")
        w, a, key = r[0], r[1], r[2]
        cnt, eligible = ints(r, 3, 2, "GROUP")
        vals = floats(r, 5, 4, "GROUP")
        need((w, a, key) not in groups, "GROUP duplicate")
        need(key in group_names and 0 <= eligible <= cnt <= info[w]["n"], "GROUP counts")
        need(0 <= vals[3] <= 1, "GROUP replacement rate")
        groups[(w, a, key)] = (cnt, eligible, vals)
    need(set(groups) == {(w, a, k) for w in ("70", "80") for a in ("link1", "dyn") for k in group_names}, "GROUP coverage")
    for w in ("70", "80"):
        for a in ("link1", "dyn"):
            n = info[w]["n"]
            need(sum(groups[(w, a, k)][0] for k in ("short", "mid", "long")) == n, "GROUP length partition")
            need(sum(groups[(w, a, k)][0] for k in ("popular", "other")) == n, "GROUP popularity partition")
            need(sum(groups[(w, a, k)][0] for k in ("tags_sparse", "tags_dense")) == n, "GROUP tag partition")
            need(groups[(w, a, "eligible")][0] == info[w]["eligible"], "GROUP eligible")
            need(groups[(w, a, "choice")][0] == info[w]["eligible"] - info[w]["one"], "GROUP choice")
    need("366.4 / 372" in doc and "+.470 个百分点" in doc and "+.474 个百分点" in doc, "TAILS head claim")
    return {"info": info, "arms": arms, "counts": counts, "vsc": vsc, "paired": paired, "groups": groups, "follows": follows}


def validate_attribution_dates(root, ov=None):
    src = text(root, EV + "/attribution.log", ov)
    dates = exactly(rows(text(root, EV + "/dates.log", ov), "ALIGNED"), 2, "ALIGNED")
    cold = validate_cold(root, ov)["cat"]
    aligned = {}
    for r in dates:
        need(len(r) == 2, "ALIGNED width")
        w, cnt = r[0], int(r[1])
        need(w in ("70", "80") and w not in aligned and cnt == cold[w][9], "ALIGNED != total positives")
        aligned[w] = cnt
    doc = text(root, "discovery/TAILS.md", ov)
    need("222,908 / 226,357" in doc, "dates aligned doc claim")

    opp = {}
    for r in rows(src, "OPPORTUNITY"):
        need(len(r) == 5, "OPPORTUNITY width")
        w = r[0]
        n, swaps, firstdiff, bucketdiff = ints(r, 1, 4, "OPPORTUNITY")
        need(w in ("70", "80") and w not in opp, "OPPORTUNITY window")
        need(n == {"70": 6299, "80": 6542}[w] and 0 <= swaps <= n and 0 <= firstdiff <= swaps and 0 <= bucketdiff <= swaps, "OPPORTUNITY range")
        opp[w] = (n, swaps, firstdiff, bucketdiff)
    need(opp["70"][1:] == (3274, 143, 200) and opp["80"][1:] == (3225, 214, 258), "OPPORTUNITY values")

    eff = {}
    for r in rows(src, "EFFECT"):
        need(len(r) == 11, "EFFECT width")
        w, name = r[0], r[1]
        net, lost, first = floats(r, 2, 3, "EFFECT")
        disc = floats(r, 5, 3, "EFFECT")
        ndcg = floats(r, 8, 3, "EFFECT")
        need((w, name) not in eff, "EFFECT duplicate")
        n = {"70": 6299, "80": 6542}[w]
        need(abs(net / n - disc[0]) <= 1e-7, "EFFECT net/mean")
        need(0 <= lost <= n and 0 <= first <= n and disc[1] <= disc[0] <= disc[2] and ndcg[1] <= ndcg[0] <= ndcg[2], "EFFECT CI/range")
        eff[(w, name)] = (net, lost, first, disc, ndcg)
    names = {"firstU", "firstLinked", "anyU", "anyLinked"}
    need(set(eff) == {(w, x) for w in ("70", "80") for x in names}, "EFFECT coverage")
    tails_counts = None
    # Link firstLinked net and loss counts to tails link1/C counts.
    tail_src = text(root, EV + "/tails.log", ov)
    counts_rows = {}
    for r in rows(tail_src, "COUNTS"):
        counts_rows[(r[0], r[1])] = floats(r, 2, 9, "COUNTS")
    for w in ("70", "80"):
        l1 = counts_rows[(w, "link1")]
        c = counts_rows[(w, "C")]
        need(abs(eff[(w, "firstLinked")][0] - (l1[0] - c[0])) <= 1e-9, "EFFECT firstLinked discovery net")
        need(eff[(w, "firstLinked")][1] <= c[0] and eff[(w, "firstLinked")][2] <= {"70": 6299, "80": 6542}[w], "EFFECT firstLinked counts")

    source = {}
    for r in rows(src, "SOURCE"):
        need(len(r) == 8, "SOURCE width")
        w, name = r[0], r[1]
        vals = floats(r, 2, 6, "SOURCE")
        need((w, name) not in source, "SOURCE duplicate")
        need(vals[1] <= vals[0] <= vals[2] and vals[4] <= vals[3] <= vals[5], "SOURCE CI")
        source[(w, name)] = vals
    need(set(source) == {(w, k) for w in ("70", "80") for k in ("total", "order", "filter", "first")}, "SOURCE coverage")
    for w in ("70", "80"):
        n = {"70": 6299, "80": 6542}[w]
        for j in (0, 3):
            need(abs(source[(w, "total")][j] - (source[(w, "filter")][j] + source[(w, "order")][j])) <= 1e-7, "SOURCE decomposition " + w)
        need(abs((eff[(w, "firstLinked")][0] - eff[(w, "anyU")][0]) / n - source[(w, "total")][0]) <= 1e-7, "SOURCE total vs EFFECT")
        need(abs((eff[(w, "firstLinked")][0] - eff[(w, "firstU")][0]) / n - source[(w, "first")][0]) <= 1e-7, "SOURCE first vs EFFECT")
        need(source[(w, "order")][0] / source[(w, "total")][0] > 0.9, "SOURCE ordering dominates")
        need(source[(w, "filter")][1] < 0 < source[(w, "filter")][2], "SOURCE filter discovery crosses zero")
        need(source[(w, "order")][1] > 0, "SOURCE order discovery lower positive")
    need(source[("80", "first")][3] < 0 < source[("80", "first")][5], "SOURCE first t80 ndcg crosses zero")
    need("+.4305 / +.4015" not in doc and "+.4305" in doc and "+.4015" in doc, "attribution table claim")
    return {"aligned": aligned, "opp": opp, "effect": eff, "source": source}


def validate_preview(root, ov=None):
    src = text(root, EV + "/preview.log", ov)
    doc = text(root, "discovery/PREVIEW.md", ov)
    opens = {}
    for r in rows(src, "OPEN"):
        need(len(r) == 4, "OPEN width")
        w, n, mode = r[0], int(r[1]), r[2]
        sec = float(r[3])
        need(w in ("70", "80") and w not in opens and n == {"70": 6299, "80": 6542}[w] and mode == "all" and sec > 0, "OPEN values")
        opens[w] = (n, mode, sec)
    need(set(opens) == {"70", "80"}, "OPEN coverage")
    val = {}
    for r in rows(src, "VALID"):
        need(len(r) == 4, "VALID width")
        w, n, changed, two = ints(r, 0, 4, "VALID")
        need(w in (70, 80) and w not in val and n == {70: 6299, 80: 6542}[w], "VALID window/n")
        need(0 <= two <= changed <= n, "VALID counts")
        val[w] = (n, changed, two)
    need(set(val) == {70, 80}, "VALID coverage")
    need(val[70] == (6299, 3274, 2571) and val[80] == (6542, 3225, 2461), "VALID values")
    ms = {}
    for r in rows(src, "MS"):
        need(len(r) == 6, "MS width")
        w, name = r[0], r[1]
        vals = floats(r, 2, 4, "MS")
        need((w, name) not in ms and name in ("request", "show1", "combined"), "MS duplicate/name")
        need(vals[0] > 0 and 0 < vals[1] <= vals[2] <= vals[3], "MS order")
        ms[(w, name)] = vals
    need(set(ms) == {(w, n) for w in ("70", "80") for n in ("request", "show1", "combined")}, "MS coverage")
    for w in ("70", "80"):
        need(ms[(w, "combined")][0] > ms[(w, "request")][0], "combined slower than request")
    need("5.125" in doc and "4.459" in doc and "5.488" in doc and "4.943" in doc, "PREVIEW MS table claim")
    return {"open": opens, "valid": val, "ms": ms}


def validate_drift(root, ov=None):
    src = text(root, EV + "/drift.log", ov)
    doc = text(root, "discovery/DRIFT.md", ov)
    need(len(rows(src, "POOL")) == 4, "drift POOL count")
    edit = [x for x in src.splitlines() if x.startswith("EDIT ")]
    need(len(edit) == 1 and re.match(r"^EDIT 1 changed_cols \[12, 13\] new_y 0 group_positives 4 group_rows 303$", edit[0].strip()) is not None, "drift EDIT")
    fits = {}
    fit_re = re.compile(r"^FIT60 (\S+) (\d+(?:\.\d+)?) (\d+(?:\.\d+)?) \[([^\]]+)\]$")
    for line in src.splitlines():
        m = fit_re.match(line.strip())
        if m:
            k, cpu, wall, bins = m.groups()
            need(k not in fits, "drift FIT duplicate")
            need(len([x for x in bins.split(",") if x.strip()]) == 14, "drift FIT bins")
            fits[k] = (float(cpu), float(wall))
    need(set(fits) == {"AA", "BB", "BA", "AB", "fullA", "fullB"}, "drift FIT keys")
    need(abs(sum(v[0] for v in fits.values()) - 147.705) <= 1e-6, "drift CPU total")
    need(abs(sum(v[1] for v in fits.values()) - 52.607) <= 1e-6, "drift wall total")
    need("147.705" in doc and "52.607" in doc, "DRIFT timing claim")

    arms = {}
    for r in rows(src, "ARM"):
        need(len(r) == 8, "drift ARM width")
        w, name = r[0], r[1]
        choice, discovery = ints(r, 2, 2, "drift ARM")
        ndcg, recall, brecall = floats(r, 4, 3, "drift ARM")
        cover = int(r[7])
        need((w, name) not in arms, "drift ARM duplicate")
        need(0 <= choice <= {"70": 6299, "80": 6542}[w] and 0 <= discovery <= choice, "drift ARM counts")
        need(0 <= ndcg <= 1 and 0 <= recall <= 1 and 0 <= brecall <= 1 and 0 <= cover <= {"70": 6299, "80": 6542}[w], "drift ARM metrics")
        arms[(w, name)] = (choice, discovery, ndcg, recall, brecall, cover)
    need(set(arms) == {(w, n) for w in ("70", "80") for n in ("AA", "BB", "BA", "AB", "fullA", "fullB")}, "drift ARM coverage")
    tails_src = text(root, EV + "/tails.log", ov)
    tails_arm = {}
    for r in rows(tails_src, "ARM"):
        tails_arm[(r[0], r[1])] = floats(r, 2, 15, "ARM")
    for w in ("70", "80"):
        aa = arms[(w, "AA")]
        l1 = tails_arm[(w, "link1")]
        need(abs(aa[2] - l1[0]) <= 1e-8 and abs(aa[3] - l1[1]) <= 1e-8 and aa[0] == int(round(l1[7] * {"70": 6299, "80": 6542}[w])), "drift AA != tails link1")

    drifts = {}
    pairs = {("AA", "BB"), ("AA", "BA"), ("AB", "BB"), ("fullA", "fullB"), ("AA", "fullA")}
    for r in rows(src, "DRIFT"):
        need(len(r) == 20, "drift DRIFT width")
        w, a, b = r[0], r[1], r[2]
        v = ints(r, 3, 14, "drift DRIFT")
        ci = floats(r, 17, 3, "drift DRIFT")
        need((w, a, b) not in drifts, "drift DRIFT duplicate")
        base, preview, only_preview, only_base, changed, switches, same_order, same_set, by_rank, by_display, loss_disc, gain_disc, lost_all, first_gain = v
        n = {"70": 6299, "80": 6542}[w]
        need(0 <= base <= n and 0 <= preview <= n, "drift sets bounds")
        need(preview == base + only_preview - only_base, "drift set inclusion-exclusion")
        need(0 <= only_preview <= n and 0 <= only_base <= base, "drift exclusive counts")
        need(0 <= changed <= n and switches <= changed and same_order <= changed and same_set <= changed, "drift changed bounds")
        need(by_rank <= n and by_display <= n, "drift cross bounds")
        need(0 <= loss_disc <= n and 0 <= gain_disc <= n and 0 <= lost_all <= n and 0 <= first_gain <= n, "drift hit bounds")
        need(ci[1] <= ci[0] <= ci[2], "drift NDCG CI")
        drifts[(w, a, b)] = (v, ci)
    need(set(drifts) == {(w, a, b) for w in ("70", "80") for a, b in pairs}, "drift DRIFT coverage")
    need(drifts[("70", "AA", "BB")][0][0] == 2809 and drifts[("80", "AA", "BB")][0][0] == 2693, "drift AA BB base")
    need(drifts[("70", "AA", "BB")][0][1] == 3090 and drifts[("80", "AA", "BB")][0][1] == 3008, "drift AA BB preview")
    need(drifts[("70", "AA", "BB")][0][2] == 302 and drifts[("80", "AA", "BB")][0][2] == 336, "drift AA BB only preview")
    need(drifts[("70", "AA", "BB")][0][3] == 21 and drifts[("80", "AA", "BB")][0][3] == 21, "drift AA BB only base")
    need(drifts[("70", "AA", "BB")][0][6] == 20 and drifts[("80", "AA", "BB")][0][6] == 37, "drift same-order suggestion count")
    need(drifts[("70", "AA", "BB")][0][7] == 203 and drifts[("80", "AA", "BB")][0][7] == 247, "drift same-set suggestion count")
    for w in ("70", "80"):
        need(drifts[(w, "AA", "BB")][1][1] < 0 < drifts[(w, "AA", "BB")][1][2], "AA->BB CI crosses zero")
        need(drifts[(w, "AA", "BA")][0] == [0] * 14 and drifts[(w, "fullA", "fullB")][0] == [0] * 14, "drift zero invariants")
        need(drifts[(w, "AA", "fullA")][1][1] < 0 < drifts[(w, "AA", "fullA")][1][2], "AA->full CI crosses zero")
    # Cross-check with mechanism labels.
    mech = text(root, "stability/evidence/mechanism/trees.log", ov)
    change = {}
    for r in rows(mech, "CHANGE"):
        if r[0] == "70" or r[0] == "80":
            change[(r[0], r[1], r[2], r[3])] = int(r[5])
    for w in ("70", "80"):
        need(drifts[(w, "AA", "BB")][0][0] == change[(w, "AA", "BB", "C")], "drift base != mechanism C swap")
        need(drifts[(w, "AB", "BB")][0][0] == change[(w, "AB", "BB", "C")], "drift AB BB base != mechanism")
    need("20 / 37" in doc and "2809 + 302 − 21 = 3090" in doc and "2693 + 336 − 21 = 3008" in doc, "DRIFT doc invariant claim")
    return {"arms": arms, "drifts": drifts, "fits": fits}


def validate_source_guards(root, ov=None):
    content = text(root, "discovery/content.py", ov)
    cold = text(root, "discovery/cold.py", ov)
    early = text(root, "discovery/early.py", ov)
    tie = text(root, "discovery/tie_control.py", ov)
    tail = text(root, "discovery/tail_policy.py", ov)
    tails = text(root, "discovery/tails.py", ov)
    attr = text(root, "discovery/attribution.py", ov)
    dates = text(root, "discovery/dates.py", ov)
    preview = text(root, "discovery/preview.py", ov)
    checkp = text(root, "discovery/check_preview.py", ov)
    drift = text(root, "discovery/drift.py", ov)
    ev = text(root, "discovery/evaluation.py", ov)
    prepare = text(root, "research/prepare.py", ov)

    for token in (
        "CUT = {70: 1476381981, 80: 1538547585}",
        "END = {70: 1538547585, 80: 1604590052}",
        "SEEDS = (7, 23, 79, 191, 503)",
        'MISSING = "(no genres listed)"',
        "freq * 20 <= len(codes)",
    ):
        need(token in content, "content guard missing: " + token)
    need('if table.movieId.duplicated().any() or (table.movieId <= 0).any():' in content, "catalogue id validation")
    need("if len(self.names) > 31:" in content, "genre dictionary bound")
    need('if type(mid) is not int or mid <= 0 or mid > 2147483647 or mid in self.ids:' in content, "append id validation")
    need("if not isinstance(genres, (tuple, list)) or any(" in content, "append metadata validation")
    # append must validate before touching ids/vec/ties.
    app = re.search(r"def append\(self, mid, genres\):(.*?)\n    def rank", content, re.S)
    need(app is not None and app.group(1).index("raise ValueError") < app.group(1).index("ids = np.append"), "append validate-before-mutate")

    for token in (
        "if d.t.max() >= CUT[w]:",
        'raise ValueError("history beyond cutoff")',
        "cold = first >= CUT[w] - 90 * 86400",
        "weights = np.bincount(d.m, weights=d.r >= 4, minlength=len(d.ids))",
        "prior = weights[~cold] @ vec[~cold]",
        "mask = (d.r[a:b] >= 4) & ~cold[seen]",
        "truth = np.asarray(d.y[:, index.ids].sum(1)).ravel()",
    ):
        need(token in cold, "cold guard missing: " + token)
    # The scoring profile must not receive future labels.
    pf = re.search(r"def profile\(d, cold, vec, i\):(.*?)\n\ndef run", cold, re.S)
    need(pf is not None and "d.y" not in pf.group(1) and "truth" not in pf.group(1), "profile leaks labels")
    # prepare builds ids only from past ratings (so first=CUT never marks unseen as cold).
    need("ids = np.unique(m[past])" in prepare, "prepare ids from past")
    need("past = t < cut" in prepare, "prepare past cut")

    for token in (
        "cohort = cold & (when <= CUT[w] - 28 * 86400)",
        "age = d.t[mask].astype(\"i8\") - when[col]",
        "age < k * 86400",
        "scores = counts[k] if k else np.zeros(len(index.ids))",
        "scores = scores + 0.5 * (index.vec @ (u if u.any() else index.prior))",
    ):
        need(token in early, "early guard missing: " + token)

    for token in (
        "def expected(y, scores, positives):",
        "np.unique(-scores, return_inverse=True, return_counts=True)",
        "ends.clip(max=10)",
        "hits / size",
        "REPS = 50",
        "def shortlist(volume, seen, width=10):",
        "np.partition(volume[available], -width)[-width]",
        "return available[volume[available] >= threshold]",
    ):
        need(token in tie, "tie guard missing: " + token)

    for token in (
        "u = extras[(code[extras] & outside) != 0]",
        "linked = u[(code[u] & inside) != 0]",
        "if profile.n >= 5 and not (code[original] & outside).any():",
        "seats = 2 if profile.n >= 20 and profile.known.bit_count() >= 5 else 1",
        "k = min(limit, len(pool.linked), len(pool.original))",
        "available = pool.unfamiliar",
        "mid = rng.choice(same)",
        "available = available[available != mid]",
        "return np.concatenate((pool.original[:-k], picked))",
        "options = candidates[code[candidates] != 0]",
    ):
        need(token in tail, "tail guard missing: " + token)
    # Missing-type diverse fallback edge: no fallback in choose.
    need("if len(picked) != k:" in tail and 'raise AssertionError("inconsistent seat count")' in tail, "diverse quota assertion")
    need("for band in bucket[anchors]:" in tail, "matched bucket loop")

    for token in (
        "MISSING",
    ):
        pass
    need("bucket[d.ids] = np.floor(np.log2(count)).astype(\"i4\")" in tails, "tails bucket guard")
    need("bucket[d.ids] = np.floor(np.log2(bincount(d.m))).astype(int)" in attr or "bucket[d.ids] = np.floor(np.log2(bincount(d.m))).astype(int)" in attr.replace("np.bincount", "bincount"), "attribution bucket guard")
    need("day + 30 >= ({70: 1538547585, 80: 1604590052}[w] // 86400)" in tails, "follow maturity guard")
    need("days = dated[sl]" in tails and "days > day" in tails and "days <= day + 30" in tails, "follow date guards")
    need("ALIGNED" in dates and "t[idx] // 86400" in dates and "np.save(Path(\"work/dispatch\") / f\"days{w}.npy\", days)" in dates, "dates day extraction")
    need('"""Derive private day stamps for the two evaluation windows only. No input to policies."""' in dates, "dates no-policy docstring")
    need("from dates" not in tails and "import dates" not in tails, "tails must not import dates")
    need("if not len(pool.linked) or not len(pool.original):" in attr, "attribution guard")
    need("np.testing.assert_allclose(" in attr and "effects[:, 1] - effects[:, 2]" in attr, "attribution decomposition guard")

    need('MOVIES = "b37ca1abc7798de741138ed252b62f69f7e37c84b8a8fab1b82d409b4c6c5cc2"' in preview, "preview catalogue pin")
    need("b37ca1abc7798de741138ed252b62f69f7e37c84b8a8fab1b82d409b4c6c5cc2" in prepare, "prepare catalogue pin")
    need('if digest(path / "movies.csv") != MOVIES:' in preview and 'raise ValueError("catalogue mismatch")' in preview, "preview catalogue check")
    need("if type(limit) is not int or limit not in (0, 1, 2):" in preview, "preview seat limit")
    need("if any(type(i) is not int or not 0 < i <= 2147483647 for i in values):" in preview, "preview hidden validation")
    need("c = tuple(x for x in self._result.c if x not in blocked)" in preview and "b = tuple(x for x in self._result.b if x not in blocked)" in preview, "preview hidden both lists")
    need("return explore(c, b, p, self._cat, limit)" in preview, "preview explore reuse")
    need("self._result" in preview and "persist" not in preview.lower().replace("does not persist", ""), "preview no persistence")
    need("Worker(open_index(window, edition), \"all\")" in preview, "preview all mode worker")
    need("genres = {mid: set(cat.decode(int(cat.code[mid]))) for mid in d.ids}" in checkp, "check_preview independent oracle")
    need("choices = [" in checkp and "genres[x] & past and genres[x] - past" in checkp, "check_preview set choice oracle")
    need("assert got == orig[: len(orig) - k] + tuple(choices[:k])" in checkp, "check_preview prefix oracle")
    need("hidden, notes = view.show(2, block)" in checkp and "assert view.show() == (orig, [])" in checkp, "check_preview hide/revoke")
    need('patch("common.Data.__init__", side_effect=AssertionError("unexpected labels"))' in checkp, "check_preview blocks Data")
    for token in (
        "def set_delta(a, b):",
        "return np.any(np.sort(a) != np.sort(b), axis=1)",
        "changed = p != pp",
        "stable_order = (c == cc).all(1)",
        "int((changed & stable_order).sum())",
        "int((changed & ~base).sum())",
    ):
        need(token in drift, "drift guard missing: " + token)
    for token in (
        "def ci(x):",
        "np.random.default_rng(816)",
        "for _ in range(40)",
        "size=(50, len(x))",
        "def costs(seq):",
        "np.round([a[:, 0].mean(), *np.percentile(a[:, 1], [50, 95, 99])], 6)",
    ):
        need(token in ev, "evaluation guard missing: " + token)
    # Test suite declarations total 28 in README.
    total = 0
    for rel in ("discovery/test_cold.py", "discovery/test_evidence.py", "discovery/test_preview.py",
                "discovery/test_tail.py", "discovery/test_ties.py"):
        total += len(re.findall(r"^    def test_", text(root, rel, ov), re.M))
    need(total == 28, "discovery test definition count")
    readme = text(root, "discovery/README.md", ov)
    need("28 项探索测试" in readme and "180 项稳定性回归" in readme and "15 项仓库流程测试" in readme, "README test counts")
    return {"test_defs": total}


def validate_all(root=ROOT, overrides=None):
    out = {}
    out["cold"] = validate_cold(root, overrides)
    out["early"] = validate_early(root, overrides)
    out["ties"] = validate_ties(root, overrides)
    out["tails"] = validate_tails(root, overrides)
    out["attribution"] = validate_attribution_dates(root, overrides)
    out["preview"] = validate_preview(root, overrides)
    out["drift"] = validate_drift(root, overrides)
    out["guards"] = validate_source_guards(root, overrides)
    return out


def main():
    root = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT
    res = validate_all(root)
    print("OK discovery audit:", len(res["tails"]["arms"]), "arms", len(res["drift"]["drifts"]), "drifts",
          len(res["attribution"]["effect"]), "effects", res["guards"]["test_defs"], "test definitions")
    print("cold catalog:", res["cold"]["cat"]["70"][:9], res["cold"]["cat"]["80"][:9])


if __name__ == "__main__":
    main()
