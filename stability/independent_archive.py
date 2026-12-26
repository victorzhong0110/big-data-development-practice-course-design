"""Pure standard-library aggregate audit for stability/evidence/dispatch archive logs."""
from pathlib import Path
import ast
import hashlib
import json
import re


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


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
            refs[(w, key)] = {"n": n, "ndcg": float(p[4]), "recall": float(p[5]),
                              "coverage": int(p[6]), "empty": int(p[7])}
    return pools, models, refs


def parse_paired_light(text):
    quality, frozen = {}, {}
    for line in text.splitlines():
        p = line.split()
        if not p:
            continue
        if p[0] == "QUALITY":
            require(len(p) == 7, "QUALITY fields")
            w = int(p[1])
            require(w not in quality, "duplicate QUALITY")
            quality[w] = {"n": int(p[2]), "ndcg": float(p[3]), "recall": float(p[4]),
                          "coverage": int(p[5]), "empty": int(p[6])}
        elif p[0] == "FROZEN":
            require(len(p) == 3, "FROZEN fields")
            w = int(p[1])
            require(w not in frozen, "duplicate FROZEN")
            frozen[w] = int(p[2])
    return quality, frozen


def parse_order(text):
    profile = None
    orders = {}
    for line in text.splitlines():
        p = line.split()
        if not p:
            continue
        if p[0] == "PROFILE":
            require(profile is None and len(p) == 4, "PROFILE fields")
            require(p[2] in ("False", "True") and p[3] in ("False", "True"), "PROFILE flags")
            profile = {"n": int(p[1]), "source_sorted": p[2] == "True", "ordered_sorted": p[3] == "True"}
        elif p[0] == "ORDER":
            require(len(p) == 5, "ORDER fields")
            k = int(p[1])
            require(k in (0, 1, 2) and k not in orders, "ORDER key")
            orders[k] = [int(x) for x in p[2:]]
    require(profile is not None and set(orders) == {0, 1, 2}, "ORDER completeness")
    return profile, orders


def parse_influence(text):
    edits, impacts, residuals, pools, fits = {}, {}, {}, [], []
    last_pool50 = None
    for line in text.splitlines():
        p = line.split()
        if not p:
            continue
        if p[0] == "POOL":
            require(len(p) == 8, "influence POOL fields")
            row = {"w": int(p[1]), "seed": int(p[2]), "n": int(p[3]), "inside": int(p[4]),
                   "union": int(p[5]), "pos": int(p[6]), "truth": int(p[7])}
            pools.append(row)
            if row["w"] == 50:
                last_pool50 = row["union"]
        elif p[0] == "EDIT":
            require(len(p) == 5 and last_pool50 is not None, "influence EDIT fields")
            label = p[1]
            require(label not in edits, "duplicate EDIT")
            edits[label] = {"users": int(p[2]), "entries": int(p[3]),
                            "rows": int(p[4]), "union": last_pool50}
        elif p[0] == "FIT":
            require(len(p) >= 3, "influence FIT fields")
            fits.append(p[1:])
        elif p[0] == "IMPACT":
            require(len(p) == 9, "IMPACT fields")
            w, label, key = int(p[1]), p[2], p[3]
            require((w, label, key) not in impacts, "duplicate IMPACT")
            impacts[(w, label, key)] = {"n": int(p[4]), "ordered": int(p[5]),
                                        "set": int(p[6]), "first": int(p[7]),
                                        "ndcg": float(p[8])}
        elif p[0] == "RESIDUAL":
            require(len(p) == 4, "RESIDUAL fields")
            w, key = int(p[1]), p[2]
            require((w, key) not in residuals, "duplicate RESIDUAL")
            residuals[(w, key)] = int(p[3])
    require(set(edits) == {"one", "order", "both"}, "EDIT labels")
    return {"edits": edits, "impacts": impacts, "residuals": residuals,
            "pools": pools, "fits": fits}


def parse_archive_log(text):
    rows, drift, pools, fits, other = {}, {}, [], [], []
    for line in text.splitlines():
        p = line.split()
        if not p:
            continue
        if p[0] == "ARCHIVE":
            require(len(p) == 8, "ARCHIVE fields")
            label, key, depth = p[1], p[2], int(p[3])
            require((label, key, depth) not in rows, "duplicate ARCHIVE")
            rows[(label, key, depth)] = {"n": int(p[4]), "ordered": int(p[5]),
                                         "set": int(p[6]), "first": int(p[7])}
        elif p[0] == "DRIFT":
            require(len(p) == 6, "DRIFT fields")
            w, key = int(p[1]), p[2]
            require((w, key) not in drift, "duplicate DRIFT")
            drift[(w, key)] = [int(x) for x in p[3:]]
        elif p[0] == "POOL":
            require(len(p) == 8, "archive POOL fields")
            pools.append({"w": int(p[1]), "seed": int(p[2]), "n": int(p[3]),
                          "inside": int(p[4]), "union": int(p[5]), "pos": int(p[6]), "truth": int(p[7])})
        elif p[0] == "FIT":
            fits.append(p[1:])
        else:
            other.append(p)
    return {"rows": rows, "drift": drift, "pools": pools, "fits": fits, "other": other}


