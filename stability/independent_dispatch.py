"""Pure standard-library aggregate audit for stability/evidence/dispatch logs."""
from pathlib import Path
import ast
import hashlib
import json
import re

U_MINUS = "\u2212"


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def signed_pct(v):
    return ("+" if v >= 0 else U_MINUS) + f"{abs(v) * 100:.2f}%"


def bracket_pct(lo, hi):
    return f"[{signed_pct(lo)}, {signed_pct(hi)}]"


def unsigned_ci(lo, hi):
    return f"[{lo * 100:.2f}%, {hi * 100:.2f}%]"


def count_tests(path):
    return len(re.findall(r"^\s*def test_[A-Za-z0-9_]+\(\s*self", path.read_text(encoding="utf-8"), re.M))


def parse_build(text):
    hashes = {}
    for line in text.splitlines():
        m = re.match(r"^([0-9a-f]{64})  (.+)$", line.strip())
        if m:
            hashes[m.group(2)] = m.group(1)
    lines = [ln for ln in text.splitlines() if ln.strip()]
    return {"lines": lines, "hashes": hashes}


def parse_blocks(text):
    blocks = []
    cur = None
    for line in text.splitlines():
        m = re.search(r"Ran (\d+) tests? in", line)
        if m:
            cur = {"ran": int(m.group(1)), "ok": False}
            blocks.append(cur)
        elif cur is not None and line.strip() == "OK":
            cur["ok"] = True
    return blocks


def parse_display(text):
    return json.loads(text)


def parse_reference(text):
    pools, models, refs = {}, {}, {}
    for line in text.splitlines():
        p = line.split()
        if not p:
            continue
        if p[0] == "POOL":
            require(len(p) == 8, "POOL fields")
            w = int(p[1])
            require(w not in pools, "duplicate POOL")
            pools[w] = {"seed": int(p[2]), "n": int(p[3]), "inside": int(p[4]),
                        "union": int(p[5]), "pos": int(p[6]), "truth": int(p[7])}
        elif p[0] == "MODEL":
            require(len(p) == 5, "MODEL fields")
            w = int(p[1])
            require(w not in models, "duplicate MODEL")
            models[w] = {"len": int(p[2]), "pred_diff": int(p[3]), "top_diff": int(p[4])}
        elif p[0] == "REFERENCE":
            require(len(p) == 8, "REFERENCE fields")
            w, key, n = int(p[1]), p[2], int(p[3])
            require((w, key) not in refs, "duplicate REFERENCE")
            ndcg, recall, cov, empty = float(p[4]), float(p[5]), int(p[6]), int(p[7])
            refs[(w, key)] = {"n": n, "ndcg": ndcg, "recall": recall,
                              "coverage": cov, "empty": empty}
    return pools, models, refs


def parse_select_time(text):
    quality, arms = {}, {}
    for line in text.splitlines():
        p = line.split()
        if not p:
            continue
        if p[0] == "QUALITY":
            require(len(p) == 7, "select QUALITY fields")
            w = int(p[1])
            require(w not in quality, "duplicate select QUALITY")
            quality[w] = {"n": int(p[2]), "ndcg": float(p[3]), "recall": float(p[4]),
                          "coverage": int(p[5]), "empty": int(p[6])}
        elif p[0] == "ARM":
            require(len(p) >= 4, "select ARM fields")
            w, label, n = int(p[1]), p[2], int(p[3])
            arms.setdefault(w, {})
            require(label not in arms[w], "duplicate select ARM")
            arms[w][label] = n
    return quality, arms


def parse_paired(text):
    quality, samples, obs, pair, frozen, checks = {}, {}, {}, {}, {}, {}
    for line in text.splitlines():
        p = line.split()
        if not p:
            continue
        if p[0] == "CHECK":
            require(len(p) == 3, "CHECK fields")
            checks.setdefault(int(p[1]), []).append(int(p[2]))
        elif p[0] == "FROZEN":
            require(len(p) == 3, "FROZEN fields")
            w = int(p[1])
            require(w not in frozen, "duplicate FROZEN")
            frozen[w] = int(p[2])
        elif p[0] == "SAMPLE":
            require(len(p) == 5, "SAMPLE fields")
            w, ch, heap, n = int(p[1]), p[2], int(p[3]), int(p[4])
            require((w, ch, heap) not in samples, "duplicate SAMPLE")
            samples[(w, ch, heap)] = n
        elif p[0] == "QUALITY":
            require(len(p) == 7, "QUALITY fields")
            w = int(p[1])
            require(w not in quality, "duplicate QUALITY")
            quality[w] = {"n": int(p[2]), "ndcg": float(p[3]), "recall": float(p[4]),
                          "coverage": int(p[5]), "empty": int(p[6])}
        elif p[0] == "OBS":
            require(len(p) == 8, "OBS fields")
            w, label, mode = int(p[1]), p[2], p[4]
            key = (w, label, mode)
            require(key not in obs, "duplicate OBS")
            obs[key] = {"n": int(p[3]), "cpu": float(p[5]), "wall": float(p[6]),
                        "p95": float(p[7])}
        elif p[0] == "PAIR":
            require(len(p) == 8, "PAIR fields")
            w, label, num, den = int(p[1]), p[2], p[3], p[4]
            require((w, label, num, den) not in pair, "duplicate PAIR")
            rel, lo, hi = float(p[5]), float(p[6]), float(p[7])
            pair[(w, label, num, den)] = {"rel": rel, "lo": lo, "hi": hi}
    return quality, samples, obs, pair, frozen, checks


