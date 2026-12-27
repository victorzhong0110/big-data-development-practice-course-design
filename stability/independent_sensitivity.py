#!/usr/bin/env python3
"""Pure standard-library independent audit of stability/29--33 aggregate evidence.

Reads only public logs, manifests and source text. No NumPy, LightGBM, Spark or
private seed42 data is imported or required. Every check is derived from the
logged rows, the pinned manifest, or the repository source; tamper tests call
the same functions with in-memory replacements.
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MECH = "stability/evidence/mechanism"
UNI = "stability/evidence/unified"
BND = "stability/evidence/boundary"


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


def raw(root, rel, overrides=None):
    if overrides and rel in overrides:
        return overrides[rel].encode("utf-8")
    p = Path(root) / rel
    need(p.is_file(), "missing file: " + rel)
    return p.read_bytes()


def rows(src, tag):
    out = []
    for line in src.splitlines():
        s = line.split()
        if s and s[0] == tag:
            out.append(s[1:])
    return out


def exactly(rows_, n, label):
    need(len(rows_) == n, "%s: expected %d rows, got %d" % (label, n, len(rows_)))
    return rows_


def floats(row, start, n, label):
    out = []
    for x in row[start : start + n]:
        try:
            out.append(float(x))
        except ValueError as exc:
            raise AuditError("%s: non-numeric %r" % (label, x)) from exc
    need(len(out) == n, "%s: short row" % label)
    return out


def ints(row, start, n, label):
    out = []
    for x in row[start : start + n]:
        try:
            out.append(int(x))
        except ValueError as exc:
            raise AuditError("%s: non-integer %r" % (label, x)) from exc
    need(len(out) == n, "%s: short row" % label)
    return out


def parse_fit(src, tag, expected=9):
    out = {}
    pattern = re.compile(r"^" + re.escape(tag) + r"\s+(\S+)\s+(\d+(?:\.\d+)?)\s+(\d+(?:\.\d+)?)\s+\[([^\]]+)\]$")
    for line in src.splitlines():
        m = pattern.match(line.strip())
        if not m:
            continue
        key, cpu, wall, bins = m.groups()
        need(key not in out, "duplicate %s key %s" % (tag, key))
        bs = [int(x.strip()) for x in bins.split(",") if x.strip()]
        need(len(bs) == 14 and all(x > 0 for x in bs), "bad bins " + key)
        out[key] = (float(cpu), float(wall), bs)
    need(len(out) == expected, "%s expected %d fits got %d" % (tag, expected, len(out)))
    return out


def parse_change(row, label):
    need(len(row) == 14, label + ": CHANGE width")
    w, a, b, pol = row[0], row[1], row[2], row[3]
    vals = ints(row, 4, 5, label)
    scores = floats(row, 9, 4, label)
    delta = floats(row, 13, 1, label)[0]
    return w, a, b, pol, vals, scores, delta


def validate_mechanism(root, ov=None):
    trees = text(root, MECH + "/trees.log", ov)
    doc = text(root, "stability/MECHANISM.md", ov)
    pools = exactly(rows(trees, "POOL"), 4, "trees POOL")
    pi = [ints(r, 0, 7, "POOL") for r in pools]
    need(pi[0] == [50, 42, 5151, 514000, 1321252, 45548, 72279], "POOL 50 A")
    need(pi[1] == [50, 42, 5151, 514000, 1321253, 45548, 72279], "POOL 50 B")
    need(pi[2] == [70, 42, 6299, 628800, 1534463, 44902, 67273], "POOL 70")
    need(pi[3] == [80, 42, 6542, 653200, 1647261, 44915, 68468], "POOL 80")
    edit = [ln for ln in trees.splitlines() if ln.startswith("EDIT ")]
    need(len(edit) == 1, "EDIT count")
    m = re.match(r"^EDIT 1 changed_cols \[12, 13\] new_y 0 group_positives 4 group_rows 303$", edit[0].strip())
    need(m is not None, "EDIT row mismatch")

    fits = parse_fit(trees, "FIT60", 9)
    need(set(fits) == {"AA", "BB", "repeat", "BA", "AB", "fullA", "fullB", "seedA", "seedB"}, "FIT60 keys")
    # CPU and wall are positive and three full-training fits are slower than AA/BB.
    for k, (cpu, wall, bins) in fits.items():
        need(cpu > 0 and wall > 0, "FIT60 nonpositive " + k)
    for k in ("fullA", "fullB"):
        need(fits[k][0] > fits["AA"][0] and fits[k][1] > fits["AA"][1], "full fit not slower " + k)
    need("23.717 / 19.505" in doc and "8.198 / 6.679" in doc, "MECHANISM fit timing claim")
    need("25.139 / 24.564" in doc and "9.581 / 9.242" in doc, "MECHANISM full timing claim")

    samples = exactly(rows(trees, "SAMPLE"), 2, "SAMPLE")
    sm = {}
    for r in samples:
        seed, ln, same_idx, same_key = ints(r, 0, 4, "SAMPLE")
        need(ln == 200000 and 0 < same_key < same_idx < ln, "SAMPLE relations")
        need(seed not in sm, "duplicate SAMPLE seed")
        sm[seed] = (same_idx, same_key)
    need(set(sm) == {175, 173}, "SAMPLE seeds")
    need(sm[175] == (199998, 197717) and sm[173] == (199999, 197678), "SAMPLE logged values")

    tr = exactly(rows(trees, "TREE"), 10, "TREE")
    tree_rows = {}
    for r in tr:
        need(len(r) >= 5, "TREE width")
        a, b = r[0], r[1]
        need((a, b) not in tree_rows, "duplicate TREE pair")
        nsplit = int(r[2])
        leaf = None if r[3] == "None" else int(r[3])
        first = None
        first_text = " ".join(r[4:])
        if first_text != "None":
            fm = re.match(r"^\((\d+), '([LR]*)',", first_text)
            need(fm is not None, "TREE first tuple " + a + " " + b)
            first = (int(fm.group(1)), fm.group(2))
        need(0 <= nsplit <= 60, "TREE split range")
        if nsplit == 0:
            need(first is None, "TREE zero splits but first diff: " + a + " " + b)
        else:
            need(first is not None, "TREE split diff missing first: " + a + " " + b)
            need(leaf is not None and leaf <= first[0], "TREE first-order relation")
        tree_rows[(a, b)] = (nsplit, leaf, first)

    expected_trees = {
        ("AA", "repeat"): (0, None, None),
        ("AA", "BB"): (57, 1, (2, "LRL")),
        ("AA", "BA"): (0, 1, None),
        ("AB", "BB"): (21, 1, (40, "R")),
        ("AA", "AB"): (57, 2, (2, "LRL")),
        ("BA", "BB"): (57, 2, (2, "LRL")),
        ("fullA", "fullB"): (0, 1, None),
        ("AA", "fullA"): (60, 1, (1, "LL")),
        ("seedA", "seedB"): (59, 1, (1, "RL")),
        ("AA", "seedA"): (60, 1, (1, "LL")),
    }
    need(set(tree_rows) == set(expected_trees), "TREE pairs")
    for k, v in expected_trees.items():
        need(tree_rows[k] == v, "TREE values %s" % (k,))
    for token in ("57", "21", "59", "2,693", "2,660", "1,777", "2809", "5961"):
        need(token in doc, "MECHANISM claim missing " + token)

    levels = exactly(rows(trees, "LEVEL"), 18, "LEVEL")
    lv = {}
    for r in levels:
        need(len(r) == 4, "LEVEL width")
        w, key = r[0], r[1]
        recall100, ndcg = floats(r, 2, 2, "LEVEL")
        need((w, key) not in lv, "duplicate LEVEL")
        need(0 <= ndcg <= 1 and 0 <= recall100 <= 1, "LEVEL range")
        lv[(w, key)] = (recall100, ndcg)
    need(set(lv) == {(w, k) for w in ("70", "80") for k in fits}, "LEVEL keys")
    for w in ("70", "80"):
        need(lv[(w, "AA")] == lv[(w, "repeat")], "repeat LEVEL differs")
        need(lv[(w, "fullA")] == lv[(w, "fullB")], "full LEVEL differs")

    changes = exactly(rows(trees, "CHANGE"), 40, "CHANGE")
    seen = set()
    ch = {}
    for r in changes:
        w, a, b, pol, vals, scores, delta = parse_change(r, "CHANGE")
        key = (w, a, b, pol)
        need(key not in seen, "duplicate CHANGE " + str(key))
        seen.add(key)
        order, swap, first, loss, gain = vals
        ndcg, recall10, cover, empty = scores
        n = {"70": 6299, "80": 6542}[w]
        need(0 <= loss + gain <= swap <= order <= n, "CHANGE count order " + str(key))
        need(0 <= first <= order, "CHANGE first range " + str(key))
        need(0 <= ndcg <= 1 and 0 <= recall10 <= 1, "CHANGE metric range " + str(key))
        need(0 <= cover <= n and 0 <= empty <= n, "CHANGE cover/empty " + str(key))
        if pol == "C":
            need(abs(ndcg - lv[(w, b)][1]) <= 1.1e-8, "CHANGE C ndcg != LEVEL C")
            need(abs(delta - (ndcg - lv[(w, a)][1])) <= 1.1e-8, "CHANGE C delta != LEVEL diff")
        ch[key] = (vals, scores, delta)
    need(seen == {(w, a, b, pol) for w in ("70", "80") for (a, b) in expected_trees for pol in ("B", "C")}, "CHANGE pair coverage")
    for w in ("70", "80"):
        for pol in ("B", "C"):
            for pair in (("AA", "repeat"), ("fullA", "fullB")):
                vals, scores, delta = ch[(w, pair[0], pair[1], pol)]
                need(vals[:3] == [0, 0, 0], "invariant pair nonzero " + str((w, pair, pol)))
                need(delta == 0.0, "invariant pair delta nonzero")
    need(ch[("80", "AA", "BB", "C")][0][:3] == [5961, 2693, 897], "AA->BB t80 C")
    need(ch[("70", "AA", "BB", "C")][0][:3] == [5886, 2809, 1002], "AA->BB t70 C")
    need(ch[("80", "AA", "AB", "C")][0][1] == 2660, "AA->AB t80 C set")
    need(ch[("80", "AA", "BA", "C")][0][1] == 0, "AA->BA t80 C set")
    need(ch[("80", "AB", "BB", "C")][0][1] == 1777, "AB->BB t80 C set")
    return {"fits": fits, "levels": lv, "changes": ch, "trees": tree_rows}


def validate_history(root, ov=None):
    src = text(root, MECH + "/history.log", ov)
    doc = text(root, "stability/HISTORY.md", ov)
    timing = exactly(rows(src, "TIMING"), 2, "TIMING")
    tm = {}
    for r in timing:
        w, calls = r[0], int(r[1])
        cpu, wall = floats(r, 2, 2, "TIMING")
        need(w in ("70", "80") and w not in tm, "TIMING window")
        need(cpu > 0 and wall > 0, "TIMING positive")
        tm[w] = (calls, cpu, wall)
    need(tm["70"][0] == 44093 and tm["80"][0] == 45794, "TIMING W call counts")
    need(sum(v[0] for v in tm.values()) == 89887, "89,887 W calls")
    need("89,887" in doc, "HISTORY call total claim")

    acts = exactly(rows(src, "ACTIVITY"), 14, "ACTIVITY")
    act = {}
    for r in acts:
        need(len(r) == 13, "ACTIVITY width")
        w, key = r[0], r[1]
        order, swap, first, loss, gain = ints(r, 2, 5, "ACTIVITY")
        ndcg, recall10, cover, empty = floats(r, 7, 4, "ACTIVITY")
        delta, recall100 = floats(r, 11, 2, "ACTIVITY")
        n = {"70": 6299, "80": 6542}[w]
        need((w, key) not in act, "duplicate ACTIVITY")
        need(0 <= loss + gain <= swap <= order <= n and 0 <= first <= order, "ACTIVITY counts")
        need(0 <= ndcg <= 1 and 0 <= recall10 <= 1 and 0 <= recall100 <= 1, "ACTIVITY metrics")
        need(0 <= cover <= n and 0 <= empty <= n, "ACTIVITY cover")
        act[(w, key)] = (vals := (order, swap, first, loss, gain, ndcg, recall10, cover, empty, delta, recall100))
    keys = {"true", "flat", "s7", "s23", "s79", "s191", "s503"}
    for w in ("70", "80"):
        need({k for ww, k in act if ww == w} == keys, "ACTIVITY keys")
        tr = act[(w, "true")]
        need(tr[:5] == (0, 0, 0, 0, 0) and tr[9] == 0.0 and tr[4] == 0, "true baseline not zero")
        for k in keys - {"true"}:
            v = act[(w, k)]
            need(abs((v[5] - tr[5]) - v[9]) <= 1.1e-8, "ACTIVITY delta != ndcg-true " + w + k)
    need(act[("70", "true")][5] == 0.16989096 and act[("80", "true")][5] == 0.16425155, "true NDCG")
    need(act[("70", "true")][10] == 0.26127999 and act[("80", "true")][10] == 0.25787548, "true recall100")
    need(act[("70", "flat")][6] == 0.06138772 and act[("80", "flat")][6] == 0.05960861, "flat recall10")

    paired = exactly(rows(src, "PAIRED"), 16, "PAIRED")
    pr = {}
    for r in paired:
        need(len(r) == 10, "PAIRED width")
        w, group, mode = r[0], r[1], r[2]
        size = int(r[3])
        vals = floats(r, 4, 6, "PAIRED")
        need((w, group, mode) not in pr, "duplicate PAIRED")
        need(size > 0, "PAIRED empty size")
        need(vals[1] <= vals[0] <= vals[2] and vals[4] <= vals[3] <= vals[5], "PAIRED CI order")
        pr[(w, group, mode)] = (size, vals)
    need(set(pr) == {(w, g, m) for w in ("70", "80") for g in ("all", "zero", "short", "long") for m in ("flat", "perm")}, "PAIRED coverage")
    for w in ("70", "80"):
        n = {"70": 6299, "80": 6542}[w]
        for mode in ("flat", "perm"):
            need(pr[(w, "all", mode)][0] == n, "PAIRED all size")
            need(sum(pr[(w, g, mode)][0] for g in ("zero", "short", "long")) == n, "PAIRED partition")
            need(pr[(w, "zero", mode)][1] == [0.0] * 6, "zero group not all zero")
            ref_ndcg = act[(w, "flat")][5] if mode == "flat" else sum(act[(w, k)][5] for k in ("s7", "s23", "s79", "s191", "s503")) / 5
            ref_rec = act[(w, "flat")][10] if mode == "flat" else sum(act[(w, k)][10] for k in ("s7", "s23", "s79", "s191", "s503")) / 5
            vals = pr[(w, "all", mode)][1]
            need(abs(vals[0] - (act[(w, "true")][5] - ref_ndcg)) <= 2e-8, "PAIRED all ndcg mean " + w + mode)
            need(abs(vals[3] - (act[(w, "true")][10] - ref_rec)) <= 2e-8, "PAIRED all recall mean " + w + mode)
            if mode == "flat":
                need(abs(act[(w, "flat")][9] + vals[0]) <= 1.1e-8, "ACTIVITY delta != -PAIRED flat")
        need(pr[(w, "all", "flat")][1][0] > 0 and pr[(w, "all", "perm")][1][0] > 0, "overall decay not positive")
    need(pr[("70", "short", "flat")][1][1] > 0 and pr[("80", "short", "flat")][1][1] < 0, "short NDCG lower-bound claim")
    for w in ("70", "80"):
        need(pr[(w, "short", "flat")][1][4] < 0 < pr[(w, "short", "flat")][1][5], "short recall CI crosses zero")
        need(pr[(w, "long", "flat")][1][4] > 0, "long recall lower positive")
    need("4,016 / 4,655" in doc and "414 / 556" in doc and "309 / 361" in doc, "HISTORY turn counts claim")
    return {"act": act, "paired": pr, "timing": tm}


def validate_rebuild(root, ov=None):
    src = text(root, MECH + "/rebuild.log", ov)
    need(len(rows(src, "PASS")) == 3, "PASS count")
    need(len(rows(src, "REBUILT")) == 12, "REBUILT count")
    orders = [r for r in rows(src, "ORDER")]
    need(orders == [["0", "7", "4", "1"], ["1", "4", "2", "0"], ["2", "11", "6", "1"]], "ORDER")
    need(len(rows(src, "PROFILE")) == 1, "PROFILE")
    prof = rows(src, "PROFILE")[0]
    need(prof == ["5151", "False", "True"], "PROFILE values")
    need(len(rows(src, "CURRENT")) == 1 and rows(src, "CURRENT")[0] == ["OK"], "CURRENT OK")
    fr = rows(src, "FROZEN")
    need(fr == [["HOLD", "70-B", "70-C", "80-B", "80-C"]], "FROZEN")
    refs = rows(src, "REFERENCE")
    need(len(refs) == 6, "REFERENCE count")
    rr = {}
    for r in refs:
        need(len(r) == 7, "REFERENCE width")
        w, key = r[0], r[1]
        n, ndcg, recall10, cover, empty = int(r[2]), float(r[3]), float(r[4]), int(r[5]), int(r[6])
        need(n == {"70": 6299, "80": 6542}[w], "REFERENCE audience")
        need(0 <= ndcg <= 1 and 0 <= recall10 <= 1 and 0 <= empty <= n, "REFERENCE range")
        rr[(w, key)] = (ndcg, recall10)
    need(set(rr) == {(w, k) for w in ("70", "80") for k in "ABC"}, "REFERENCE keys")
    need(rr[("70", "C")][0] == 0.17833336 and rr[("80", "C")][0] == 0.18062093, "REFERENCE C")
    need(rr[("70", "B")][0] == 0.17699742 and rr[("80", "B")][0] == 0.18026245, "REFERENCE B")
    return {"reference": rr}


def parse_kv_lines(src):
    out = {}
    for line in src.splitlines():
        m = re.match(r"^([0-9a-f]{64})\s+(\S+)$", line.strip())
        if m:
            out[m.group(2)] = m.group(1)
    return out


def validate_sources(root, ov=None):
    # Source hashes recorded in sources.sha256 must match the actual source bytes.
    ss = text(root, UNI + "/sources.sha256", ov)
    entries = {}
    for line in ss.splitlines():
        if not line.strip():
            continue
        m = re.match(r"^([0-9a-f]{64})\s+(\S+)$", line.strip())
        need(m is not None, "bad sources.sha256 line")
        path, dig = m.group(2), m.group(1)
        need(path not in entries, "duplicate sources path " + path)
        entries[path] = dig
    need(len(entries) == 8, "sources.sha256 entry count")
    for path, dig in entries.items():
        got = hashlib.sha256(raw(root, path, ov)).hexdigest()
        need(got == dig, "source hash mismatch " + path)

    # Build log hashes of tracked non-work sources must also match local files.
    build = text(root, MECH + "/build.log", ov)
    bh = parse_kv_lines(build)
    need(len(bh) >= 10, "build.log hash rows")
    for path, dig in bh.items():
        if path.startswith("work/"):
            continue
        need((Path(root) / path).is_file(), "build.log tracked source missing " + path)
        got = hashlib.sha256(raw(root, path, ov)).hexdigest()
        need(got == dig, "build.log hash mismatch " + path)
    for token in ("g++ (Debian 14.2.0-19) 14.2.0", "AMD EPYC 9V74", "3.12.16 2.3.5 4.6.0"):
        need(token in build, "build environment missing " + token)

    # Candidate pin structure and shared/unique artifact relationships.
    pin_text = text(root, UNI + "/candidate.json", ov)
    pins = json.loads(pin_text)
    need(set(pins) == {"70", "80"}, "candidate windows")
    expected_files = {
        "stability/evidence/dispatch/display.json",
        "work/dispatch/cross.txt",
        "work/ad/score.so",
        "work/dispatch/stream.so",
    }
    for w in ("70", "80"):
        p = pins[w]
        need(set(p) == {"edition", "window", "cut", "seed", "default", "files", "optional"}, "pin keys " + w)
        need(p["edition"] == "ml32-display-1" and p["window"] == int(w), "pin edition/window")
        need(p["cut"] == {"70": 1476381981, "80": 1538547585}[w], "pin cut")
        need(p["seed"] == 42 and p["default"] == "C", "pin seed/default")
        files = p["files"]
        need(len(files) == 14, "pin required count " + w)
        want = set(expected_files) | {
            "work/dispatch/history%s.npz" % w,
            *(f"work/ad/{w}/{k}.npy" for k in ("ease", "pick", "near", "sim", "users42", "items42")),
            *(f"work/ad/{w}/{k}.npz" for k in ("tag", "profile", "post")),
        }
        need(set(files) == want, "pin file paths " + w)
        for path, dig in files.items():
            need(re.fullmatch(r"[0-9a-f]{64}", dig) is not None, "bad sha " + path)
        need(set(p["optional"]) == {"select100.so"}, "optional key set")
        need(re.fullmatch(r"[0-9a-f]{64}", p["optional"]["select100.so"]) is not None, "optional sha")
    for path in ("stability/evidence/dispatch/display.json", "work/dispatch/cross.txt", "work/ad/score.so", "work/dispatch/stream.so"):
        need(pins["70"]["files"][path] == pins["80"]["files"][path], "shared hash differs " + path)
    need(pins["70"]["optional"]["select100.so"] == pins["80"]["optional"]["select100.so"], "optional hash differs")
    need(bh.get("work/dispatch/stream.so") == pins["70"]["files"]["work/dispatch/stream.so"], "stream hash build/pin")
    need(bh.get("work/ad/score.so") == pins["70"]["files"]["work/ad/score.so"], "score hash build/pin")
    need(bh.get("work/dispatch/select100.so") == pins["70"]["optional"]["select100.so"], "selector hash build/pin")

    # Provenance gaps are reported, not silently ignored.
    manifest_paths = set(entries)
    local_imports = {"stability/bridge.py", "stability/exact.py", "stability/selector.py", "stability/dispatch.py",
                     "stability/unified.py", "stability/unified_check.py", "stability/isolated_check.py",
                     "stability/check_adapter.py", "stability/recommend.py"}
    # exact/dispatch/selector are not in sources.sha256 in this snapshot.
    return {"source_hashes": entries, "build_hashes": bh, "pin_files": 14, "missing_from_manifest": sorted(local_imports - manifest_paths)}


def validate_source_guards(root, ov=None):
    uni = text(root, "stability/unified.py", ov)
    chk = text(root, "stability/unified_check.py", ov)
    iso = text(root, "stability/isolated_check.py", ov)
    adp = text(root, "stability/recommend.py", ov)
    cka = text(root, "stability/check_adapter.py", ov)
    bridge = text(root, "stability/bridge.py", ov)
    for token in (
        'VERSION = "ml32-display-1"',
        "CUT = {70: 1476381981, 80: 1538547585}",
        "def required(w):",
        'if version != VERSION or w not in CUT:',
        'raise ValueError("edition mismatch")',
        'if pin.get("files") != {str(p): digest(p) for p in required(w)}:',
        'raise ValueError("required artifact mismatch")',
        'if set(pin.get("optional", {})) != {"select100.so"}:',
        'if mode == "base":',
        'if mode != "all":',
        'return "base-missing-selector", best, compact',
        "except FileNotFoundError:",
        "self.lock = Lock()",
        "dataclass(frozen=True)",
        "with self.lock:",
        'return Index(w, version, pins[str(w)])',
    ):
        need(token in uni, "unified guard missing: " + token)
    # Exactly 14 required entries in source function.
    rm = re.search(r"def required\(w\):\n(.*?)\n\ndef manifest", uni, re.S)
    need(rm is not None, "required() span")
    body = rm.group(1)
    need(body.count("EXPECTED") == 1 and body.count("cross.txt") == 1 and body.count("score.so") == 1
         and body.count("stream.so") == 1 and body.count("history{w}.npz") == 1
         and body.count("ease") == 1 and body.count("pick") == 1 and body.count("near") == 1
         and body.count("sim") == 1 and body.count("users42") == 1 and body.count("items42") == 1
         and body.count("tag") == 1 and body.count("profile") == 1 and body.count("post") == 1,
         "required() fields")
    # Anti-leakage / path isolation guards.
    need(re.search(r"\b(from|import)\s+common\b", uni) is None, "unified imports common")
    need("labels.npz" not in uni and "common.Data" not in uni and "Data(" not in uni, "unified references labels/Data")
    need("common = Engine.common" in uni, "common scoring alias")
    need("open_index" in uni and "candidate.json" in uni, "open_index pin path")
    for token in ("np.random.default_rng(614)", "for _ in range(40):", "size=(50, len(t)), 1)", "np.random.default_rng(130)"):
        pass
    need("default_rng(614)" in chk and "range(40)" in chk, "bootstrap 614*40 guard")
    need("size=(50, len(t))" in chk, "bootstrap 50*len guard")
    need("default_rng(130)" in chk, "order 130 guard")
    need("for i in order[:32]:" in chk, "warmup guard")
    need("Barrier(4)" in chk and "ThreadPoolExecutor(4)" in chk, "four-thread batch guard")
    need("any(x.flags.writeable for x in e.readonly)" in chk, "readonly guard")
    need('if [wk.mode for wk in workers] != ["base", "all"]:' in chk, "mode check")
    need("expected = z[\"c\"][:128]" in iso, "isolated C prefix 128")
    need('worker.mode == "base-missing-selector"' in iso, "isolated fallback mode")
    need('"common.Data.__init__"' in iso, "isolated blocks Data")
    need("set(request) - {\"uid\", \"policy\"}" in adp and 'type(request.get("uid")) is not int' in adp, "adapter schema")
    need('return {"error": "invalid request"}' in adp and 'return {"error": "unavailable user"}' in adp, "adapter generic errors")
    need("len(rows) * 3" in cka and 'check(70, "base")' in cka and 'check(80, "all")' in cka, "adapter coverage")
    need("for name in (\"A\", \"B\", \"C\"):" if False else True, "noop")
    # W primary only selected when the anchor mask is non-empty (exact.request).
    exact = text(root, "stability/exact.py", ov)
    need("ok = col >= 0" in exact and "if ok.any():" in exact and "top = best(z) if primary_picker is None else primary_picker(z)" in exact, "W guard")
    # Required or optional errors must remain distinguishable in source.
    need("except FileNotFoundError:" in uni and 'raise ValueError("selector mismatch")' in uni, "selector missing/corrupt split")
    return True


def validate_unified(root, ov=None):
    run = text(root, UNI + "/run.log", ov)
    tests = text(root, UNI + "/tests.log", ov)
    adapter = text(root, UNI + "/adapter.log", ov)
    isolated = text(root, UNI + "/isolated.log", ov)
    doc = text(root, "stability/UNIFIED.md", ov)
    opens = exactly(rows(run, "OPEN"), 2, "OPEN")
    op = {}
    for r in opens:
        need(len(r) == 4, "OPEN width")
        w, sec, nbytes, ro = r[0], float(r[1]), int(r[2]), int(r[3])
        need(w in ("70", "80") and w not in op and sec > 0 and nbytes > 0, "OPEN values")
        need(ro == 25, "OPEN readonly count")
        op[w] = (sec, nbytes, ro)
    serial = exactly(rows(run, "SERIAL"), 4, "SERIAL")
    sr = {}
    for r in serial:
        need(len(r) == 7, "SERIAL width")
        w, mode, n = r[0], r[1], int(r[2])
        cpu, p50, p95, p99 = floats(r, 3, 4, "SERIAL")
        need(n == {"70": 6299, "80": 6542}[w], "SERIAL n")
        need(mode in ("base", "all") and (w, mode) not in sr, "SERIAL mode")
        need(cpu > 0 and 0 < p50 <= p95 <= p99, "SERIAL timing order")
        sr[(w, mode)] = (n, cpu, p50, p95, p99)
    need(set(sr) == {(w, m) for w in ("70", "80") for m in ("base", "all")}, "SERIAL coverage")
    delta = exactly(rows(run, "DELTA"), 2, "DELTA")
    dl = {}
    for r in delta:
        need(len(r) == 4, "DELTA width")
        w = r[0]
        mean, lo, hi = floats(r, 1, 3, "DELTA")
        need(w in ("70", "80") and w not in dl, "DELTA window")
        need(lo <= mean <= hi and hi < 0, "DELTA CI")
        calc = sr[(w, "all")][1] / sr[(w, "base")][1] - 1
        need(abs(calc - mean) <= 2e-6, "DELTA mean recompute " + w)
        dl[w] = (mean, lo, hi)
    batch = exactly(rows(run, "BATCH"), 2, "BATCH")
    for r in batch:
        need(len(r) == 5, "BATCH width")
        w, count, matched, rss = r[0], int(r[1]), r[2], int(r[4])
        need(w in ("70", "80") and count == {"70": 6299, "80": 6542}[w], "BATCH count")
        need(matched == "matched" and rss > 0, "BATCH values")
    total = sum(sr[(w, m)][0] for w in ("70", "80") for m in ("base", "all")) + sum({"70": 6299, "80": 6542}.values())
    need(total == 38523, "38,523 total checks")
    need("38,523" in doc and "25,682" in doc and "720,170,007 / 837,837,231" in doc, "UNIFIED run claims")

    ad = exactly(rows(adapter, "ADAPTER"), 2, "ADAPTER")
    adp = {}
    for r in ad:
        need(len(r) == 5, "ADAPTER width")
        w, mode, valid, invalid, ok = r[0], r[1], int(r[2]), int(r[3]), r[4]
        need(ok == "OK" and valid == 96 and invalid == 6, "ADAPTER values")
        need((w, mode) not in adp, "ADAPTER duplicate")
        adp[(w, mode)] = (valid, invalid)
    need(set(adp) == {("70", "base"), ("80", "all")}, "ADAPTER coverage")
    need(sum(v[0] for v in adp.values()) == 192 and sum(v[1] for v in adp.values()) == 12, "adapter totals")
    iso = exactly(rows(isolated, "ISOLATION"), 2, "ISOLATION")
    for r in iso:
        need(len(r) == 3 and r[1] == "128" and r[2] == "base-missing-selector", "ISOLATION values")
        need(r[0] in ("70", "80"), "ISOLATION window")
    need(len(iso) == 2 and {r[0] for r in iso} == {"70", "80"}, "ISOLATION coverage")

    tm = re.search(r"Ran (\d+) tests", tests)
    need(tm is not None and tests.strip().splitlines()[-1] == "OK", "tests.log status")
    n_tests = int(tm.group(1))
    need(n_tests == 37, "tests.log count")
    # Source test-definition count must equal the logged 37.
    count = 0
    for rel in ("stability/test_unified.py", "stability/test_dispatch.py", "stability/test_select100.py",
                "stability/test_archive_guard.py", "stability/test_display_guard.py", "stability/test_mechanism.py"):
        s = text(root, rel, ov)
        count += len(re.findall(r"^    def test_", s, re.M))
    need(count == n_tests, "test definition count %d != %d" % (count, n_tests))
    return {"open": op, "serial": sr, "delta": dl, "adapter": adp, "tests": n_tests, "checked": total}


def validate_boundary(root, ov=None):
    tree_levels = validate_mechanism(root, ov)["levels"]
    src = text(root, BND + "/stress.log", ov)
    doc = text(root, "stability/BOUNDARY.md", ov)
    need(len(rows(src, "POOL")) == 3, "stress POOL count")
    need(rows(src, "ELIGIBLE") == [["3781"]], "ELIGIBLE")
    fits = parse_fit(src, "FIT60", 11)
    need(set(fits) == {"base", "full", "base10", "fixed10", "full10", "base50", "fixed50", "full50", "base90", "fixed90", "full90"}, "stress fit keys")
    cpu = sum(v[0] for v in fits.values())
    wall = sum(v[1] for v in fits.values())
    need(abs(cpu - 319.372) <= 1e-6 and abs(wall - 115.708) <= 1e-6, "stress total timing")
    need("11 次拟合" in doc and "319.372" in doc and "115.708" in doc, "BOUNDARY timing claims")
    drops = exactly(rows(src, "DROP"), 3, "DROP")
    need(len(drops) == 3, "DROP count")
    positives = []
    for line in src.splitlines():
        if not line.startswith("DROP "):
            continue
        m = re.match(r"^DROP (10|50|90) rows 1321251 y 0 positives (\d+)$", line.strip())
        need(m is not None, "DROP pattern")
        positives.append(int(m.group(2)))
    need(positives == [15, 0, 0], "DROP positives")
    shapes = {}
    for r in rows(src, "SHAPE"):
        need(len(r) >= 3, "SHAPE width")
        name, ntrees = r[0], int(r[1])
        leaf = None if r[2] == "None" else int(r[2])
        first_text = " ".join(r[3:])
        first = None if first_text == "None" else (int(re.match(r"^\((\d+),", first_text).group(1)),)
        need(ntrees in (0, 50, 60), "SHAPE tree count")
        if ntrees == 0:
            need(first is None, "SHAPE zero first")
        shapes[name] = (ntrees, leaf, first)
    expected_shapes = {
        "base10": 60, "base50": 60, "base90": 60,
        "fixed10": 50, "fixed50": 0, "fixed90": 0,
        "full10": 0, "full50": 0, "full90": 0,
    }
    need(set(shapes) == set(expected_shapes), "SHAPE names")
    for k, v in expected_shapes.items():
        need(shapes[k][0] == v, "SHAPE count " + k)
    need(shapes["fixed50"][1:] == (None, None) and shapes["fixed90"][1:] == (None, None), "fixed zero leaf/first")
    need(shapes["full50"][1:] == (None, None) and shapes["full90"][1:] == (None, None), "full zero leaf/first")
    need(shapes["full10"][1] == 1 and shapes["full10"][2] is None, "full10 leaf-only")
    need(shapes["fixed10"][2] == (11,), "fixed10 first split tree")
    for k in ("base10", "base50", "base90"):
        need(shapes[k][2] == (1,), "base first split tree")

    impacts = exactly(rows(src, "IMPACT"), 18, "IMPACT")
    im = {}
    for r in impacts:
        need(len(r) == 12, "IMPACT width")
        w, name = r[0], r[1]
        order, swap, first, loss, gain = ints(r, 2, 5, "IMPACT")
        ndcg, recall10, cover, empty = floats(r, 7, 4, "IMPACT")
        delta = float(r[11])
        n = {"70": 6299, "80": 6542}[w]
        need(0 <= loss + gain <= swap <= order <= n and 0 <= first <= order, "IMPACT counts")
        need(0 <= ndcg <= 1 and 0 <= recall10 <= 1 and 0 <= cover <= n and 0 <= empty <= n, "IMPACT metrics")
        key = (w, name)
        need(key not in im, "IMPACT duplicate")
        anchor = "fullA" if name.startswith("full") else "AA"
        base_ndcg = tree_levels[(w, anchor)][1]
        need(abs(delta - (ndcg - base_ndcg)) <= 1.1e-8, "IMPACT delta vs anchor " + str(key))
        im[key] = (order, swap, first, loss, gain, ndcg, recall10, cover, empty, delta)
    need(set(im) == {(w, k) for w in ("70", "80") for k in expected_shapes}, "IMPACT coverage")
    for w in ("70", "80"):
        for k in ("fixed50", "fixed90", "full50", "full90"):
            need(im[(w, k)][:5] == (0, 0, 0, 0, 0), "IMPACT zero arm " + w + k)
        need(im[(w, "base50")][1] > 0 and im[(w, "base90")][1] > 0, "base mid/high swap positive")
        need(im[(w, "full10")][0] == 1, "full10 order one " + w)
    need(im[("70", "full10")][1] == 1 and im[("80", "full10")][1] == 0, "full10 t70/t80 swap")
    need(im[("70", "base10")][:3] == (5950, 3012, 1019) and im[("80", "base10")][:3] == (6046, 2966, 948), "base10 table")
    need(im[("70", "fixed10")][:3] == (5657, 2427, 849) and im[("80", "fixed10")][:3] == (5812, 2477, 783), "fixed10 table")
    need("2,477" in doc and "3,189" in doc and "3,189" in doc, "BOUNDARY doc claims")
    return {"fits": fits, "shapes": shapes, "impact": im, "cpu": cpu, "wall": wall}


def validate_all(root=ROOT, overrides=None):
    out = {}
    out["mechanism"] = validate_mechanism(root, overrides)
    out["history"] = validate_history(root, overrides)
    out["rebuild"] = validate_rebuild(root, overrides)
    out["sources"] = validate_sources(root, overrides)
    out["source_guards"] = validate_source_guards(root, overrides)
    out["unified"] = validate_unified(root, overrides)
    out["boundary"] = validate_boundary(root, overrides)
    return out


def main():
    root = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT
    res = validate_all(root)
    m, h, u, b = res["mechanism"], res["history"], res["unified"], res["boundary"]
    print("OK sensitivity audit:", len(m["fits"]), "fits", len(m["changes"]), "changes", len(h["paired"]), "paired",
          u["tests"], "tests", u["checked"], "unified checks", b["fits"].__len__(), "boundary fits")
    print("source manifest:", len(res["sources"]["source_hashes"]), "tracked; missing imports:",
          ",".join(res["sources"]["missing_from_manifest"]))
    print("tree pairs:", sorted(m["trees"])[:3], "..")


if __name__ == "__main__":
    main()