def parse_visible(text):
    rows, channels, pools = {}, {}, []
    visible = None
    unexplained = None
    for line in text.splitlines():
        p = line.split()
        if not p:
            continue
        if p[0] == "ARCHIVE":
            require(len(p) == 8 and p[1] == "legacy", "visible ARCHIVE fields")
            key, depth = p[2], int(p[3])
            require((key, depth) not in rows, "duplicate visible ARCHIVE")
            rows[(key, depth)] = {"n": int(p[4]), "ordered": int(p[5]),
                                  "set": int(p[6]), "first": int(p[7])}
        elif p[0] == "VISIBLE":
            require(len(p) == 4 and visible is None, "VISIBLE fields")
            visible = {"users": int(p[1]), "items": int(p[2]), "missing": int(p[3])}
        elif p[0] == "CHANNEL":
            require(len(p) == 6, "CHANNEL fields")
            key = p[1]
            require(key not in channels, "duplicate CHANNEL")
            channels[key] = {"total": int(p[2]), "users": int(p[3]),
                             "a_overlap": int(p[4]), "b_overlap": int(p[5])}
        elif p[0] == "UNEXPLAINED":
            require(len(p) == 3 and unexplained is None, "UNEXPLAINED fields")
            unexplained = [int(p[1]), int(p[2])]
        elif p[0] == "POOL":
            require(len(p) == 8, "visible POOL fields")
            pools.append({"w": int(p[1]), "seed": int(p[2]), "n": int(p[3]),
                          "inside": int(p[4]), "union": int(p[5]), "pos": int(p[6]), "truth": int(p[7])})
    require(visible is not None and unexplained is not None, "visible summary missing")
    return {"rows": rows, "visible": visible, "channels": channels,
            "unexplained": unexplained, "pools": pools}


def parse_legacy(text):
    rows, pools, metrics, fits = {}, [], {}, []
    match = None
    for line in text.splitlines():
        p = line.split()
        if not p:
            continue
        if p[0] == "LEGACY":
            require(len(p) == 6, "LEGACY fields")
            w, key = int(p[1]), p[2]
            require((w, key) not in rows, "duplicate LEGACY")
            rows[(w, key)] = [int(x) for x in p[3:]]
        elif p[0] == "POOL":
            require(len(p) == 8, "legacy POOL fields")
            pools.append({"w": int(p[1]), "seed": int(p[2]), "n": int(p[3]),
                          "inside": int(p[4]), "union": int(p[5]), "pos": int(p[6]), "truth": int(p[7])})
        elif p[0] == "FIT":
            fits.append(p[1:])
        elif p[0] == "MATCH":
            require(match is None, "duplicate MATCH")
            match = p[1:]
        elif p[0] == "METRIC":
            require(len(p) == 3, "METRIC fields")
            metrics[p[1]] = float(p[2])
    require(match is not None, "MATCH missing")
    return {"rows": rows, "pools": pools, "metrics": metrics, "match": match, "fits": fits}


def parse_threads(text):
    target = None
    rows = {}
    for line in text.splitlines():
        p = line.split()
        if not p:
            continue
        if p[0] == "TARGET":
            require(len(p) == 2 and target is None, "TARGET fields")
            target = int(p[1])
        elif p[0] == "THREADS":
            require(len(p) == 4, "THREADS fields")
            n = int(p[1])
            require(n not in rows and re.fullmatch(r"[0-9a-f]{64}", p[2]), "THREADS row")
            rows[n] = {"digest": p[2], "misses": int(p[3])}
        elif p[0] == "CONFIRM":
            raise ValueError("unexpected CONFIRM in threads log")
    require(target is not None and set(rows) == {1, 2, 3, 4, 8}, "THREADS completeness")
    return {"target": target, "rows": rows}


def parse_probe(text):
    drift, transfer, pools, fits, train_set, other = {}, {}, [], [], None, []
    for line in text.splitlines():
        p = line.split()
        if not p:
            continue
        if p[0] == "DRIFT":
            require(len(p) == 6, "probe DRIFT fields")
            w, key = int(p[1]), p[2]
            require((w, key) not in drift, "duplicate probe DRIFT")
            drift[(w, key)] = [int(x) for x in p[3:]]
        elif p[0] == "POOL":
            require(len(p) == 8, "probe POOL fields")
            pools.append({"w": int(p[1]), "seed": int(p[2]), "n": int(p[3]),
                          "inside": int(p[4]), "union": int(p[5]), "pos": int(p[6]), "truth": int(p[7])})
        elif p[0] == "FIT":
            fits.append(p[1:])
        elif p[0] == "TRAIN_SET":
            require(len(p) == 3 and train_set is None, "TRAIN_SET fields")
            train_set = {"label": p[1], "rows": int(p[2])}
        elif p[0] == "TRANSFER":
            require(len(p) == 7, "TRANSFER fields")
            w, label = int(p[1]), p[2]
            require((w, label) not in transfer, "duplicate TRANSFER")
            transfer[(w, label)] = {"metrics": [float(x) for x in p[3:6]], "match": int(p[6])}
        else:
            other.append(p)
    return {"drift": drift, "transfer": transfer, "pools": pools, "fits": fits,
            "train_set": train_set, "other": other}


def parse_bridge(text):
    rows = {}
    for line in text.splitlines():
        p = line.split()
        if not p:
            continue
        require(p[0] == "BRIDGE" and len(p) == 5, "BRIDGE fields")
        w = int(p[1])
        require(w not in rows, "duplicate BRIDGE")
        rows[w] = {"n": int(p[2]), "calls": int(p[3]), "arrays": int(p[4])}
    require(set(rows) == {70, 80}, "BRIDGE windows")
    return rows


def parse_frozen_from_source(source):
    m = re.search(r"FROZEN = (\{.*?\})", source)
    require(m is not None, "FROZEN missing")
    return ast.literal_eval(m.group(1))


def fmt8(v):
    s = f"{v:.8f}"
    return s[1:] if s.startswith("0.") else s


def fmt7(v):
    s = f"{v:.7f}"
    return s[1:] if s.startswith("0.") else s