def grab(text, pattern, msg, flags=0, group=1):
    m = re.search(pattern, text, flags)
    require(m is not None, msg)
    return m.group(group)


def extract_constants(root):
    st = root / "stability"
    disp = (st / "dispatch.py").read_text(encoding="utf-8")
    bench = (st / "dispatch_bench.py").read_text(encoding="utf-8")
    probe = (st / "batch_probe.py").read_text(encoding="utf-8")
    m = re.search(r"MODES = \(([^)]*)\)", disp)
    require(m is not None, "MODES missing")
    modes = tuple(ast.literal_eval("(" + m.group(1) + ")"))
    threshold = int(grab(disp, r"len\(z\) < (\d+)", "dynamic threshold missing"))
    probes = int(grab(disp, r"len\(z\) // (\d+)\]\[:(\d+)\]", "probe formula missing", group=2))
    step = int(grab(disp, r"len\(z\) // (\d+)\]\[:(\d+)\]", "probe formula missing", group=1))
    require(probes == step == 64, "probe step changed")
    finite_min = int(grab(disp, r"np\.count_nonzero\(np\.isfinite\(sample\)\) >= (\d+)",
                          "finite probe rule missing"))
    sample = int(grab(bench, r"rng\.choice\(d\.n, (\d+), replace=False\)", "sample draw missing"))
    warm = int(grab(bench, r"for i in sample\[:(\d+)\]:", "warmup loop missing"))
    orders_m = re.search(r"orders = np\.array\((\[\[.*?\]\])\)", bench, re.S)
    require(orders_m is not None, "Latin orders missing")
    orders = ast.literal_eval(orders_m.group(1))
    frozen_m = re.search(r"FROZEN = (\{.*?\})", probe)
    require(frozen_m is not None, "FROZEN missing")
    frozen = ast.literal_eval(frozen_m.group(1))
    keys_m = re.search(r"KEYS = \(([^)]*)\)", probe)
    require(keys_m is not None, "KEYS missing")
    keys = tuple(v.strip().strip('"') for v in keys_m.group(1).split(","))
    return {"modes": modes, "threshold": threshold, "probes": probes,
            "finite_min": finite_min, "sample": sample, "warm": warm,
            "orders": orders, "frozen": frozen, "keys": keys}


def check_latin(orders):
    require(len(orders) == 4 and all(sorted(r) == [0, 1, 2, 3] for r in orders),
            "Latin rows invalid")
    for c in range(4):
        require(sorted(r[c] for r in orders) == [0, 1, 2, 3], "Latin columns invalid")
    seq = []
    for r in orders:
        seq.extend(zip(r, r[1:]))
    require(len(seq) == 12 and len(set(seq)) == 12 and
            set(seq) == {(a, b) for a in range(4) for b in range(4) if a != b},
            "Latin adjacency not balanced")


