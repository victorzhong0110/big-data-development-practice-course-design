"""Pure standard-library aggregate audit for stability/evidence/select logs."""
from pathlib import Path
import hashlib
import re
import statistics

U_MINUS = "\u2212"


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def signed_pct(v):
    return ("+" if v >= 0 else U_MINUS) + f"{abs(v) * 100:.2f}%"


def pct1(v):
    return ("+" if v >= 0 else U_MINUS) + f"{abs(v) * 100:.1f}%"


def bracket_pct(lo, hi):
    return f"[{signed_pct(lo)}, {signed_pct(hi)}]"


def signed_int_pct(v):
    k = int(round(100 * abs(v)))
    return ("+" if v >= 0 else U_MINUS) + f"{k}%"


def fmt3(v):
    s = f"{v:.3f}"
    return s[1:] if s.startswith("0.") else s


def parse_verify(text):
    rows, empty, checked = {}, {}, {}
    for line in text.splitlines():
        p = line.split()
        if not p:
            continue
        if p[0] == "PASS":
            require(len(p) == 6, "PASS fields")
            w = int(p[1])
            require(w not in rows, "duplicate PASS")
            rows[w] = {
                "n": int(p[2]), "aux": int(p[3]),
                "primary": int(p[4]), "scores": int(p[5]),
            }
        elif p[0] == "EMPTY":
            require(len(p) == 6, "EMPTY fields")
            w, q5, arm, nnew, count = int(p[1]), int(p[2]), p[3], int(p[4]), int(p[5])
            require(q5 >= 0 and 0 <= nnew <= 100 and count > 0 and arm, "EMPTY values")
            empty.setdefault(w, []).append((q5, arm, nnew, count))
        elif p[0] == "CHECK":
            require(len(p) == 3, "CHECK fields")
            checked.setdefault(int(p[1]), []).append(int(p[2]))
    return rows, empty, checked


def parse_time(text):
    quality, times, original, arms = {}, {}, {}, {}
    for line in text.splitlines():
        p = line.split()
        if not p:
            continue
        if p[0] == "QUALITY":
            require(len(p) == 7, "QUALITY fields")
            w = int(p[1])
            require(w not in quality, "duplicate QUALITY")
            quality[w] = {
                "n": int(p[2]), "ndcg": float(p[3]), "recall": float(p[4]),
                "coverage": int(p[5]), "empty": int(p[6]),
            }
        elif p[0] == "TIME":
            require(len(p) == 12, "TIME fields")
            w, part, k, n = int(p[1]), p[2], int(p[3]), int(p[4])
            cpu, wall, prep, p95, rel, lo, hi = (float(x) for x in p[5:12])
            require((w, part, k) not in times, "duplicate TIME")
            times[(w, part, k)] = {
                "n": n, "cpu": cpu, "wall": wall, "prep": prep,
                "p95": p95, "rel": rel, "lo": lo, "hi": hi,
            }
        elif p[0] == "ORIGINAL":
            require(len(p) == 5, "ORIGINAL fields")
            w = int(p[1])
            require(w not in original, "duplicate ORIGINAL")
            original[w] = {"rel": float(p[2]), "lo": float(p[3]), "hi": float(p[4])}
        elif p[0] == "ARM":
            require(len(p) == 9, "ARM fields")
            w, arm, n = int(p[1]), p[2], int(p[3])
            x, y, est, lo, hi = (float(v) for v in p[4:9])
            require((w, arm) not in arms, "duplicate ARM")
            arms[(w, arm)] = {"n": n, "cpu": x, "new": y, "rel": est, "lo": lo, "hi": hi}
    return quality, times, original, arms


def parse_micro(text):
    rows = {}
    for line in text.splitlines():
        p = line.split()
        if p and p[0] == "SELECT":
            require(len(p) == 10, "SELECT fields")
            w, ch, n = int(p[1]), p[2], int(p[3])
            x, y, est, lo, hi, amort = (float(v) for v in p[4:10])
            require((w, ch) not in rows, "duplicate SELECT")
            rows[(w, ch)] = {
                "n": n, "cpu": x, "heap": y, "rel": est,
                "lo": lo, "hi": hi, "amort": amort,
            }
    return rows