def check_sources(root):
    st = root / "stability"
    order = (st / "tag_order.py").read_text(encoding="utf-8")
    infl = (st / "tag_influence.py").read_text(encoding="utf-8")
    arch = (st / "archive_check.py").read_text(encoding="utf-8")
    guard = (st / "archive_guard.py").read_text(encoding="utf-8")
    legacy = (st / "legacy_check.py").read_text(encoding="utf-8")
    vis = (st / "visible_drift.py").read_text(encoding="utf-8")
    thr = (st / "ease_threads.py").read_text(encoding="utf-8")
    bridge = (st / "bridge.py").read_text(encoding="utf-8")
    bcheck = (st / "bridge_check.py").read_text(encoding="utf-8")
    bref = (st / "bridge_reference.py").read_text(encoding="utf-8")
    display = (st / "display_guard.py").read_text(encoding="utf-8")
    run = (st / "bridge_run.sh").read_text(encoding="utf-8")

    for snippet, msg in [
        ("ordered = source.copy()", "tag_order sorted copy"),
        ("ordered.sort_indices()", "tag_order sort_indices"),
        ("np.testing.assert_array_equal(getattr(ordered, key), getattr(e.prof, key))",
         "tag_order profile equality"),
        ('print("PROFILE", d.n, source.has_sorted_indices, ordered.has_sorted_indices)',
         "tag_order PROFILE"),
        ("[(scores[0], scores[1]), (scores[1], live), (scores[0], live)]", "tag_order pairs"),
        ("int((a != b).sum()), int(changed.sum()), int(membership.sum())", "tag_order ORDER fields"),
        ('np.save(root / "unsorted50.npy", scores[0])', "tag_order unsorted save"),
    ]:
        require(snippet in order, msg)
    for snippet, msg in [
        ("if changed.sum() != 6 or swap.sum() != 1 or (a[swap] != b[swap]).sum() != 1:",
         "tag_influence perturbation guard"),
        ('for label, mask in [("one", swap), ("order", changed & ~swap), ("both", changed)]:',
         "tag_influence three-way edits"),
        ('np.testing.assert_array_equal(d.uid, z["uid"])', "tag_influence audience check"),
        ('fixed = z["a"][:, :10]', "tag_influence fixed list"),
        ('old = z["b"][:, :10]', "tag_influence old B list"),
        ('prev = z["c"]', "tag_influence old C list"),
        ("k = np.select([d.cnt <= 20, d.cnt <= 50], [10, 6], default=7)", "tag_influence quota"),
        ("top = v.order(m.predict(v.features, num_threads=1), v.masks[0])[:, :10]",
         "tag_influence top10"),
        ("c[ix] = splice(top[ix], fixed[ix], j)", "tag_influence C splice"),
        ('for key, x, y in [("B", top, old), ("C", c, prev)]:', "tag_influence keys"),
        ("round(d.metrics(x)[0].mean(), 8)", "tag_influence NDCG print"),
        ("int((tops[\"one\", key] != tops[\"both\", key]).any(1).sum())",
         "tag_influence residual"),
    ]:
        require(snippet in infl, msg)
    for snippet, msg in [
        ('<script id="data" type="application/octet-stream">', "archive page marker"),
        ("base64.b64decode(data.strip(), validate=True)", "archive base64 read"),
        ("gzip.decompress", "archive gzip read"),
        ('out = [np.full((len(profiles), n), -1, "i4") for n in (30, 30, 10)]',
         "archive visible depths"),
        ('np.testing.assert_array_equal([p[0] for p in profiles], refs["uid"])',
         "archive audience order"),
        ("if 1 <= rank <= 30:", "archive rank range"),
        ("out[2][i, : len(p[-1])] = p[-1]", "archive C copy"),
        ("int((a != b).any(1).sum())", "archive compare ordered"),
        ("int((np.sort(a) != np.sort(b)).any(1).sum())", "archive compare set"),
        ("int((a[:, 0] != b[:, 0]).sum())", "archive compare first"),
    ]:
        require(snippet in arch, msg)
    require("subprocess" not in arch and "exec(" not in arch and "eval(" not in arch,
            "archive script must not execute page")
    for snippet, msg in [
        ("n = 6542", "archive guard denominator"),
        ('for name, x, k in zip("ABC", lists, (30, 30, 10), strict=True):',
         "archive guard depths"),
        ('if uid.shape != (n,) or uid.dtype.kind != "i" or not np.all(np.diff(uid) > 0):',
         "archive guard audience"),
        ('if x.ndim != 2 or x.shape[0] != n or x.shape[1] < k or x.dtype.kind != "i":',
         "archive guard shape"),
        ('h = hashlib.sha256(uid.astype("<i8", copy=False).tobytes())', "archive guard uid hash"),
        ('h.update(x[:, :k].astype("<i8", copy=False).tobytes())', "archive guard list hash"),
        ('raise ValueError("ordered list mismatch " + " ".join(changed))',
         "archive guard mismatch message"),
        ('Path("stability/evidence/dispatch/archive.json").read_text()',
         "archive guard fingerprint path"),
    ]:
        require(snippet in guard, msg)
    for snippet, msg in [
        ("for w in (50, 80):", "legacy scan windows"),
        ('m = Window(root / "50", 42).fit("cross")', "legacy fit t50"),
        ('v = Window(root / "80", 42)', "legacy t80 window"),
        ("lists = predict(v, m)", "legacy predict"),
        ('print("MATCH", *[k for k in "ABC" if actual[k] == expected[k]], flush=True)',
         "legacy MATCH print"),
        ('print("METRIC", name, round(v.d.metrics(x)[0].mean(), 7))',
         "legacy METRIC print"),
        ('if actual != expected:', "legacy inequality check"),
        ('raise ValueError("archived visible lists differ")', "legacy fail closed"),
    ]:
        require(snippet in legacy, msg)
    for snippet, msg in [
        ("changed = np.column_stack(", "visible changed matrix"),
        ('(a[:, :30] != old[0]).any(1), (b[:, :30] != old[1]).any(1)', "visible top30 comparison"),
        ('print("VISIBLE", len(rows), sum(len(p[-2]) for p in rows), missing)',
         "visible count print"),
        ('"CHANNEL",', "visible CHANNEL print"),
        ("delta[:, j].sum(),", "visible CHANNEL total"),
        ("int((delta[:, j] > 0).sum()),", "visible CHANNEL users"),
        ("*((delta[:, j, None] > 0) & changed).sum(0),", "visible CHANNEL overlap"),
        ('print("UNEXPLAINED", *((delta.sum(1)[:, None] == 0) & changed).sum(0))',
         "visible UNEXPLAINED print"),
    ]:
        require(snippet in vis, msg)
    for snippet, msg in [
        ('print("TARGET", len(sample), flush=True)', "threads TARGET print"),
        ("for n in (1, 2, 3, 4, 8):", "threads thread list"),
        ('with threadpool_limits(limits=n, user_api="blas"):', "threads BLAS limit"),
        ('table = g.copy(order="F")', "threads matrix copy"),
        ('table, info = spotrf(table, lower=True, overwrite_a=True, clean=False)',
         "threads Cholesky"),
        ('table, info = spotri(table, lower=True, overwrite_c=True)', "threads inverse"),
        ('print("THREADS", n, digest, misses, flush=True)', "threads THREADS print"),
        ('if misses == 0 and digest not in emitted:', "threads CONFIRM guard"),
        ('"CONFIRM",', "threads CONFIRM print"),
        ('*[k for k in "ABC" if sig[k] == expected[k]],', "threads CONFIRM keys"),
    ]:
        require(snippet in thr, msg)
    for snippet, msg in [
        ('model = Window(loc(50), 42).fit("cross")', "bridge reference fit"),
        ('lgb.Booster(model_file="work/ad/full.txt")', "bridge reference old model"),
        ('pred = model.predict(v.features, num_threads=3)', "bridge reference predict"),
        ('"MODEL",', "bridge reference MODEL print"),
        ('"REFERENCE",', "bridge reference REFERENCE print"),
        ('np.savez(root / f"reference{w}.npz", uid=d.uid, a=a, b=b, c=c)',
         "bridge reference save"),
    ]:
        require(snippet in bref, msg)
    for snippet, msg in [
        ('self.flow.stream = Stream(root)', "bridge per-worker stream"),
        ('self.flow.select = Selector(root, verify=False)', "bridge per-worker selector"),
        ('lgb.Booster(model_file=str(root / "cross.txt"))', "bridge worker model"),
        ('a = rr[:, 1] + rr[:, 2] + rr[:, 3] + 4 * rr[:, 0]', "bridge A formula"),
        ('front = learned[: 10 if n <= 20 else 6 if n <= 50 else 7]', "bridge C prefix"),
        ('if not np.isfinite(b).all():', "bridge finite guard"),
    ]:
        require(snippet in bridge, msg)
    for snippet, msg in [
        ('ThreadPoolExecutor(4)', "bridge thread pool"),
        ('start = Barrier(4)', "bridge barrier"),
        ('group = [DisplayWorker(v, root, m) for m in MODES]', "bridge per-slot workers"),
        ('count += 1', "bridge call count"),
        ('if n != d.n * len(MODES) or any(x.flags.writeable for x in arrays):',
         "bridge denominator/freeze check"),
        ('equal(x, y[i, y[i] > 0])', "bridge byte check"),
    ]:
        require(snippet in bcheck, msg)
    require("from batch_probe import FROZEN, KEYS" in display, "display guard import")
    require('Path("stability/evidence/dispatch/display.json").read_text()' in display,
            "display guard research fingerprint path")
    require("np.diff(uid) > 0" in display and "observed.keys() != expected.keys()" in display,
            "display guard audience/coverage")
    require("python3 -u stability/bridge_reference.py" in run
            and "python3 -u stability/bridge_check.py" in run
            and "python3 -u stability/batch_probe.py" in run, "bridge_run sequence")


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
    cmds = [ln for ln in lines if ln.startswith("g++ -shared")]
    require(len(cmds) == 2 and all("-ffp-contract=off" in ln and "-fno-fast-math" in ln
                                   and "-O3" in ln and "-std=c++17" in ln for ln in cmds),
            "build command metadata changed")
    require("-ffast-math" not in "\n".join(lines), "fast-math present")
    return versions[0]