def check_sources(root, c):
    st = root / "stability"
    disp = (st / "dispatch.py").read_text(encoding="utf-8")
    bench = (st / "dispatch_bench.py").read_text(encoding="utf-8")
    run = (st / "dispatch_run.sh").read_text(encoding="utf-8")
    probe = (st / "batch_probe.py").read_text(encoding="utf-8")
    guard = (st / "display_guard.py").read_text(encoding="utf-8")
    timing = (st / "timing.py").read_text(encoding="utf-8")
    bridge = (st / "bridge.py").read_text(encoding="utf-8")
    bridge_check = (st / "bridge_check.py").read_text(encoding="utf-8")

    require(c["modes"] == ("base", "all", "als", "dynamic"), "MODES changed")
    require(c["threshold"] == 16384 and c["probes"] == 64 and c["finite_min"] == 8,
            "dynamic rule constants changed")
    require(c["sample"] == 512 and c["warm"] == 32, "sample/warmup changed")
    check_latin(c["orders"])
    require("if mode == \"base\":\n        return False" in disp, "base rule missing")
    require("if mode == \"all\":\n        return True" in disp, "all rule missing")
    require("if mode == \"als\":\n        return channel == \"S\"" in disp,
            "als rule changed")
    require("if mode != \"dynamic\":\n        raise ValueError(mode)" in disp,
            "invalid mode guard changed")
    require("sample = z[:: len(z) // 64][:64]" in disp, "probe formula changed")
    require("np.count_nonzero(np.isfinite(sample)) >= 8" in disp, "finite probe rule changed")
    require("x.flags.writeable = False" in disp, "freeze writeable guard missing")
    require("for obj in (e, e.d, e.d.seen, e.tag, e.prof, e.post):" in disp,
            "freeze object list changed")
    require("self.prepare = run.prepare if mode == \"all\" else request" in disp,
            "withS prepare selection changed")
    require("ids = self.select.aux(z) if heap else compact(z)" in disp,
            "pick selector boundary changed")
    require("if self.counts is not None:\n            self.counts[name, int(heap)] += 1\n            equal(ids, compact(z))" in disp,
            "audit counts/equality changed")
    require("if a == \"ST\":\n            return self.local(q)" in disp, "ST local path changed")
    require("if a in (\"DS\", \"B\"):\n            return self.expand(q, a)" in disp,
            "expand path changed")
    require("if a not in (\"ALS5\", \"ALS15\", \"ALS25\", \"ALS40\"):\n            raise ValueError(a)" in disp,
            "ALS arm guard changed")
    require("q = self.prepare(self.e, i, self.stream)\n        a = router(q[4], self.e.d.uid[i])" in disp,
            "serve router changed")
    require("arrays = freeze(e)" in bench and "engines = [Dispatch(v, m) for m in MODES]" in bench,
            "four-arm engine setup changed")
    require("audit = Dispatch(v, \"dynamic\", True)" in bench, "dynamic audit setup changed")
    require("sample = rng.choice(d.n, 512, replace=False)" in bench, "sample draw changed")
    require("stats = np.zeros((4, d.n, 2))" in bench, "stats shape changed")
    require("for i in sample[:32]:" in bench, "warmup loop changed")
    require("audit.counts.clear()" in bench, "audit counts not cleared")
    require("for j, i in enumerate(rng.permutation(d.n)):" in bench, "user order not shuffled")
    require("if j % 4 == 0:" in bench and "block = rng.permutation(4)[orders]" in bench
            and "for k in block[j % 4]:" in bench, "Latin block rotation changed")
    require("equal(z, ref)" in bench and "assert b == a" in bench, "output/action equality changed")
    require('np.testing.assert_array_equal(results[i, :10], arms["top"][i, ACTIONS.index(a)])' in bench,
            "top10 batch comparison changed")
    require("if i in extras:" in bench and "check(i)" in bench, "512 subset recheck changed")
    require('print("CHECK", w, j + 1' in bench, "CHECK cadence changed")
    require("assert all(not x.flags.writeable for x in arrays)" in bench, "final freeze check missing")
    require('print("FROZEN", w, len(arrays))' in bench, "FROZEN print missing")
    require('print("SAMPLE", w, channel, heap, n)' in bench, "SAMPLE print missing")
    require('("full", np.arange(d.n))' in bench and '("sample", sample)' in bench
            and '("withS", np.flatnonzero(routes != "ST"))' in bench, "labels changed")
    require("if len(ids) < 30:" in bench and "continue" in bench, "small group guard changed")
    require("for k, l in [(1, 0), (2, 0), (3, 0), (2, 1), (3, 1), (3, 2)]:" in bench,
            "PAIR comparison list changed")
    require("ci_ratio(x[k], x[l])" in bench, "PAIR bootstrap call changed")
    require("if not __debug__:" in bench and 'raise RuntimeError("assertions required")' in bench,
            "assertion guard missing")
    require("for win in (70, 80):" in bench, "window list changed")
    require("OPENBLAS_NUM_THREADS=1" in run and "OMP_NUM_THREADS=1" in run
            and "MKL_NUM_THREADS=1" in run, "thread env not pinned")
    require("g++ -shared -fPIC -O3 -std=c++17 -ffp-contract=off -fno-fast-math" in run
            and "-ffast-math" not in run, "build command flags changed")
    require("for name in select100 dispatch" in run, "test list changed")
    require("python3 -u stability/dispatch_bench.py" in run, "bench invocation changed")
    require("FROZEN = " in probe and "KEYS = " in probe, "frozen metadata missing")
    require("def freeze(e):" in disp, "freeze missing")
    require("def use_heap(mode, channel, z):" in disp, "use_heap missing")
    require("from batch_probe import FROZEN, KEYS" in guard, "guard import changed")
    require("def frozen_status" in guard and "def record" in guard, "guard metadata changed")
    require("file_digest" in guard and "sha256" in guard, "guard digest changed")
    require("if k in observed or int(n) != {70: 6299, 80: 6542}[int(win)]:" in guard,
            "guard denominator check changed")
    require("np.diff(uid) > 0" in guard, "guard audience order changed")
    require("observed.keys() != expected.keys()" in guard, "guard missing-row check changed")
    require("if actual != expected:" in guard, "guard fail-closed check changed")
    require("np.flatnonzero" not in timing and "for _ in range(20):" in timing
            and "size=(100, len(x))" in timing, "bootstrap size changed")
    require("rng = np.random.default_rng(113)" in timing
            and "np.quantile(v, [0.025, 0.975])" in timing, "bootstrap quantile changed")
    require("x[ix].mean(1) / y[ix].mean(1) - 1" in timing, "bootstrap ratio changed")
    require("self.flow.stream = Stream(root)" in bridge
            and "self.flow.select = Selector(root, verify=False)" in bridge,
            "bridge per-worker stream/selector changed")
    require("lgb.Booster(model_file=str(root / \"cross.txt\"))" in bridge,
            "bridge model handle changed")
    require("if not np.isfinite(b).all():" in bridge, "bridge finite guard missing")
    require("a = rr[:, 1] + rr[:, 2] + rr[:, 3] + 4 * rr[:, 0]" in bridge, "display A formula changed")
    require("front = learned[: 10 if n <= 20 else 6 if n <= 50 else 7]" in bridge,
            "display C prefix changed")
    require("ThreadPoolExecutor(4)" in bridge_check and "start = Barrier(4)" in bridge_check,
            "bridge thread setup changed")
    require("group = [DisplayWorker(v, root, m) for m in MODES]" in bridge_check,
            "bridge per-slot group changed")
    require("count += 1" in bridge_check and "if n != d.n * len(MODES)" in bridge_check,
            "bridge denominator check changed")
    require("any(x.flags.writeable for x in arrays)" in bridge_check, "bridge freeze check changed")
    require("equal(x, y[i, y[i] > 0])" in bridge_check, "bridge byte comparison changed")
    exact = (st / "exact.py").read_text(encoding="utf-8")
    selector = (st / "selector.py").read_text(encoding="utf-8")
    engine = (root / "adaptive" / "engine.py").read_text(encoding="utf-8")
    audit_md = (st / "DEEPSEEK_DISPATCH.md").read_text(encoding="utf-8")
    require("col = e.inv[like]" in exact and "ok = col >= 0" in exact,
            "W history map changed")
    require(exact.count("z = reduce(e.ease, ix, w)") == 1,
            "unconditional W reduce present")
    guard_at = exact.find("if ok.any():")
    reduce_at = exact.find("z = reduce(e.ease, ix, w)")
    top_at = exact.find("top = best(z)")
    require(guard_at >= 0 and 0 <= reduce_at and guard_at < reduce_at
            and guard_at < top_at, "W selection guard changed")
    require('    else:\n        primary = np.empty(0, "i4")\n'
            '        signal = np.empty(0, "f4")' in exact,
            "empty W branch missing")
    require("from exact import Live, Stream, equal, request, vector" in selector,
            "selector request source changed")
    require('Only "all" ever switches this channel' in disp
            and "if self.e.ease.shape != (10000, 10000):" in disp,
            "W main channel guard changed")
    require("col = self.inv[like]" in engine and "if ok.any():" in engine
            and 'z = np.einsum("i,ij->j", w, self.ease[col[ok]])' in engine,
            "engine W guard changed")
    for phrase in ("W 是 EASE 全库主向量", "S 是 Signed ALS",
                   "不是所有 12,841 个请求都执行 W 选择"):
        require(phrase in audit_md, f"W/S axis guard missing {phrase}")
    for bad in ("全库 S 主向量", "所有 12,841 个请求都使用", "都会先计算并选出完整 S 主向量"):
        require(bad not in audit_md, f"obsolete W/S phrase present: {bad}")