def parse_load(text):
    rows = {}
    for line in text.splitlines():
        p = line.split()
        if p and p[0] == "LOAD":
            require(len(p) == 9, "LOAD fields")
            rep, width, mode, n = int(p[1]), int(p[2]), int(p[3]), int(p[4])
            thr, p50, p95, p99 = (float(v) for v in p[5:9])
            key = (rep, width, mode)
            require(key not in rows, "duplicate LOAD")
            rows[key] = {"n": n, "thr": thr, "p50": p50, "p95": p95, "p99": p99}
    return rows


def parse_build(text):
    hashes = {}
    for line in text.splitlines():
        m = re.match(r"^([0-9a-f]{64})  (.+)$", line.strip())
        if m:
            hashes[m.group(2)] = m.group(1)
    lines = [ln for ln in text.splitlines() if ln.strip()]
    return {"lines": lines, "hashes": hashes}


def parse_unit(text):
    blocks, current = {}, None
    for line in text.splitlines():
        key = line.strip()
        if key in ("exact", "work", "allocation", "update", "select100"):
            current = key
            blocks[current] = {"ran": None, "ok": False}
        elif current:
            m = re.search(r"Ran (\d+) tests?", line)
            if m:
                blocks[current]["ran"] = int(m.group(1))
            if line.strip() == "OK":
                blocks[current]["ok"] = True
    diag = re.search(r"ROUNDING_DIAGNOSTIC (\d+)", text)
    return {"blocks": blocks, "rounding": int(diag.group(1)) if diag else None}


def count_tests(path):
    text = path.read_text(encoding="utf-8")
    return len(re.findall(r"^\s*def test_[A-Za-z0-9_]+\(", text, re.M))


def source_constants(root):
    def grab(rel, pattern, name):
        text = (root / "stability" / rel).read_text(encoding="utf-8")
        m = re.search(pattern, text)
        require(m is not None, name + " missing")
        return m
    ts = grab("time_select.py", r"rng\.choice\(d\.n, (\d+), replace=False\)", "time sample")
    ms = grab("select_micro.py", r"rng\.choice\(e\.d\.n, (\d+), replace=False\)", "micro sample")
    ls = grab("select_load.py", r"rng\.choice\(d\.n, (\d+), replace=False\)", "load sample")
    sample = int(ts.group(1))
    require(int(ms.group(1)) == sample and int(ls.group(1)) == sample, "sample mismatch across scripts")
    reps = int(grab("select_load.py", r"for rep in range\((\d+)\)", "reps").group(1))
    widths = [int(v) for v in grab("select_load.py", r"for width in \[(\d+), (\d+)\]", "widths").groups()]
    warm = int(grab("select_load.py", r"\[: (\d+)\]".replace(" ", ""), "warmup").group(1))
    heap = int(grab("select100.cpp", r"Entry<T> heap\[(\d+)\]", "heap").group(1))
    shape = tuple(int(v) for v in grab("selector.py", r"a\.shape != \((\d+), (\d+)\)", "shape").groups())
    return {
        "sample": sample, "reps": reps, "widths": widths,
        "warmup": warm, "heap": heap, "shape": shape,
    }