def audit(root):
    root = Path(root)
    st = root / "stability"
    ev = st / "evidence" / "dispatch"
    md = (st / "BRIDGE.md").read_text(encoding="utf-8")
    order_text = (ev / "order.log").read_text(encoding="utf-8")
    influence_text = (ev / "influence.log").read_text(encoding="utf-8")
    archive_text = (ev / "archive.log").read_text(encoding="utf-8")
    visible_text = (ev / "visible.log").read_text(encoding="utf-8")
    legacy_text = (ev / "legacy.log").read_text(encoding="utf-8")
    threads_text = (ev / "threads.log").read_text(encoding="utf-8")
    probe_text = (ev / "probe.log").read_text(encoding="utf-8")
    bridge_text = (ev / "bridge.log").read_text(encoding="utf-8")
    guard_text = (ev / "guard.log").read_text(encoding="utf-8")
    guard_archive_text = (ev / "guard_archive.log").read_text(encoding="utf-8")
    reference_text = (ev / "reference.log").read_text(encoding="utf-8")
    paired_text = (ev / "paired.log").read_text(encoding="utf-8")
    tests_text = (ev / "tests.log").read_text(encoding="utf-8")
    build_text = (ev / "build.log").read_text(encoding="utf-8")
    archive_fp_text = (ev / "archive.json").read_text(encoding="utf-8")
    display_text = (ev / "display.json").read_text(encoding="utf-8")

    check_sources(root)
    build = parse_build(build_text)
    versions = verify_source_hashes(root, build)

    for pattern in ("*.npy", "*.npz", "*.html"):
        require(not list(st.rglob(pattern)), f"private payload present {pattern}")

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
    batch_source = (st / "batch_probe.py").read_text(encoding="utf-8")
    frozen_src = parse_frozen_from_source(batch_source)
    require(set(frozen_src) == {70, 80}, "FROZEN windows")
    quality, paired_frozen = parse_paired_light(paired_text)
    require(sorted(quality) == [70, 80], "paired quality windows")
    for w in (70, 80):
        require(quality[w]["n"] == pools[w]["n"], f"paired n {w}")
        require(paired_frozen.get(w) == 32, f"paired FROZEN {w}")

    blocks = parse_blocks(tests_text)
    require(len(blocks) == 2 and all(b["ok"] for b in blocks), "tests blocks changed")
    require(blocks[0]["ran"] == count_tests(st / "test_select100.py")
            and blocks[1]["ran"] == count_tests(st / "test_dispatch.py"),
            "dispatch unit test count")
    gblocks = parse_blocks(guard_text)
    require(len(gblocks) == 1 and gblocks[0]["ok"]
            and gblocks[0]["ran"] == count_tests(st / "test_display_guard.py"),
            "display guard test count")
    require("CURRENT OK" in guard_text, "display guard current check missing")
    agblocks = parse_blocks(guard_archive_text)
    require(len(agblocks) == 1 and agblocks[0]["ok"]
            and agblocks[0]["ran"] == count_tests(st / "test_archive_guard.py"),
            "archive guard test count")
    require("ValueError: ordered list mismatch A B C" in guard_archive_text,
            "archive guard expected mismatch missing")
    require("ARCHIVED LISTS MATCH" not in guard_archive_text,
            "archive guard must reject current research version")

    expected_drift = []
    for w in (70, 80):
        for key, score in zip("ABC", frozen_src[w]):
            if not abs(refs[(w, key)]["ndcg"] - score) <= 1e-7:
                expected_drift.append(f"{w}-{key}")
    require(expected_drift == ["70-B", "70-C", "80-B", "80-C"], "frozen drift derivation changed")
    require(f"FROZEN HOLD {' '.join(expected_drift)}" in guard_text, "guard frozen drift mismatch")

    display = parse_display(display_text)
    require(display.get("schema") == 1 and display.get("seed") == 42, "display schema/seed changed")
    expected_files = {"roles/prices.txt", "work/ad/full.txt", "work/dispatch/cross.txt"}
    locs = {50: "work/early/50", 70: "work/70", 80: "work/80"}
    for w in (50, 70, 80):
        for k in ("Half365", "D90", "Signed42", "Tags"):
            expected_files.add(f"{locs[w]}/{k}.npy")
    require(set(display.get("files", {})) == expected_files, "display file list changed")
    for p, h in display["files"].items():
        require(re.fullmatch(r"[0-9a-f]{64}", h), f"display hash format {p}")
    require(set(display.get("windows", {})) == {"70", "80"}, "display window keys changed")
    for w, h in display["windows"].items():
        require(re.fullmatch(r"[0-9a-f]{64}", h), f"display window hash {w}")

    archive_fp = json.loads(archive_fp_text)
    require(set(archive_fp) == {"A", "B", "C"}, "archive fingerprint keys changed")
    for key, h in archive_fp.items():
        require(re.fullmatch(r"[0-9a-f]{64}", h), f"archive fingerprint format {key}")
    require(len(set(archive_fp.values())) == 3, "archive fingerprints not distinct")
    require(set(archive_fp).isdisjoint(set(display)), "archive/display fingerprints overlap")

    profile, orders = parse_order(order_text)
    require(profile["n"] == pools[50]["n"], "PROFILE denominator mismatch")
    require(profile["source_sorted"] is False and profile["ordered_sorted"] is True,
            "PROFILE sorted flags changed")
    for i in range(3):
        require(orders[i][2] <= orders[i][1] <= orders[i][0], f"ORDER bounds {i}")
    require(orders[0][0] + orders[1][0] == orders[2][0]
            and orders[0][1] + orders[1][1] == orders[2][1]
            and orders[0][2] + orders[1][2] == orders[2][2], "ORDER additivity changed")
    require(f"排序前后产生 {orders[0][0]} 个不同位置，涉及 {orders[0][1]} 人，{orders[0][2]} 人换片" in md,
            "BRIDGE order sentence")
    require(f"已排序画像的 SciPy 乘法与原生评分还有 {orders[1][0]} 个位置不同，涉及 {orders[1][1]} 人" in md,
            "BRIDGE sorted-vs-live sentence")
    require("均只改变次序" in md and orders[1][2] == 0, "BRIDGE order-only claim")

    infl = parse_influence(influence_text)
    edits = infl["edits"]
    require(edits["one"]["users"] == 1 and edits["one"]["entries"] == 1
            and edits["order"]["users"] == 5 and edits["order"]["entries"] == 10
            and edits["both"]["users"] == 6 and edits["both"]["entries"] == 11,
            "influence EDIT counts changed")
    require(edits["one"]["users"] + edits["order"]["users"] == edits["both"]["users"]
            and edits["one"]["entries"] + edits["order"]["entries"] == edits["both"]["entries"],
            "influence EDIT additivity")
    require(edits["one"]["rows"] == edits["one"]["union"] == 1321253
            and edits["order"]["rows"] == edits["order"]["union"] == 1321252
            and edits["both"]["rows"] == edits["both"]["union"] == 1321253,
            "influence union/row counts changed")
    require(edits["one"]["rows"] - edits["order"]["rows"] == 1, "influence union delta")
    infl_pools = {(r["w"], r["n"], r["union"]) for r in infl["pools"]}
    require((70, pools[70]["n"], pools[70]["union"]) in infl_pools
            and (80, pools[80]["n"], pools[80]["union"]) in infl_pools,
            "influence POOL mismatch")
    impacts = infl["impacts"]
    require(len(impacts) == 12, "IMPACT row count changed")
    for w in (70, 80):
        for label in ("one", "order", "both"):
            for key in "BC":
                require((w, label, key) in impacts, f"IMPACT missing {w} {label} {key}")
                d = impacts[(w, label, key)]
                require(d["n"] == pools[w]["n"], f"IMPACT n {w} {label} {key}")
                require(d["first"] <= d["set"] <= d["ordered"] <= d["n"],
                        f"IMPACT bounds {w} {label} {key}")
        for key in "BC":
            one, both = impacts[(w, "one", key)], impacts[(w, "both", key)]
            require(one["ordered"] == both["ordered"] and one["set"] == both["set"]
                    and one["first"] == both["first"] and abs(one["ndcg"] - both["ndcg"]) <= 1e-9,
                    f"IMPACT one/both differ {w} {key}")
            order = impacts[(w, "order", key)]
            require(order["ordered"] == order["set"] == order["first"] == 0,
                    f"IMPACT order changes {w} {key}")
            require(abs(order["ndcg"] - refs[(w, key)]["ndcg"]) <= 5e-9,
                    f"IMPACT order NDCG mismatch {w} {key}")
            fi = "ABC".index(key)
            require(abs(one["ndcg"] - frozen_src[w][fi]) <= 1e-7,
                    f"IMPACT one NDCG vs FROZEN {w} {key}")
        for key in "BC":
            require(infl["residuals"].get((w, key)) == 0, f"RESIDUAL nonzero {w} {key}")
    require(set(infl["residuals"]) == {(70, "B"), (70, "C"), (80, "B"), (80, "C")},
            "RESIDUAL rows changed")
    one80 = impacts[(80, "one", "C")]
    one70 = impacts[(70, "one", "C")]
    require(abs((refs[(80, "C")]["ndcg"] - one80["ndcg"])) < 0.0005,
            "t80 C difference exceeds .0005")
    infl_sentence = (
        f"只换一位时，t80 的 C 有 {one80['ordered']} 人前十有序列表改变，其中 {one80['set']} 人换了至少一部电影，{one80['first']} 人首位变化。"
        f"NDCG@10 从 {fmt8(refs[(80, 'C')]['ndcg'])} 变为 {fmt8(one80['ndcg'])}，平均指标相差不到 .0005。"
        f"t70 的 C 从 {fmt8(refs[(70, 'C')]['ndcg'])} 变为 {fmt8(one70['ndcg'])}，仍有 {one70['set']} 人前十集合改变。"
    )
    require(infl_sentence in md, "BRIDGE influence sentence")
    require("只改五人的顺序位置没有改变两窗前十" in md, "BRIDGE order-only claim")
    for phrase in (
        "只换一个候选位与两项合用所得 B、C 前十逐人一致。",
        "这里改的是训练候选，用户原始评分和标签记录均未删改。",
        "单个候选位可同时改变并集大小、分组与特征，不是对单一树节点的因果定位。",
    ):
        require(phrase in md, f"BRIDGE missing {phrase}")

    archive = parse_archive_log(archive_text)
    rows = archive["rows"]
    require(len(rows) == 15, "ARCHIVE row count changed")
    for label in ("current", "restored_train", "restored_both"):
        for key, depth in (("A", 10), ("A", 30), ("B", 10), ("B", 30), ("C", 10)):
            require((label, key, depth) in rows, f"ARCHIVE missing {label} {key} {depth}")
            d = rows[(label, key, depth)]
            require(d["n"] == quality[80]["n"] == 6542, f"ARCHIVE n {label} {key} {depth}")
            require(d["first"] <= d["set"] <= d["ordered"] <= d["n"],
                    f"ARCHIVE bounds {label} {key} {depth}")
    for row in rows.values():
        require(all(v >= 0 for v in (row["n"], row["ordered"], row["set"], row["first"])),
                "ARCHIVE negative count")
    require(set(archive["drift"]) == {(80, k) for k in ("Half365", "D90", "Signed42", "Tags")}
            and archive["drift"][(80, "Half365")] == [0, 0, 0]
            and archive["drift"][(80, "D90")] == [54, 4, 0]
            and archive["drift"][(80, "Signed42")] == [0, 0, 0]
            and archive["drift"][(80, "Tags")] == [32, 16, 1],
            "ARCHIVE embedded DRIFT changed")
    require(any(p["union"] == 1321253 and p["n"] == 5151 for p in archive["pools"]),
            "ARCHIVE POOL 50 changed")
    archive_rows = [
        ("实时生成训练和验证候选", "current"),
        ("仅恢复 t50 标签画像遍历次序后重训", "restored_train"),
        ("再模拟 t80 批量算术，仍复用当前索引", "restored_both"),
    ]
    for cn, label in archive_rows:
        vals = [rows[(label, "A", 10)]["ordered"], rows[(label, "A", 30)]["ordered"],
                rows[(label, "B", 10)]["ordered"], rows[(label, "B", 30)]["ordered"],
                rows[(label, "C", 10)]["ordered"]]
        line = f"| {cn} | " + " | ".join(str(v) for v in vals) + " |"
        require(line in md, f"BRIDGE archive table row {label}")

    visible = parse_visible(visible_text)
    vrows = visible["rows"]
    require(len(vrows) == 5, "visible ARCHIVE row count changed")
    for key, depth in (("A", 10), ("A", 30), ("B", 10), ("B", 30), ("C", 10)):
        require(vrows[(key, depth)] == rows[("restored_both", key, depth)],
                f"visible legacy mismatch {key} {depth}")
    require(visible["visible"]["users"] == 6542 and visible["visible"]["missing"] == 0,
            "visible denominator/missing changed")
    require(visible["visible"]["items"] > 0, "visible item total")
    require(set(visible["channels"]) == {"Half365", "D90", "Signed42", "Tags"},
            "visible channel set changed")
    for key in ("D90", "Signed42", "Tags"):
        c = visible["channels"][key]
        require(c["total"] == c["users"] == c["a_overlap"] == c["b_overlap"] == 0,
                f"visible channel not zero {key}")
    ease = visible["channels"]["Half365"]
    require(ease["total"] > 0 and ease["users"] > 0
            and ease["a_overlap"] <= vrows[("A", 30)]["ordered"]
            and ease["b_overlap"] <= vrows[("B", 30)]["ordered"],
            "visible overlap bounds")
    unexp = visible["unexplained"]
    require(unexp == [1, 1], "UNEXPLAINED changed")
    require(vrows[("A", 30)]["ordered"] == ease["a_overlap"] + unexp[0]
            and vrows[("B", 30)]["ordered"] == ease["b_overlap"] + unexp[1],
            "visible A/B changed partition")
    require(vrows[("A", 10)]["ordered"] == 1 and vrows[("A", 30)]["ordered"] == 7
            and vrows[("B", 10)]["ordered"] == 0 and vrows[("B", 30)]["ordered"] == 5
            and vrows[("C", 10)]["ordered"] == 0, "visible legacy counts changed")
    require(vrows[("A", 10)]["first"] == 0 and vrows[("A", 30)]["first"] == 0
            and vrows[("B", 10)]["first"] == 0 and vrows[("B", 30)]["first"] == 0
            and vrows[("C", 10)]["first"] == 0, "visible first positions changed")
    vis_sentence = (
        f"原页面 {visible['visible']['items']:,} 项用户与电影组合都在重建候选中，按页面保留的四路名次对照，"
        f"D90、ALS、标签均为零差异，EASE 在 {ease['users']} 人中有 {ease['total']} 个名次不同。"
        f"其中 A 前三十变化者有 {ease['a_overlap']} 人、B 有 {ease['b_overlap']} 人与该组重叠。"
        "A、B 各有一位变化者的可见四路名次均无变化。"
    )
    require(vis_sentence in md, "BRIDGE visible sentence")
    require("页面没有存下全部落选项，不能把全部残差归给 EASE 或把两组人数简单相加。" in md,
            "BRIDGE visible attribution boundary")
    require("旧页面没有 t70 逐人列表，也没有 A/B 完整百位，不能认证那些位置。" in md,
            "BRIDGE old page scope")
    require("仓库不保存用户级榜单、页面数据、权重或画像。" in md, "BRIDGE storage boundary")

    legacy = parse_legacy(legacy_text)
    require(len(legacy["rows"]) == 8, "LEGACY row count changed")
    require(legacy["match"] == ["C"], "LEGACY MATCH changed")
    require(set(legacy["metrics"]) == {"A", "B", "C"}, "LEGACY METRIC keys changed")
    for key in "ABC":
        i = "ABC".index(key)
        require(abs(legacy["metrics"][key] - frozen_src[80][i]) <= 1e-7,
                f"LEGACY METRIC vs FROZEN {key}")

    probe = parse_probe(probe_text)
    require(set(probe["drift"]) == {(w, k) for w in (50, 70, 80) for k in ("Half365", "D90", "Signed42", "Tags")},
            "probe DRIFT completeness")
    for w in (50, 80):
        for key in ("Half365", "D90", "Signed42", "Tags"):
            require(legacy["rows"].get((w, key)) == probe["drift"][(w, key)],
                    f"legacy/probe DRIFT mismatch {w} {key}")
    require(probe["train_set"] == {"label": "batch", "rows": 1321253}, "probe TRAIN_SET changed")
    for w in (70, 80):
        for label in ("batch_live", "batch_batch"):
            require((w, label) in probe["transfer"], f"probe TRANSFER missing {w} {label}")
            t = probe["transfer"][(w, label)]
            require(t["match"] == 1 and all(abs(a - b) <= 1e-7 for a, b in zip(t["metrics"], frozen_src[w], strict=True)),
                    f"probe TRANSFER mismatch {w} {label}")
    drift_rows = []
    for w in (50, 70, 80):
        vals = [probe["drift"][(w, k)] for k in ("Half365", "D90", "Signed42", "Tags")]
        drift_rows.append(f"| t{w} | " + " | ".join(f"{v[0]}/{v[1]}/{v[2]}" for v in vals) + " |")
    for line in drift_rows:
        require(line in md, f"BRIDGE drift row {line}")
    require(probe["drift"][(50, "Tags")] == [11, 6, 1]
            and probe["drift"][(70, "D90")] == [7, 2, 0]
            and probe["drift"][(70, "Tags")] == [44, 22, 0]
            and probe["drift"][(80, "D90")] == [54, 4, 0]
            and probe["drift"][(80, "Tags")] == [32, 16, 1],
            "probe DRIFT values changed")

    threads = parse_threads(threads_text)
    require(threads["target"] == ease["users"] == 27, "TARGET vs visible users")
    t1 = threads["rows"][1]
    others = [threads["rows"][n] for n in (2, 3, 4, 8)]
    require(all(o["digest"] == others[0]["digest"] for o in others)
            and others[0]["digest"] != t1["digest"], "thread digest groups changed")
    require(t1["misses"] > 0 and all(o["misses"] > 0 for o in others),
            "threads must not eliminate drift")
    require(others[0]["misses"] == ease["total"] == 32, "thread misses vs visible")
    thr_sentence = (
        f"1 线程产生不同的矩阵摘要，仍差 {t1['misses']} 处。"
        f"2、3、4、8 线程摘要相同，均差 {others[0]['misses']} 处。"
        "没有任何一档消除差异。"
    )
    require(thr_sentence in md, "BRIDGE threads sentence")

    bridge_rows = parse_bridge(bridge_text)
    for w in (70, 80):
        b = bridge_rows[w]
        require(b["n"] == quality[w]["n"], f"BRIDGE n {w}")
        require(b["calls"] == b["n"] * 4, f"BRIDGE calls {w}")
        require(b["arrays"] == paired_frozen[w] == 32, f"BRIDGE arrays {w}")
    require(bridge_rows[70]["calls"] + bridge_rows[80]["calls"] == 51364, "BRIDGE total calls")
    require(f"t70 {bridge_rows[70]['calls']:,} 次，t80 {bridge_rows[80]['calls']:,} 次，共 51,364 次调用无差异。" in md,
            "BRIDGE bridge sentence")

    for line in [
        "| t70 | A | .1716084 | .17160839 | .06653126 | 1850 |",
        "| t70 | B | .1768587 | .17699742 | .07269098 | 1055 |",
        "| t70 | C | .1783278 | .17833336 | .07222179 | 1571 |",
        "| t80 | A | .1684252 | .16842515 | .06686540 | 2104 |",
        "| t80 | B | .1793232 | .18026245 | .07643382 | 1238 |",
        "| t80 | C | .1801586 | .18062093 | .07462123 | 1746 |",
    ]:
        require(line in md, f"BRIDGE frozen/reference row {line}")
    gen_frozen_rows = []
    for w in (70, 80):
        for i, key in enumerate("ABC"):
            r = refs[(w, key)]
            gen_frozen_rows.append(
                f"| t{w} | {key} | {fmt7(frozen_src[w][i])} | {fmt8(r['ndcg'])} | {fmt8(r['recall'])} | {r['coverage']} |")
    for line in gen_frozen_rows:
        require(line in md, f"BRIDGE generated frozen row {line}")

    def pair_text(w, label):
        return f"{impacts[(w, label, 'B')]['ordered']} / {impacts[(w, label, 'C')]['ordered']}"

    infl_table = [
        ("当前实时内核作为参照", pools[50]["union"], "0 / 0", "0 / 0"),
        ("只换一位用户的一个候选位", edits["one"]["rows"],
         pair_text(70, "one"), pair_text(80, "one")),
        ("只换另外五位用户的十个顺序位置", edits["order"]["rows"],
         pair_text(70, "order"), pair_text(80, "order")),
        ("两项合用", edits["both"]["rows"],
         pair_text(70, "both"), pair_text(80, "both")),
    ]
    for cn, union, r70, r80 in infl_table:
        line = f"| {cn} | {union:,} | {r70} | {r80} |"
        require(line in md, f"BRIDGE influence table row {cn}")
    require(f"只换一个候选位与两项合用所得 B、C 前十逐人一致。" in md, "BRIDGE residual sentence")
    require("旧版指纹" in md and "二者不可互相覆盖" in md, "BRIDGE fingerprint separation")
    require("已排序画像的 SciPy 乘法与原生评分还有" in md, "BRIDGE sorted/live sentence")
    require("该结果必须保留" in md and "legacy_check.py 按设计拒绝，退出码 1" in md,
            "BRIDGE legacy rejection record")
    require("使用显式版本切换" in md and "禁止静默放宽阈值" in md,
            "BRIDGE version switch recommendation")
    require("共享数组的 Python 只读标记不能防止 C++ 越界写入。" in md,
            "BRIDGE read-only boundary")

    return {
        "profile": profile,
        "orders": {str(k): v for k, v in orders.items()},
        "edits": edits,
        "impact_rows": len(impacts),
        "residual_rows": len(infl["residuals"]),
        "archive_rows": len(rows),
        "visible": visible["visible"],
        "channels": visible["channels"],
        "unexplained": visible["unexplained"],
        "legacy_match": legacy["match"],
        "legacy_metrics": legacy["metrics"],
        "threads": {"target": threads["target"], "misses": {str(n): r["misses"] for n, r in threads["rows"].items()}},
        "bridge": {str(k): v for k, v in bridge_rows.items()},
        "frozen_drift": expected_drift,
        "display_files": len(display["files"]),
        "archive_fingerprints": len(archive_fp),
        "build_versions": versions,
        "reference": {f"{k[0]}:{k[1]}": v for k, v in refs.items()},
        "models": models,
    }


if __name__ == "__main__":
    import sys
    root = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[1]
    print(json.dumps(audit(root), ensure_ascii=False, indent=1, sort_keys=True))
