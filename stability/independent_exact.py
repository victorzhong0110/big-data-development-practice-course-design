"""Pure standard-library consistency audit for stability/evidence/exact.

Static/aggregate only: reads the four recorded logs, EXACT.md and the relevant
source text. It does not import numpy, lightgbm, scipy or load private data,
and it does not rebuild stream.so.
"""
from pathlib import Path
import ast
import re

U_MINUS = "−"
WINDOWS_LABEL = "t"


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def signed_pct(v):
    return ("+" if v >= 0 else U_MINUS) + f"{abs(v) * 100:.2f}%"


def bracket_pct(lo, hi):
    return f"[{signed_pct(lo)}, {signed_pct(hi)}]"


def parse_verify(text):
    rows, checked = {}, {}
    pat = re.compile(r"^PASS (\d+) (\d+) (\d+) (\d+) (\d+) (\d+) (\{.*\})$")
    for line in text.splitlines():
        m = pat.match(line)
        if m:
            w = int(m.group(1))
            require(w not in rows, "duplicate PASS window")
            rows[w] = {
                "requests": int(m.group(2)),
                "nonempty": int(m.group(3)),
                "scores": int(m.group(4)),
                "total_bytes": int(m.group(5)),
                "max_bytes": int(m.group(6)),
                "actions": ast.literal_eval(m.group(7)),
            }
        elif line.startswith("CHECKED "):
            parts = line.split()
            require(len(parts) == 3, "CHECKED fields")
            checked.setdefault(int(parts[1]), []).append(int(parts[2]))
    return rows, checked


def parse_time(text):
    quality, times, history = {}, {}, {}
    for line in text.splitlines():
        p = line.split()
        if not p:
            continue
        if p[0] == "QUALITY":
            require(len(p) == 7, "QUALITY fields")
            w = int(p[1])
            require(w not in quality, "duplicate QUALITY")
            quality[w] = {
                "requests": int(p[2]),
                "ndcg": float(p[3]),
                "recall": float(p[4]),
                "coverage": int(p[5]),
                "empty": int(p[6]),
            }
        elif p[0] == "TIME":
            require(len(p) == 12, "TIME fields")
            w, part, k, n = int(p[1]), p[2], int(p[3]), int(p[4])
            vals = [float(x) for x in p[5:]]
            cpu, wall, prep, p95, rel, lo, hi = vals
            require((w, part, k) not in times, "duplicate TIME")
            times[(w, part, k)] = {
                "n": n, "cpu": cpu, "wall": wall, "prep": prep,
                "p95": p95, "rel": rel, "lo": lo, "hi": hi,
            }
        elif p[0] == "HISTORY":
            require(len(p) == 9, "HISTORY fields")
            w, b, n = int(p[1]), int(p[2]), int(p[3])
            x, y, rel, lo, hi = (float(v) for v in p[4:9])
            require((w, b) not in history, "duplicate HISTORY")
            history[(w, b)] = {
                "n": n, "base": x, "new": y, "rel": rel, "lo": lo, "hi": hi,
            }
    return quality, times, history


def parse_short(text):
    rows = {}
    for line in text.splitlines():
        p = line.split()
        if p and p[0] == "SHORT":
            require(len(p) == 14, "SHORT fields")
            w, key, j, n = int(p[1]), p[2], int(p[3]), int(p[4])
            x, y, est, lo, hi = (float(v) for v in p[5:10])
            rounds = [float(v) for v in p[10:14]]
            require((w, key, j) not in rows, "duplicate SHORT")
            rows[(w, key, j)] = {
                "n": n, "raw": x, "new": y, "est": est,
                "lo": lo, "hi": hi, "rounds": rounds,
            }
    return rows


def parse_unit(text):
    tm = re.search(r"Ran (\d+) tests?", text)
    rm = re.search(r"ROUNDING_DIAGNOSTIC (\d+)", text)
    return {
        "tests": int(tm.group(1)) if tm else None,
        "ok": bool(re.search(r"^OK$", text, re.M)),
        "rounding_diff": int(rm.group(1)) if rm else None,
    }


def count_test_methods(path):
    text = path.read_text(encoding="utf-8")
    return len(re.findall(r"^\s*def test_[A-Za-z0-9_]+\(", text, re.M))


def source_constants(root):
    exact = (root / "stability" / "exact.py").read_text(encoding="utf-8")
    m = re.search(r"if table\.shape\[1\] != (\d+):", exact)
    require(m is not None, "width guard missing in exact.py")
    width = int(m.group(1))
    et = (root / "stability" / "exact_time.py").read_text(encoding="utf-8")
    m2 = re.search(r"rng\.choice\(n, (\d+), replace=False\)", et)
    require(m2 is not None, "subset sample size missing in exact_time.py")
    return width, int(m2.group(1))