def check_plan(st, c, md):
    plan = (st / "DISPATCH-PLAN.md").read_text(encoding="utf-8")
    plan_phrases = [
        f"长度小于 {c['threshold']} 保留原逻辑",
        f"查看 {c['probes']} 个位置",
        f"至少 {c['finite_min']} 个有限分数",
        f"预热 {c['warm']} 人",
        f"随机抽 {c['sample']} 人",
        "每窗逐人配对均值比，bootstrap 2000 次",
        "少于 30 人仅报观察值",
        "95% 上界低于零",
        "p95 点估计不恶化超过 5%",
        "任何结果不同即停止",
    ]
    for phrase in plan_phrases:
        require(phrase in plan, f"plan missing {phrase}")
    report_phrases = [
        "测前约定",
        "四组动作与完整有序输出逐人逐字节相同",
        "不把此样本说成对旧引擎全量逐项复核",
        "OBS 为窗口、组、人数、版本",
        "PAIR 为窗口、组、分子、分母、均值比减一及两端分位数",
        "SAMPLE 中 1 表示动态选择堆，0 表示原逻辑",
        "FROZEN 为标为不可写的数组引用数量，不能保证原生代码无法写内存",
        "上轮 t70 收益区间包含零，不能抹去轮间波动",
        "故不再从已看过的两个窗口挑阈值",
        "未证明减少常驻内存、索引重建时间或线上队列延迟",
        "P4 C、P5 及发布权限不变",
    ]
    for phrase in report_phrases:
        require(phrase in md, f"report missing {phrase}")