def check_sources(root, md, const):
    sel = (root / "stability" / "selector.py").read_text(encoding="utf-8")
    cpp = (root / "stability" / "select100.cpp").read_text(encoding="utf-8")
    load = (root / "stability" / "select_load.py").read_text(encoding="utf-8")
    build = (root / "stability" / "select_build.sh").read_text(encoding="utf-8")
    micro = (root / "stability" / "select_micro.py").read_text(encoding="utf-8")
    meta = (root / "stability" / "select_meta.sh").read_text(encoding="utf-8")
    verify_py = (root / "stability" / "verify_select.py").read_text(encoding="utf-8")
    time_py = (root / "stability" / "time_select.py").read_text(encoding="utf-8")
    timing = (root / "stability" / "timing.py").read_text(encoding="utf-8")
    test_py = (root / "stability" / "test_select100.py").read_text(encoding="utf-8")
    score_cpp = (root / "adaptive" / "score.cpp").read_text(encoding="utf-8")

    require("a.dtype != np.float32" in sel, "EASE dtype guard missing")
    require("a.shape != (10000, 10000)" in sel, "EASE shape guard missing")
    require("a.flags.c_contiguous" in sel and "a.flags.aligned" in sel, "EASE layout guard missing")
    require("z.size > 2147483647" in sel, "size guard missing")
    require(sel.count("return ref(z)") == 2, "selector fallback missing")
    require('ids = ids.astype(np.intp)' in sel, "primary intp cast missing")
    require("if self.verify:" in sel and "self.count[int(primary)] += 1" in sel,
            "selector count guard changed")
    require("types.FunctionType" in sel and "{**fn.__globals__, **overrides}" in sel,
            "isolated binding missing")
    require("self.fast.__dict__ = self.raw.__dict__.copy()" in sel, "instance copy missing")
    require("a.score>b.score || (a.score==b.score && a.index<b.index)" in cpp,
            "heap tie comparison missing")
    require("Entry<T> heap[100]" in cpp and "if (m==100)" in cpp, "heap capacity missing")
    require("if (v<=heap[0].score) continue;" in cpp, "heap tie skip missing")
    require("if (!std::isfinite(v))" in cpp, "non-finite guard missing")
    require("if (primary && !(v<0)) return -1;" in cpp, "primary fallback missing")
    require("std::pop_heap" in cpp and "std::push_heap" in cpp and "std::sort_heap" in cpp,
            "heap ordering missing")
    require("for (int j=0;j<m;++j) out[j]=heap[j].index;" in cpp, "heap output missing")
    require("extern \"C\" int top32" in cpp and "int top64" in cpp, "native exports missing")
    require("model_to_string" in load and "copy.copy(v.raw), copy.copy(v.fast)" in load,
            "world copy missing")
    require("a.models = b.models = models" in load, "per-worker models missing")
    require("Barrier" in load and "ThreadPoolExecutor(max_workers=4)" in load, "thread setup missing")
    require("gate.wait(timeout=60)" in load and "equal(ids, expected[i])" in load, "barrier/output check missing")
    require("gate = Barrier(width)" in load, "per-trial barrier missing")
    require("expected = {i: one(v.raw, request, i) for i in sample}" in load,
            "reference expected not built before threads")
    require("engine = handles[h][mode]" in load, "per-slot engine missing")
    require("for idx in order[h::width][:5]:" in load, "warmup loop missing")
    require(load.index("for idx in order[h::width][:5]:")
            < load.index("gate.wait(timeout=60)")
            < load.index("start = time.perf_counter_ns()"), "warmup/barrier/start order")
    require("elapsed = (max(x[1] for x in results) - min(x[0] for x in results)) * 1e-9" in load,
            "elapsed span formula changed")
    require(load.rindex("equal(ids, expected[i])") > load.index("elapsed ="), 
            "output check inside timing")
    require("return len(times) / elapsed, *np.percentile(times, [50, 95, 99])" in load,
            "throughput/latency formula changed")
    require("static thread_local std::vector<int> slots;" in score_cpp
            and "static thread_local std::vector<float> tags;" in score_cpp,
            "thread-local scratch missing")
    require("static std::vector" not in score_cpp, "shared scratch present")
    require("slots[query[j]]=-1;" in score_cpp and "tags[profile[j]]=0.f;" in score_cpp,
            "thread-local scratch reset missing")
    require("v = Run(w, root, True)" in verify_py, "verify mode missing")
    require("ref = request(e, i, v.s)" in verify_py and "q = v.prepare(e, i, v.s)" in verify_py,
            "verify paired requests missing")
    require("for a, b in zip(ref[1:], q[1:], strict=True):" in verify_py,
            "verify request fields comparison missing")
    require("old = v.raw.act(ref, arm)" in verify_py and "new = v.fast.act(q, arm)" in verify_py
            and "equal(old, new)" in verify_py, "verify full output comparison missing")
    require("assert len(ranked) == 2 * h" in verify_py and "nscore += len(x[3])" in verify_py,
            "verify model score comparison missing")
    require("v.raw.rank = v.fast.rank = rank" in verify_py, "verify rank binding changed")
    require("np.pad(e.d.ids[new[:10]]" in verify_py, "verify top10 check missing")
    require("engine = v.fast if k in (2, 3) else v.raw" in time_py, "time mode mapping changed")
    require("q = engine.e.request(i)" in time_py and "q = (v.prepare if k & 1 else request)(engine.e, i, v.s)" in time_py,
            "time request mapping changed")
    require('"all", np.arange(d.n), [0, 3]' in time_py and '"subset", sub, range(5)' in time_py,
            "time part/version layout changed")
    require("for k in rng.permutation(5 if i in extra else [0, 3]):" in time_py,
            "time per-user versions changed")
    require("equal(z, ref)" in time_py and "assert a == routes[i]" in time_py,
            "time output/route check missing")
    require("ci_ratio(stats[3, sub, 0], stats[4, sub, 0])" in time_py, "original comparison changed")
    require("start = int(rng.integers(2))" in micro and "for r in range(4):" in micro,
            "micro alternation changed")
    require("out.append(ids)" in micro and "equal(*out)" in micro, "micro output check missing")
    require('prepare = bind(request, best=lambda z: measure("W", z))' in micro,
            "micro primary measurement missing")
    require('measure("DST"[j], z)' in micro, "micro channel measurement missing")
    require("rng = np.random.default_rng(113)" in timing and "for _ in range(20):" in timing
            and "size=(100, len(x))" in timing, "bootstrap size changed")
    require("x[ix].mean(1) / y[ix].mean(1) - 1" in timing
            and "np.quantile(v, [0.025, 0.975])" in timing, "bootstrap ratio/CI changed")
    require("for n in (0, 1, 99, 100, 101, 512, 10000):" in test_py, "unit boundary sizes changed")
    require("for v in (0, -np.inf, np.nan, 1, np.inf):" in test_py, "unit non-finite values changed")
    require("np.nextafter" in test_py and "x[::-1]" in test_py, "unit tie/non-contiguous cases changed")
    require("equal(self.s.aux(x), compact(x))" in test_py
            and "equal(self.s.primary(x), best(x))" in test_py, "unit reference comparison changed")
    require("before = x.tobytes()" in test_py and "self.assertEqual(before, x.tobytes())" in test_py,
            "unit input mutation guard changed")
    require('-O3' in build and '-std=c++17' in build and '-shared -fPIC' in build,
            "build flags changed")
    require("-ffp-contract=off" in build and "-fno-fast-math" in build, "floating flags missing")
    require("-ffast-math" not in build, "fast-math present")
    require("OPENBLAS_NUM_THREADS=1" in build and "OMP_NUM_THREADS=1" in build
            and "MKL_NUM_THREADS=1" in build, "thread env not pinned")
    require("bash stability/select_meta.sh" in build, "meta script not called")
    require("for name in stream select100" in build, "build targets changed")
    require("python3 -u stability/verify_select.py" in build
            and "python3 -u stability/time_select.py" in build
            and "python3 -u stability/select_load.py" in build
            and "python3 -u stability/select_micro.py" in build, "build script stages changed")
    require("ci_ratio(y, x)" in micro and "(x - y).sum() / 512" in micro,
            "micro amortisation formula changed")
    require("sha256sum" in meta and "g++ --version" in meta, "build metadata missing")
    require("model name" in meta and "import numpy,sys,lightgbm" in meta,
            "environment metadata missing")
    require("for name in exact work allocation update select100" in meta,
            "unit tests list changed")
    require("原 13 项也重跑通过" in md, "duration note")