def check_sources(root):
    exact = (root / "stability" / "exact.py").read_text(encoding="utf-8")
    cpp = (root / "stability" / "stream.cpp").read_text(encoding="utf-8")
    sh = (root / "stability" / "exact.sh").read_text(encoding="utf-8")
    ranking = (root / "adaptive" / "ranking.py").read_text(encoding="utf-8")

    require("out = np.zeros(table.shape[1], \"f4\")" in exact,
            "native out buffer is not zero-initialised")
    require('np.einsum("i,ij->j", w, table[idx])' in exact,
            "non-project width fallback missing")
    require("max(*table.shape, len(w)) > 2**31 - 1" in exact,
            "int32 overflow guard missing")
    require("static_cast<int64_t>(idx[i])*width" in cpp,
            "row offset not 64-bit")
    require("if (idx[i]<0 || idx[i]>=n) return -1;" in cpp,
            "index bounds guard missing")
    require("out[j] += row[j]*a;" in cpp,
            "sequential accumulation missing")
    require("-ffp-contract=off" in sh, "FMA contraction not disabled")
    require("-fno-fast-math" in sh, "fast-math not disabled")
    require("-ffast-math" not in sh, "fast-math flag present")
    require('"DST"[(j - 10) % 3] in name' in ranking and "range(10, 19)" in ranking,
            "ranking columns formula changed")

    st_cols = [
        *range(10),
        *[j for j in range(10, 19) if "DST"[(j - 10) % 3] in "ST"],
    ]
    expected_tail = [((j - 10) // 3, (j - 10) % 3) for j in st_cols[10:]]
    lean_free = (root / "stability" / "exact.py").read_text(encoding="utf-8")
    require("for j in (1, 2):" in lean_free, "Lean only ranks S/T columns")
    require("np.column_stack((v, x[:, 1:], r[:, 1:], z[:, 1:]))" in lean_free,
            "Lean feature column order changed")
    require(expected_tail == [(r, c) for r in range(3) for c in (1, 2)],
            "ST column selection/order mismatch")
    return {"width": source_constants(root)[0], "st_columns": st_cols}


def audit(root):
    root = Path(root)
    md = (root / "stability" / "EXACT.md").read_text(encoding="utf-8")
    verify_text = (root / "stability" / "evidence" / "exact" / "verify.log").read_text(encoding="utf-8")
    time_text = (root / "stability" / "evidence" / "exact" / "time.log").read_text(encoding="utf-8")
    short_text = (root / "stability" / "evidence" / "exact" / "short.log").read_text(encoding="utf-8")
    unit_text = (root / "stability" / "evidence" / "exact" / "unit.log").read_text(encoding="utf-8")
    width, sample = source_constants(root)
    check_sources(root)
    verify, checked = parse_verify(verify_text)
    quality, times, history = parse_time(time_text)
    short = parse_short(short_text)
    unit = parse_unit(unit_text)
    windows = sorted(verify)
    require(len(windows) == 2, "expected two PASS windows")
    w0, w1 = windows

    slot = width * 4
    total_requests = total_nonempty = total_scores = total_bytes = 0
    for w in windows:
        v = verify[w]
        require(v["requests"] > 0 and 0 < v["nonempty"] <= v["requests"], "verify counts")
        require(v["scores"] == v["nonempty"] * width, "dense score count")
        require(v["total_bytes"] > 0 and v["total_bytes"] % slot == 0, "total bytes layout")
        require(v["max_bytes"] > 0 and v["max_bytes"] % slot == 0, "max bytes layout")
        rows_total = v["total_bytes"] // slot
        rows_max = v["max_bytes"] // slot
        require(0 < rows_max <= rows_total, "rows bounds")
        require(v["max_bytes"] <= v["total_bytes"], "max bytes exceeds total")
        require(isinstance(v["actions"], dict) and v["actions"], "actions map")
        require(all(isinstance(k, str) and type(x) is int and x >= 0
                    for k, x in v["actions"].items()), "action counts")
        require(sum(v["actions"].values()) == v["requests"], "route total")
        require(checked.get(w) == list(range(1000, v["requests"] + 1, 1000)),
                "CHECKED cadence")
        total_requests += v["requests"]
        total_nonempty += v["nonempty"]
        total_scores += v["scores"]
        total_bytes += v["total_bytes"]

        row = (f"| t{w} | {v['nonempty']:,} | {v['scores']:,} | "
               f"{v['total_bytes']:,} | {v['max_bytes']:,} |")
        require(row in md, f"verify table row mismatch t{w}")

    require(total_scores == total_nonempty * width, "combined scores")
    require(f"两窗合计 {total_scores:,} 个稠密分数" in md, "report total scores")
    require(f"{total_bytes / 1e9:.2f} GB" in md, "report temp byte GB")
    require(f"合计 {total_requests:,} 次请求" in md, "report request total")

    require(set(quality) == set(windows), "QUALITY windows")
    rows_by_window = {}
    drops = []
    for w in windows:
        q = quality[w]
        v = verify[w]
        require(q["requests"] == v["requests"], "QUALITY request count")
        require(0 <= q["coverage"] <= q["requests"], "coverage bound")
        require(0 <= q["empty"] <= q["requests"], "empty bound")
        require((w, "all", 0) in times and (w, "all", 3) in times,
                "all TIME rows missing")
        base_all = times[(w, "all", 0)]
        require(base_all["n"] == v["requests"], "all n mismatch")
        require(base_all["rel"] == 0.0 and base_all["lo"] == 0.0
                and base_all["hi"] == 0.0, "baseline row not zero")
        d3 = times[(w, "all", 3)]
        require(d3["n"] == v["requests"], "k3 n mismatch")
        require(d3["rel"] < 0 and d3["lo"] < 0 and d3["hi"] < 0,
                "combination saving should be negative in TIME")
        require(d3["p95"] < base_all["p95"], "p95 not reduced")
        drop = (1 - d3["p95"] / base_all["p95"]) * 100
        drops.append(drop)
        cpu_save = -100 * d3["rel"]
        lo_mag, hi_mag = -100 * d3["hi"], -100 * d3["lo"]
        require(lo_mag < hi_mag, "CI magnitude order")
        nd = f"{q['ndcg']:.6f}"[1:]
        rc = f"{q['recall']:.6f}"[1:]
        rows_by_window[w] = (
            f"| t{w} | {base_all['cpu']:.3f} → {d3['cpu']:.3f} | "
            f"{cpu_save:.2f}% [{lo_mag:.2f}%, {hi_mag:.2f}%] | "
            f"{base_all['p95']:.3f} → {d3['p95']:.3f} | "
            f"{nd} | {rc} | {q['coverage']} / {q['empty']} |"
        )
        require(rows_by_window[w] in md, f"time table row mismatch t{w}")

    require(f"降幅分别 {drops[0]:.2f}%、{drops[1]:.2f}%" in md, "p95 drop claim")

    # TIME arithmetic: n, zero baseline, point estimate and CI ordering.
    for (w, part, k), d in times.items():
        require(w in verify, "TIME unknown window")
        expected_n = verify[w]["requests"] if part == "all" else sample
        require(d["n"] == expected_n, "TIME row n mismatch")
        if k == 0:
            require(d["rel"] == 0.0 and d["lo"] == 0.0 and d["hi"] == 0.0,
                    "baseline TIME row")
        else:
            base = times[(w, part, 0)]
            expect = d["cpu"] / base["cpu"] - 1
            require(abs(d["rel"] - expect) <= 2e-6, "TIME rel from means")
            require(d["lo"] <= d["rel"] <= d["hi"], "TIME CI order")
            require(d["prep"] <= d["cpu"] + 1e-6, "prep above cpu")
    for w in windows:
        require({k for (ww, part, k) in times if ww == w and part == "all"} == {0, 3},
                "all TIME keys")
        require({k for (ww, part, k) in times if ww == w and part == "subset"} == {0, 1, 2, 3},
                "subset TIME keys")

    # Single/combo contributions and the exact report sentence.
    pcts = {}
    for w in windows:
        pcts[w] = {}
        for k in (1, 2, 3):
            d = times[(w, "subset", k)]
            pcts[w][k] = -100 * d["rel"]
            require(d["rel"] < 0, "subset time saving sign")
    for w in windows:
        require(times[(w, "subset", 2)]["lo"] < 0 < times[(w, "subset", 2)]["hi"],
                "ST-only CI does not cross zero")
    sentence = (
        f"只做按行累加时 t{w0}/t{w1} CPU 分别下降 "
        f"{pcts[w0][1]:.2f}% / {pcts[w1][1]:.2f}%，"
        f"只精简 ST 下降 {pcts[w0][2]:.2f}% / {pcts[w1][2]:.2f}%，"
        f"后者两个区间均跨零。合用下降 "
        f"{pcts[w0][3]:.2f}% / {pcts[w1][3]:.2f}%。"
    )
    require(sentence in md, "single/combo contribution sentence")

    # HISTORY: weighted group counts, table, and the one significant slowdown.
    labels = ["≤20", "21–50", "51–200", "201–500", "≥501"]
    for w in windows:
        require({b for (ww, b) in history if ww == w} == {0, 1, 2, 3, 4},
                "HISTORY buckets")
        require(sum(history[(w, b)]["n"] for b in range(5)) == verify[w]["requests"],
                "HISTORY group counts")
        for b in range(5):
            h = history[(w, b)]
            require(h["lo"] <= h["rel"] <= h["hi"], "HISTORY CI order")
            expect = h["new"] / h["base"] - 1
            require(abs(h["rel"] - expect) <= 2e-6, "HISTORY rel arithmetic")
    for b, label in enumerate(labels):
        row = f"| {label} | {signed_pct(history[(w0, b)]['rel'])} | {signed_pct(history[(w1, b)]['rel'])} |"
        require(row in md, f"HISTORY table row {label}")
    slowing = [(w, b) for w in windows for b in range(5)
               if history[(w, b)]["lo"] > 0 and history[(w, b)]["rel"] > 0]
    require(slowing == [(w0, 1)], "expected one significant slowing group")
    require(f"因为 t{w0} 的 {labels[1]} 组变慢" in md, "slowing group claim")

    # SHORT: same counts as the two short-history groups, both stages, 4 rounds.
    need = {(w, key, j) for w in windows for key in ("short", "mid") for j in (0, 1)}
    require(set(short) == need, "SHORT rows missing/extra")
    for w in windows:
        for key, b in (("short", 0), ("mid", 1)):
            for j in (0, 1):
                d = short[(w, key, j)]
                require(d["n"] == history[(w, b)]["n"], "SHORT count vs HISTORY")
                require(abs(d["est"] - (d["new"] / d["raw"] - 1)) <= 2e-6,
                        "SHORT est arithmetic")
                require(d["lo"] <= d["est"] <= d["hi"], "SHORT CI order")
                require(len(d["rounds"]) == 4, "SHORT rounds")
    a, b = short[(w0, "short", 1)], short[(w0, "mid", 1)]
    c, e = short[(w1, "short", 1)], short[(w1, "mid", 1)]
    short_sentence = (
        f"t{w0} 两组总 CPU 分别 {signed_pct(a['est'])} {bracket_pct(a['lo'], a['hi'])}、"
        f"{signed_pct(b['est'])} {bracket_pct(b['lo'], b['hi'])}，"
        f"t{w1} 为 {signed_pct(c['est'])} {bracket_pct(c['lo'], c['hi'])}、"
        f"{signed_pct(e['est'])} {bracket_pct(e['lo'], e['hi'])}。"
    )
    require(short_sentence in md, "SHORT total-time sentence")
    total_short = sum(short[(w, key, 0)]["n"] for w in windows for key in ("short", "mid"))
    require(f"{total_short:,} 个窗内请求" in md, "short request total")
    prep80 = short[(w1, "short", 0)]
    require(prep80["est"] > 0 and prep80["lo"] > 0, "t80 short prep not slower")
    require(f"t{w1} ≤20 组的准备阶段单独慢了 {abs(prep80['est']) * 100:.2f}%" in md,
            "t80 short prep claim")
    require(all(not (short[(w, key, 1)]["lo"] > 0)
                for w in windows for key in ("short", "mid")),
            "a short group is significantly slower in total time")
    require(any(short[(w, key, 1)]["hi"] < 0
                for w in windows for key in ("short", "mid")),
            "no significant faster short group")

    # Unit log only records test_exact.py; 13 is the whole stability suite.
    tests_exact = count_test_methods(root / "stability" / "test_exact.py")
    tests_all = sum(count_test_methods(root / "stability" / name)
                    for name in ("test_exact.py", "test_update.py", "test_work.py", "test_allocation.py"))
    require(unit["ok"], "unit.log not OK")
    require(unit["tests"] == tests_exact, "unit.log test count")
    require(unit["rounding_diff"] is not None and 0 < unit["rounding_diff"] < width,
            "rounding diagnostic")
    require(f"{unit['rounding_diff']:,}" in md, "rounding diagnostic in report")

    return {
        "windows": windows,
        "requests_total": total_requests,
        "nonempty_total": total_nonempty,
        "scores_total": total_scores,
        "bytes_total": total_bytes,
        "gb_decimal": round(total_bytes / 1e9, 2),
        "rows_total": total_bytes // slot,
        "multiply_adds_total": (total_bytes // slot) * width,
        "verify": verify,
        "quality": quality,
        "times": {f"{k[0]}:{k[1]}:{k[2]}": v for k, v in times.items()},
        "history": {f"{k[0]}:{k[1]}": v for k, v in history.items()},
        "short": {f"{k[0]}:{k[1]}:{k[2]}": v for k, v in short.items()},
        "unit": unit,
        "test_counts": {"exact": tests_exact, "all": tests_all},
    }


if __name__ == "__main__":
    import json
    import sys
    root = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[1]
    print(json.dumps(audit(root), ensure_ascii=False, indent=1, sort_keys=True))