def verify_source_hashes(root, build):
    hashes = build["hashes"]
    require(set(hashes) == {"stability/stream.cpp", "stability/select100.cpp",
                            "work/dispatch/stream.so", "work/dispatch/select100.so"},
            "build hash set changed")
    for rel in ("stability/stream.cpp", "stability/select100.cpp"):
        got = hashlib.sha256((root / rel).read_bytes()).hexdigest()
        require(hashes.get(rel) == got, f"source hash mismatch {rel}")
    for rel in ("work/dispatch/stream.so", "work/dispatch/select100.so"):
        require(re.fullmatch(r"[0-9a-f]{64}", hashes.get(rel, "")), f"so hash missing {rel}")
    lines = build["lines"]
    versions = [ln for ln in lines if re.fullmatch(r"\d+\.\d+\.\d+ \d+\.\d+\.\d+ \d+\.\d+\.\d+", ln)]
    require(len(versions) == 1, "environment versions missing")
    require(any(ln.startswith("g++") for ln in lines) and any(ln.strip() == "x86_64" for ln in lines),
            "compiler/arch missing")
    require(any(ln.startswith("model name") for ln in lines), "cpu metadata missing")
    cmds = [ln for ln in lines if ln.startswith("g++ -shared")]
    require(len(cmds) == 2 and all("-ffp-contract=off" in ln and "-fno-fast-math" in ln
                                   and "-O3" in ln and "-std=c++17" in ln for ln in cmds),
            "build command metadata changed")
    require("-ffast-math" not in "\n".join(lines), "fast-math present")
    return versions[0]