def verify_source_hashes(root, build):
    hashes = build["hashes"]
    for rel in ("stability/stream.cpp", "stability/select100.cpp"):
        data = (root / rel).read_bytes()
        got = hashlib.sha256(data).hexdigest()
        require(hashes.get(rel) == got, f"source hash mismatch {rel}")
    for rel in ("work/select/stream.so", "work/select/select100.so"):
        require(re.fullmatch(r"[0-9a-f]{64}", hashes.get(rel, "")), f"so hash missing {rel}")
    require(set(hashes) == {"stability/stream.cpp", "stability/select100.cpp",
                            "work/select/stream.so", "work/select/select100.so"},
            "build hash set changed")
    versions = [ln for ln in build["lines"] if re.fullmatch(r"\d+\.\d+\.\d+ \d+\.\d+\.\d+ \d+\.\d+\.\d+", ln)]
    require(len(versions) == 1, "environment versions missing")
    require(any("g++" in ln for ln in build["lines"]) and any(ln.strip() == "x86_64" for ln in build["lines"]),
            "compiler/arch missing")
    require(any(ln.startswith("model name") for ln in build["lines"]), "cpu metadata missing")
    return versions[0]


def audit(root):
    root = Path(root)
    md = (root / "stability" / "SELECT.md").read_text(encoding="utf-8")
    logs = root / "stability" / "evidence" / "select"
    verify_text = (logs / "verify.log").read_text(encoding="utf-8")
    time_text = (logs / "time.log").read_text(encoding="utf-8")
    micro_text = (logs / "micro.log").read_text(encoding="utf-8")
    load_text = (logs / "load.log").read_text(encoding="utf-8")
    build_text = (logs / "build.log").read_text(encoding="utf-8")
    unit_text = (logs / "unit.log").read_text(encoding="utf-8")
    const = source_constants(root)
    check_sources(root, md, const)
    build = parse_build(build_text)
    versions = verify_source_hashes(root, build)
    verify, empty, checked = parse_verify(verify_text)
    quality, times, original, arms = parse_time(time_text)
    micro = parse_micro(micro_text)
    load = parse_load(load_text)
    unit = parse_unit(unit_text)
    windows = sorted(verify)
    require(len(windows) == 2, "expected two windows")
    w0, w1 = windows
    sample = const["sample"]

    # Verify PASS and EMPTY records.
    total_sel = total_scores = 0
    for w in windows:
        v = verify[w]
        require(v["n"] > 0 and v["aux"] >= 0 and v["primary"] >= 0 and v["scores"] >= 0,
                "PASS counts")
        require(v["primary"] <= v["n"], "primary count")
        require(v["aux"] + v["primary"] > 0, "zero selections")
        require(checked.get(w) == list(range(1000, v["n"] + 1, 1000)), "CHECK cadence")
        total_sel += v["aux"] + v["primary"]
        total_scores += v["scores"]
        require(empty.get(w), "EMPTY rows missing")
        empty_counts = sum(x[3] for x in empty[w])
        require(empty_counts == v["n"] - v["primary"], "EMPTY total vs PASS")
        for q5, arm, nnew, count in empty[w]:
            require(q5 == 0 and re.fullmatch(r"[A-Za-z0-9_]+", arm), "EMPTY arm")
            require(nnew in (0, 100), "EMPTY returned length")
    for w in windows:
        rows = empty[w]
        require(sum(count for _, _, nnew, count in rows if nnew == 0) == quality[w]["empty"],
                "EMPTY rows vs QUALITY empty")

    require(f"实际两窗分别覆盖 {verify[w0]['n']:,} / {verify[w1]['n']:,} 个请求" in md,
            "request cover claim")
    require(f"主榜分别 {verify[w0]['primary']:,} / {verify[w1]['primary']:,} 次，"
            f"辅助 {verify[w0]['aux']:,} / {verify[w1]['aux']:,} 次" in md,
            "primary/aux claim")
    require(f"共 {total_sel:,} 次选择" in md, "total selection claim")
    require(f"两窗对比了 {verify[w0]['scores']:,} / {verify[w1]['scores']:,} 个排序模型分数" in md,
            "model score claim")
    filled = sum(count for w in windows for _, _, nnew, count in empty[w] if nnew == 100)
    require(filled == 2 and "补齐百位的两例" in md, "empty fallback examples")

    # Quality, request count, time and ARM arithmetic.
    require(set(quality) == set(windows), "QUALITY windows")
    for w in windows:
        q = quality[w]
        require(q["n"] == verify[w]["n"], "QUALITY n")
        require(0 <= q["coverage"] <= q["n"] and 0 <= q["empty"] <= q["n"], "QUALITY bounds")
    for (w, part, k), d in times.items():
        require(w in verify, "TIME unknown window")
        expected_n = verify[w]["n"] if part == "all" else sample
        require(d["n"] == expected_n, "TIME n mismatch")
        if k == 0:
            require(d["rel"] == 0.0 and d["lo"] == 0.0 and d["hi"] == 0.0, "TIME baseline")
        else:
            base = times[(w, part, 0)]
            expect = d["cpu"] / base["cpu"] - 1
            require(abs(d["rel"] - expect) <= 2e-6, "TIME rel arithmetic")
            require(d["lo"] <= d["rel"] <= d["hi"], "TIME CI order")
            require(d["prep"] <= d["cpu"] + 1e-6, "prep above cpu")
    for w in windows:
        require({k for (ww, part, k) in times if ww == w and part == "all"} == {0, 3},
                "all TIME keys")
        require({k for (ww, part, k) in times if ww == w and part == "subset"} == {0, 1, 2, 3, 4},
                "subset TIME keys")

    sum_n = sum(v["n"] for v in verify.values())
    time_total = 2 * sum_n + 3 * sample * len(windows)
    require(time_total == 28754, "time formal request arithmetic")
    require(f"总计 2 × {sum_n:,} + 3 × {sample * len(windows):,} = {time_total:,} 次正式请求" in md,
            "time formal request claim")

    table_rows = {}
    for w in windows:
        q = quality[w]
        b = times[(w, "all", 0)]
        d = times[(w, "all", 3)]
        nd, rc = f"{q['ndcg']:.6f}"[1:], f"{q['recall']:.6f}"[1:]
        table_rows[w] = (
            f"| t{w} | {b['cpu']:.3f} → {d['cpu']:.3f} | "
            f"{signed_pct(d['rel'])} {bracket_pct(d['lo'], d['hi'])} | "
            f"{b['p95']:.3f} → {d['p95']:.3f} | {nd} / {rc} | "
            f"{q['coverage']} / {q['empty']} |"
        )
        require(table_rows[w] in md, f"time table row t{w}")
        require(d["rel"] < 0 and d["lo"] < d["rel"], "all-window saving sign")
    require(times[(w0, "all", 3)]["lo"] < 0 < times[(w0, "all", 3)]["hi"],
            "expected t70 not significant")
    require(times[(w1, "all", 3)]["hi"] < 0, "expected t80 significant")

    # Subset decomposition.
    for w in windows:
        for k in (1, 2, 3):
            d = times[(w, "subset", k)]
            require(d["lo"] < 0 < d["hi"], f"subset k={k} CI not crossing zero")
    s1 = (times[(w0, "subset", 1)]["rel"], times[(w1, "subset", 1)]["rel"])
    s2 = (times[(w0, "subset", 2)]["rel"], times[(w1, "subset", 2)]["rel"])
    s3 = (times[(w0, "subset", 3)]["rel"], times[(w1, "subset", 3)]["rel"])
    sub_sentence = (
        f"单改主候选时 t{w0}/t{w1} 的 CPU 变化为 {signed_pct(s1[0])} / {signed_pct(s1[1])}，"
        f"单改辅助为 {signed_pct(s2[0])} / {signed_pct(s2[1])}，都不确定。"
        f"合用为 {signed_pct(s3[0])} / {signed_pct(s3[1])}，两窗子样本区间也均跨零"
    )
    require(sub_sentence in md, "subset sentence")

    # ORIGINAL 3 vs 4 and ARM claims.
    require(set(original) == set(windows), "ORIGINAL windows")
    for w in windows:
        o = original[w]
        base3 = times[(w, "subset", 3)]["cpu"]
        base4 = times[(w, "subset", 4)]["cpu"]
        expect = base3 / base4 - 1
        require(abs(o["rel"] - expect) <= 2e-6, "ORIGINAL rel arithmetic")
        require(o["lo"] <= o["rel"] <= o["hi"], "ORIGINAL CI order")
        require(o["rel"] < 0 and o["lo"] < 0 and o["hi"] < 0, "ORIGINAL interval")
    orig_sentence = (
        f"相同子样本中，流式加新选择器直接对原始引擎分别减少 "
        f"{abs(original[w0]['rel']) * 100:.2f}% 和 {abs(original[w1]['rel']) * 100:.2f}%"
    )
    require(orig_sentence in md, "ORIGINAL sentence")

    require(set(w for w, _ in arms) == set(windows), "ARM windows")
    for w in windows:
        require(sum(a["n"] for (ww, _), a in arms.items() if ww == w) == verify[w]["n"],
                "ARM counts sum")
    arm_names = {arm for _, arm in arms}
    require(arm_names == {"ST", "ALS25", "DS", "B", "ALS40"}, "ARM arm set changed")
    require(all(arm != "ALS40" for w, arm in arms if w == w0), "t70 ALS40 unexpected")
    for (w, arm), a in arms.items():
        expect = a["new"] / a["cpu"] - 1
        require(abs(a["rel"] - expect) <= 2e-6, f"ARM rel arithmetic {w} {arm}")
        require(a["lo"] <= a["rel"] <= a["hi"], f"ARM CI order {w} {arm}")
    for w in windows:
        a = arms[(w, "ALS25")]
        require(a["lo"] < 0 < a["hi"], f"ALS25 interval should cross zero t{w}")
    for arm_key in ("DS", "B"):
        for w in windows:
            a = arms[(w, arm_key)]
            require(a["rel"] < 0 and a["lo"] < 0 and a["hi"] < 0,
                    f"{arm_key} interval not below zero t{w}")
    for w in windows:
        a = arms[(w, "ST")]
        require(a["lo"] < 0 < a["hi"], f"ST interval should be uncertain t{w}")
    a40 = arms[(w1, "ALS40")]
    require(a40["n"] == 1, "t80 ALS40 count")
    require(a40["lo"] == a40["rel"] == a40["hi"], "t80 ALS40 single-user CI")
    arm_sentence = (
        f"t{w0} 与 t{w1} 的 DS 路径分别减少 {abs(arms[(w0, 'DS')]['rel']) * 100:.2f}% 和 "
        f"{abs(arms[(w1, 'DS')]['rel']) * 100:.2f}%，B 路径减少 "
        f"{abs(arms[(w0, 'B')]['rel']) * 100:.2f}% 和 {abs(arms[(w1, 'B')]['rel']) * 100:.2f}%，"
        "四个区间均不跨零。"
    )
    require(arm_sentence in md, "ARM DS/B sentence")
    require(f"t{w1} 的 ALS40 只有 {a40['n']} 人，不作推断" in md, "ALS40 note")
    require("四个区间均不跨零" in md and "ST 两窗都不确定" in md, "ARM uncertainty note")

    # Micro-selection table.
    channels = sorted({ch for _, ch in micro})
    require(channels == ["D", "S", "T", "W"], "micro channels")
    require(set(w for w, _ in micro) == set(windows), "micro windows")
    labels = {"W": "W 主榜", "D": "D 近邻", "S": "S ALS", "T": "T 标签"}
    for ch in ["W", "D", "S", "T"]:
        a, b = micro[(w0, ch)], micro[(w1, ch)]
        for w, d in ((w0, a), (w1, b)):
            require(d["n"] > 0 and d["cpu"] > 0 and d["heap"] > 0, f"micro values {w} {ch}")
            expect = d["heap"] / d["cpu"] - 1
            require(abs(d["rel"] - expect) <= 2e-6, f"micro rel arithmetic t{w} {ch}")
            require(d["lo"] <= d["rel"] <= d["hi"], f"micro CI order {w} {ch}")
            amort = (d["cpu"] - d["heap"]) * d["n"] / sample
            require(abs(d["amort"] - amort) <= 2e-6, f"micro amort arithmetic t{w} {ch}")
        row = (
            f"| {labels[ch]} | {a['n']} | {fmt3(a['cpu'])} → {fmt3(a['heap'])} "
            f"({signed_int_pct(a['rel'])}) | {b['n']} | {fmt3(b['cpu'])} → {fmt3(b['heap'])} "
            f"({signed_int_pct(b['rel'])}) |"
        )
        require(row in md, f"micro table row {ch}")
    neg_both = [ch for ch in channels
                if all(micro[(w, ch)]["lo"] < 0 and micro[(w, ch)]["hi"] < 0 for w in windows)]
    require(neg_both == ["S"], "only ALS should be negative in both windows")
    s70, s80 = micro[(w0, "S")], micro[(w1, "S")]
    micro_sentence = (
        f"唯一两窗区间都在零以下的是 ALS，分别为 "
        f"[{pct1(s70['lo'])}, {pct1(s70['hi'])}]、[{pct1(s80['lo'])}, {pct1(s80['hi'])}]。"
    )
    require(micro_sentence in md, "micro ALS sentence")
    require(f"每请求平均节省 {fmt3(s70['amort'])} / {fmt3(s80['amort'])} ms 的 ALS 选择时间" in md,
            "micro amortisation sentence")
    require(micro[(w0, "D")]["lo"] > 0 and "D 在 t70 有反向代价" in md, "D reverse cost")
    w80 = micro[(w1, "W")]
    require(w80["lo"] < 0 < w80["hi"], "W CI not wide")
    require(f"W 在 t{w1} 区间从 {pct1(w80['lo'])} 到 {pct1(w80['hi'])}" in md, "W interval sentence")
    require(micro[(w0, "T")]["lo"] < 0 < micro[(w0, "T")]["hi"], "T t70 should cross zero")
    require(micro[(w1, "T")]["hi"] < 0, "T t80 should be below zero")

    # Concurrent load table.
    reps = const["reps"]
    widths = sorted(set(const["widths"]))
    require(len(load) == reps * len(widths) * 2, "LOAD row count")
    require(set(load) == {(rep, width, mode) for rep in range(reps)
                          for width in widths for mode in (0, 1)}, "LOAD combinations")
    for rep in range(reps):
        for width in widths:
            for mode in (0, 1):
                d = load[(rep, width, mode)]
                require(d["n"] == sample, "LOAD n")
                require(d["thr"] > 0 and 0 < d["p50"] <= d["p95"] <= d["p99"], "LOAD values")
    total_formal = len(load) * sample
    require(f"{total_formal:,} 次正式请求均与原有流式实现的完整有序 ID 字节一致" in md,
            "LOAD formal request total")
    med = {}
    for width in widths:
        for mode in (0, 1):
            rows = [load[(rep, width, mode)] for rep in range(reps)]
            med[(width, mode)] = {
                key: statistics.median(r[key] for r in rows)
                for key in ("thr", "p50", "p95", "p99")
            }
    for width in widths:
        tb0, tb1 = med[(width, 0)], med[(width, 1)]
        wins = sum(load[(rep, width, 1)]["thr"] > load[(rep, width, 0)]["thr"]
                   for rep in range(reps))
        row = (
            f"| {width} | {tb0['thr']:.2f} → {tb1['thr']:.2f} | "
            f"{tb0['p50']:.3f} → {tb1['p50']:.3f} | "
            f"{tb0['p95']:.3f} → {tb1['p95']:.3f} | "
            f"{tb0['p99']:.3f} → {tb1['p99']:.3f} | {wins}/{reps} |"
        )
        require(row in md, f"LOAD table row width {width}")
    diff1 = med[(1, 1)]["thr"] / med[(1, 0)]["thr"] - 1
    up4 = med[(4, 1)]["thr"] / med[(4, 0)]["thr"] - 1
    drop4 = 1 - med[(4, 1)]["p95"] / med[(4, 0)]["p95"]
    require(f"单线程两组中位数相差 {signed_pct(diff1)}" in md, "single thread difference")
    require(f"四线程吞吐中位数提高 {up4 * 100:.2f}%" in md, "4-thread throughput claim")
    require(f"p95 下降 {drop4 * 100:.2f}%" in md, "4-thread p95 claim")
    rest = [load[(rep, 4, 1)]["thr"] / load[(rep, 4, 0)]["thr"] - 1
            for rep in range(1, reps)]
    require(f"余三轮配对吞吐仍提升 {min(rest) * 100:.1f}% 至 {max(rest) * 100:.1f}%" in md,
            "remaining rounds claim")
    require(f"每槽预热五条" in md and const["warmup"] == 5, "warmup note")
    require(med[(1, 1)]["thr"] < med[(1, 0)]["thr"] and med[(4, 1)]["thr"] > med[(4, 0)]["thr"],
            "median direction")

    # Unit log: 13 old + 5 select100 = 18.
    require(set(unit["blocks"]) == {"exact", "work", "allocation", "update", "select100"},
            "unit blocks")
    for name, b in unit["blocks"].items():
        require(b["ok"], f"unit block not OK {name}")
        expected = count_tests(root / "stability" / f"test_{name}.py")
        require(b["ran"] == expected, f"unit test count {name}")
    old = sum(unit["blocks"][k]["ran"] for k in ("exact", "work", "allocation", "update"))
    new = unit["blocks"]["select100"]["ran"]
    require(f"原 {old} 项也重跑通过" in md, "old test count claim")
    require(new == 5 and "五项新增单测" in md, "new test count claim")
    require(unit["rounding"] is not None, "rounding diagnostic missing")
    return {
        "windows": windows,
        "verify": verify,
        "empty": {f"{w}": v for w, v in empty.items()},
        "total_selections": total_sel,
        "total_model_scores": total_scores,
        "micro": {f"{w}:{ch}": v for (w, ch), v in micro.items()},
        "load_rows": len(load),
        "formal_requests": total_formal,
        "unit": unit,
        "build_versions": versions,
        "constants": const,
        "quality": quality,
        "times": {f"{k[0]}:{k[1]}:{k[2]}": v for k, v in times.items()},
        "arms": {f"{k[0]}:{k[1]}": v for k, v in arms.items()},
        "median_load": {f"{w}:{m}": v for (w, m), v in med.items()},
    }


if __name__ == "__main__":
    import json
    import sys
    root = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[1]
    print(json.dumps(audit(root), ensure_ascii=False, indent=1, sort_keys=True))