def audit(root):
    root = Path(root)
    st = root / "stability"
    logs = st / "evidence" / "dispatch"
    md = (st / "DISPATCH.md").read_text(encoding="utf-8")
    build_text = (logs / "build.log").read_text(encoding="utf-8")
    tests_text = (logs / "tests.log").read_text(encoding="utf-8")
    guard_text = (logs / "guard.log").read_text(encoding="utf-8")
    reference_text = (logs / "reference.log").read_text(encoding="utf-8")
    display = parse_display((logs / "display.json").read_text(encoding="utf-8"))
    paired_text = (logs / "paired.log").read_text(encoding="utf-8")
    select_text = (st / "evidence" / "select" / "time.log").read_text(encoding="utf-8")

    c = extract_constants(root)
    check_sources(root, c)
    check_plan(st, c, md)
    build = parse_build(build_text)
    versions = verify_source_hashes(root, build)

    blocks = parse_blocks(tests_text)
    require(len(blocks) == 2 and all(b["ok"] for b in blocks), "unit test blocks changed")
    t_select = count_tests(st / "test_select100.py")
    t_dispatch = count_tests(st / "test_dispatch.py")
    require(blocks[0]["ran"] == t_select and blocks[1]["ran"] == t_dispatch,
            "dispatch unit test count")
    gblocks = parse_blocks(guard_text)
    require(len(gblocks) == 1 and gblocks[0]["ok"]
            and gblocks[0]["ran"] == count_tests(st / "test_display_guard.py"),
            "display guard test count")
    require("CURRENT OK" in guard_text, "display guard current check missing")

    pools, models, refs = parse_reference(reference_text)
    require(set(pools) == {50, 70, 80} and set(models) == {70, 80}, "reference windows")
    require(set(w for w, _ in refs) == {70, 80}, "reference rows windows")
    for w in (70, 80):
        for key in "ABC":
            require((w, key) in refs, f"reference missing {w}{key}")
            require(refs[(w, key)]["n"] == pools[w]["n"], f"reference n {w}{key}")
        require(models[w]["len"] == pools[w]["union"], f"MODEL union mismatch {w}")
        require(models[w]["pred_diff"] == 0 and models[w]["top_diff"] == 0,
                f"model predictions differ {w}")
    require(pools[50]["union"] == 1321252, "t50 union reconstruction mismatch")
    require(sorted(c["frozen"]) == [70, 80], "FROZEN windows changed")
    expected_drift = []
    for w in sorted(c["frozen"]):
        for key, score in zip("ABC", c["frozen"][w]):
            if not abs(refs[(w, key)]["ndcg"] - score) <= 1e-7:
                expected_drift.append(f"{w}-{key}")
    require(expected_drift == ["70-B", "70-C", "80-B", "80-C"], "frozen drift derivation changed")
    require(f"FROZEN HOLD {' '.join(expected_drift)}" in guard_text, "guard frozen drift mismatch")

    require(display.get("schema") == 1 and display.get("seed") == 42, "display schema/seed changed")
    expected_files = {"roles/prices.txt", "work/ad/full.txt", "work/dispatch/cross.txt"}
    locs = {50: "work/early/50", 70: "work/70", 80: "work/80"}
    for w in (50, 70, 80):
        for k in c["keys"]:
            expected_files.add(f"{locs[w]}/{k}.npy")
    require(set(display.get("files", {})) == expected_files, "display file list changed")
    for p, h in display["files"].items():
        require(re.fullmatch(r"[0-9a-f]{64}", h), f"display hash format {p}")
    require(set(display.get("windows", {})) == {"70", "80"}, "display window keys changed")
    for w, h in display["windows"].items():
        require(re.fullmatch(r"[0-9a-f]{64}", h), f"display window hash {w}")

    quality, samples, obs, pair, frozen, checks = parse_paired(paired_text)
    windows = sorted(quality)
    require(windows == [70, 80], "paired windows")
    w0, w1 = windows
    for w in windows:
        q = quality[w]
        require(q["n"] == pools[w]["n"], f"QUALITY n {w}")
        require(q["n"] == (6299 if w == 70 else 6542), f"window denominator {w}")
        require(q["coverage"] > 0 and q["empty"] >= 0, f"QUALITY values {w}")
        require(checks.get(w) == list(range(1000, q["n"] + 1, 1000)), f"CHECK cadence {w}")
        require(frozen.get(w, 0) > 0 and frozen[w] == frozen[w0], f"FROZEN count {w}")
    report_quality = {
        70: f"| t70 | {quality[70]['n']} | .{int(round(quality[70]['ndcg'] * 1e8)):08d} | .{int(round(quality[70]['recall'] * 1e8)):08d} | {quality[70]['coverage']} | {quality[70]['empty']} |",
        80: f"| t80 | {quality[80]['n']} | .{int(round(quality[80]['ndcg'] * 1e8)):08d} | .{int(round(quality[80]['recall'] * 1e8)):08d} | {quality[80]['coverage']} | {quality[80]['empty']} |",
    }
    for w in windows:
        require(report_quality[w] in md, f"quality table row t{w}")

    squality, sarms = parse_select_time(select_text)
    require(set(squality) == set(windows), "select windows")
    for w in windows:
        require(quality[w] == squality[w], f"select QUALITY mismatch t{w}")

    mode_names = ("base", "all", "als", "dynamic")
    special = {"full", "sample", "withS"}
    route_base = ["ALS25", "B", "DS", "ST"]
    for w in windows:
        expected_labels = sorted(route_base + (["ALS40"] if w == 80 else []) + sorted(special))
        require(sorted({label for ww, label, _ in obs if ww == w}) == expected_labels,
                f"OBS labels t{w}")
    for w in windows:
        labels_w = sorted({label for ww, label, _ in obs if ww == w})
        for label in labels_w:
            for mode in mode_names:
                require((w, label, mode) in obs, f"OBS missing {w} {label} {mode}")
            ns = {obs[(w, label, m)]["n"] for m in mode_names}
            require(len(ns) == 1, f"OBS n differs {w} {label}")
    for w in windows:
        labels_w = sorted({label for ww, label, _ in obs if ww == w})
        routes = sorted({l for ww, l, _ in obs if ww == w and l not in special})
        require(set(routes) == set(sarms.get(w, {})), f"select ARM labels t{w}")
        for label in routes:
            require(obs[(w, label, "base")]["n"] == sarms[w][label],
                    f"select ARM count t{w} {label}")
        require(obs[(w, "full", "base")]["n"] == quality[w]["n"], f"full n {w}")
        require(obs[(w, "sample", "base")]["n"] == c["sample"], f"sample n {w}")
        route_sum = sum(obs[(w, label, "base")]["n"] for label in routes)
        require(route_sum == quality[w]["n"], f"route sum {w}")
        with_s = quality[w]["n"] - obs[(w, "ST", "base")]["n"]
        require(with_s == obs[(w, "withS", "base")]["n"], f"withS denominator {w}")
        require(with_s == ({70: 4584, 80: 4547}[w]), f"withS count {w}")
        if w == 80:
            require(obs[(w, "ALS40", "base")]["n"] == 1, "t80 ALS40 n")
        for label in labels_w:
            for m in mode_names:
                d = obs[(w, label, m)]
                require(d["cpu"] > 0 and d["wall"] > 0 and d["p95"] > 0,
                        f"OBS values {w} {label} {m}")
    for w in windows:
        labels_w = sorted({label for ww, label, _ in obs if ww == w})
        for label in labels_w:
            expected_pairs = []
            if obs[(w, label, "base")]["n"] >= 30:
                expected_pairs = [("all", "base"), ("als", "base"), ("dynamic", "base"),
                                  ("als", "all"), ("dynamic", "all"), ("dynamic", "als")]
            got_pairs = sorted((num, den) for (ww, ll, num, den) in pair if ww == w and ll == label)
            require(got_pairs == sorted(expected_pairs), f"PAIR set t{w} {label}")
    for (w, label, num, den), d in pair.items():
        x = obs[(w, label, num)]["cpu"]
        y = obs[(w, label, den)]["cpu"]
        expect = x / y - 1
        require(abs(d["rel"] - expect) <= 2e-6, f"PAIR rel arithmetic t{w} {label} {num}/{den}")
        require(d["lo"] <= d["rel"] <= d["hi"], f"PAIR CI order t{w} {label} {num}/{den}")

    mode_cn = {"base": "原方式", "all": "全通道", "als": "仅 ALS", "dynamic": "动态"}
    for w in windows:
        for m in mode_names:
            d = obs[(w, "full", m)]
            if m == "base":
                row = f"| t{w} | {mode_cn[m]} | {d['cpu']:.3f} | 基线 | {d['p95']:.3f} |"
            else:
                p = pair[(w, "full", m, "base")]
                row = (f"| t{w} | {mode_cn[m]} | {d['cpu']:.3f} | "
                       f"{signed_pct(p['rel'])} {bracket_pct(p['lo'], p['hi'])} | {d['p95']:.3f} |")
            require(row in md, f"time table row t{w} {m}")
        for m in ("all", "als", "dynamic"):
            p = pair[(w, "full", m, "base")]
            require(p["lo"] <= p["rel"] <= p["hi"], f"full CI {w} {m}")
    require(pair[(w0, "full", "all", "base")]["hi"] < 0 and pair[(w1, "full", "all", "base")]["hi"] < 0,
            "full all not below zero")
    for w in windows:
        base = obs[(w, "full", "base")]
        all_ = obs[(w, "full", "all")]
        require(all_["p95"] <= base["p95"] * 1.05, f"p95 regressed >5% {w}")
    require(pair[(w0, "full", "dynamic", "als")]["lo"] < 0 < pair[(w0, "full", "dynamic", "als")]["hi"]
            and pair[(w1, "full", "dynamic", "als")]["lo"] < 0 < pair[(w1, "full", "dynamic", "als")]["hi"],
            "dynamic vs als should be uncertain")
    require(pair[(w0, "sample", "als", "base")]["lo"] < 0 < pair[(w0, "sample", "als", "base")]["hi"]
            and pair[(w0, "sample", "dynamic", "base")]["lo"] < 0 < pair[(w0, "sample", "dynamic", "base")]["hi"]
            and pair[(w1, "sample", "als", "base")]["lo"] < 0 < pair[(w1, "sample", "als", "base")]["hi"]
            and pair[(w1, "sample", "dynamic", "base")]["lo"] < 0 < pair[(w1, "sample", "dynamic", "base")]["hi"],
            "sample other arms not uncertain")
    require("全通道满足本轮接入候选标准" in md, "dispatch decision claim")
    savings = (obs[(w0, "full", "base")]["cpu"] - obs[(w0, "full", "all")]["cpu"],
               obs[(w1, "full", "base")]["cpu"] - obs[(w1, "full", "all")]["cpu"])
    require(f"全通道平均每请求省 {savings[0]:.3f} / {savings[1]:.3f} ms" in md, "savings claim")
    als_slow = [pair[(w, "full", "als", "all")] for w in windows]
    dyn_slow = [pair[(w, "full", "dynamic", "all")] for w in windows]
    sentence = (
        "直接以全通道为分母，仅 ALS 多用 "
        f"{als_slow[0]['rel'] * 100:.2f}% {unsigned_ci(als_slow[0]['lo'], als_slow[0]['hi'])} / "
        f"{als_slow[1]['rel'] * 100:.2f}% {unsigned_ci(als_slow[1]['lo'], als_slow[1]['hi'])}，"
        "动态多用 "
        f"{dyn_slow[0]['rel'] * 100:.2f}% {unsigned_ci(dyn_slow[0]['lo'], dyn_slow[0]['hi'])} / "
        f"{dyn_slow[1]['rel'] * 100:.2f}% {unsigned_ci(dyn_slow[1]['lo'], dyn_slow[1]['hi'])}。"
    )
    require(sentence in md, "direct-to-all sentence")
    sample_all = [pair[(w, "sample", "all", "base")]["rel"] for w in windows]
    require(f"512 人子样本里全通道相对原方式为 {signed_pct(sample_all[0])} / {signed_pct(sample_all[1])}，"
            "另两种策略两窗区间均跨零。" in md, "sample claim")
    with_n = [obs[(w, "withS", "base")]["n"] for w in windows]
    require(f"当前两窗真正使用全库 S 的请求为 {with_n[0]} / {with_n[1]}，含 ALS 补尾、DS 和 B。" in md,
            "withS count sentence")
    with_als = [pair[(w, "withS", "als", "base")] for w in windows]
    require(with_als[0]["lo"] < with_als[0]["rel"] < with_als[0]["hi"] < 0
            and with_als[1]["lo"] < 0 < with_als[1]["hi"], "withS ALS interval assertion")
    require(f"单换 ALS 的 CPU 变化为 {signed_pct(with_als[0]['rel'])} / {signed_pct(with_als[1]['rel'])}，第二窗区间跨零。" in md,
            "withS ALS sentence")

    def dynamic_pair(w, ch):
        heap1 = samples.get((w, ch, 1), 0)
        total = samples.get((w, ch, 0), 0) + heap1
        return f"{heap1}/{total}"
    s70 = [dynamic_pair(w0, ch) for ch in "DST"]
    s80 = [dynamic_pair(w1, ch) for ch in "DST"]
    require(f"样本中 D 用堆 {s70[0]} 和 {s80[0]} 次，S 为 {s70[1]} 和 {s80[1]}，T 为 {s70[2]} 和 {s80[2]}。" in md,
            "dynamic SAMPLE sentence")
    require("D 用堆 31/304 和 12/273" in md and "S 为 375/375 和 343/344" in md
            and "T 为 204/204 和 179/180" in md, "dynamic SAMPLE expected values")
    total_requests = sum(quality[w]["n"] for w in windows) * 4
    require(total_requests == 51364, "formal request arithmetic")
    require(f"{total_requests:,} 次正式请求 = {sum(quality[w]['n'] for w in windows):,} 个窗口内请求 × 4 个版本" in md,
            "formal request claim")
    require("每窗预热 32 人" in md, "warmup claim")
    require("区间为同窗逐人配对 bootstrap 2,000 次" in md, "bootstrap claim")
    require("每窗 512 人额外对原 Live 独立重算并核对动态选择的辅助向量" in md, "512 subset claim")
    return {
        "windows": windows,
        "quality": quality,
        "obs_rows": len(obs),
        "pair_rows": len(pair),
        "samples": {f"{k[0]}:{k[1]}:{k[2]}": v for k, v in samples.items()},
        "frozen": frozen,
        "formal_requests": total_requests,
        "frozen_drift": expected_drift,
        "build_versions": versions,
        "constants": c,
        "reference": {f"{k[0]}:{k[1]}": v for k, v in refs.items()},
        "models": models,
        "display_files": len(display["files"]),
        "arm_counts": {str(w): sarms[w] for w in windows},
        "w_axis": {"main": "EASE", "aux": "Signed ALS", "guard": "ok.any()"},
    }


if __name__ == "__main__":
    import sys
    root = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[1]
    print(json.dumps(audit(root), ensure_ascii=False, indent=1, sort_keys=True))
