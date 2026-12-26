import shutil
import tempfile
import unittest
from pathlib import Path

import independent_select

ROOT = Path(__file__).resolve().parents[1]


class SelectAudit(unittest.TestCase):
    def base(self, tmp):
        dst = Path(tmp)
        shutil.copytree(ROOT / "stability", dst / "stability")
        (dst / "adaptive").mkdir()
        shutil.copy2(ROOT / "adaptive" / "score.cpp", dst / "adaptive" / "score.cpp")
        return dst

    def tamper(self, rel, old, new, message):
        with tempfile.TemporaryDirectory() as tmp:
            root = self.base(tmp)
            path = root / rel
            text = path.read_text(encoding="utf-8")
            self.assertEqual(text.count(old), 1, (rel, old))
            path.write_text(text.replace(old, new, 1), encoding="utf-8")
            with self.assertRaises(ValueError) as ctx:
                independent_select.audit(root)
            self.assertIn(message, str(ctx.exception), (rel, old))

    def test_audit_passes(self):
        summary = independent_select.audit(ROOT)
        self.assertEqual(summary["windows"], [70, 80])
        self.assertEqual(summary["verify"][70]["n"] + summary["verify"][80]["n"], 12841)
        self.assertEqual(summary["total_selections"], 33995)
        self.assertEqual(summary["total_model_scores"], 2190760)
        self.assertEqual(summary["formal_requests"], 8192)
        self.assertEqual(summary["load_rows"], 16)
        self.assertEqual(summary["constants"]["heap"], 100)
        self.assertEqual(summary["constants"]["sample"], 512)
        self.assertEqual(summary["unit"]["blocks"]["select100"], {"ran": 5, "ok": True})
        self.assertEqual(summary["unit"]["rounding"], 2742)
        self.assertEqual(summary["median_load"]["4:0"]["thr"], 667.037815)
        self.assertEqual(summary["median_load"]["4:1"]["thr"], 758.162545)

    # ---- report text tampering ----

    def test_tamper_report_request_cover(self):
        self.tamper("stability/SELECT.md", "6,299 / 6,542", "6,298 / 6,542",
                    "request cover claim")

    def test_tamper_report_primary_aux(self):
        self.tamper("stability/SELECT.md", "6,288 / 6,532", "6,289 / 6,532",
                    "primary/aux claim")

    def test_tamper_report_total_selections(self):
        self.tamper("stability/SELECT.md", "共 33,995 次选择", "共 33,996 次选择",
                    "total selection claim")

    def test_tamper_report_model_scores(self):
        self.tamper("stability/SELECT.md", "1,078,091 / 1,112,669", "1,078,092 / 1,112,669",
                    "model score claim")

    def test_tamper_report_filled_examples(self):
        self.tamper("stability/SELECT.md", "补齐百位的两例", "补齐百位的三例",
                    "empty fallback examples")

    def test_tamper_report_time_table(self):
        self.tamper("stability/SELECT.md", "3.039 → 2.985", "3.039 → 2.986",
                    "time table row t70")

    def test_tamper_report_subset_sentence(self):
        self.tamper("stability/SELECT.md", "+3.45% / −1.84%", "+3.46% / −1.84%",
                    "subset sentence")

    def test_tamper_report_original_sentence(self):
        self.tamper("stability/SELECT.md", "26.89% 和 29.69%", "26.89% 和 29.68%",
                    "ORIGINAL sentence")

    def test_tamper_report_arm_sentence(self):
        self.tamper("stability/SELECT.md", "3.16% 和 7.16%", "3.16% 和 7.17%",
                    "ARM DS/B sentence")

    def test_tamper_report_arm_uncertainty(self):
        self.tamper("stability/SELECT.md", "四个区间均不跨零", "四个区间均跨零",
                    "ARM DS/B sentence")

    def test_tamper_report_als40_note(self):
        self.tamper("stability/SELECT.md", "t80 的 ALS40 只有 1 人", "t80 的 ALS40 只有 2 人",
                    "ALS40 note")

    def test_tamper_report_micro_table(self):
        self.tamper("stability/SELECT.md",
                    "| S ALS | 365 | .261 → .174 (−33%) | 356 | .355 → .249 (−30%) |",
                    "| S ALS | 365 | .261 → .174 (−32%) | 356 | .355 → .249 (−30%) |",
                    "micro table row S")

    def test_tamper_report_micro_amort(self):
        self.tamper("stability/SELECT.md", ".062 / .074", ".062 / .075",
                    "micro amortisation sentence")

    def test_tamper_report_micro_only_als(self):
        self.tamper("stability/SELECT.md", "唯一两窗区间都在零以下的是 ALS",
                    "唯一两窗区间都在零以下的是 D", "micro ALS sentence")

    def test_tamper_report_micro_d_cost(self):
        self.tamper("stability/SELECT.md", "D 在 t70 有反向代价", "D 在 t80 有反向代价",
                    "D reverse cost")

    def test_tamper_report_micro_w_interval(self):
        self.tamper("stability/SELECT.md", "W 在 t80 区间从 −49.5% 到 +229.5%",
                    "W 在 t80 区间从 −49.5% 到 +229.4%", "W interval sentence")

    def test_tamper_report_time_total_requests(self):
        self.tamper("stability/SELECT.md", "3 × 1,024 = 28,754", "3 × 1,024 = 28,755",
                    "time formal request claim")

    def test_tamper_report_load_table(self):
        self.tamper("stability/SELECT.md", "| 4 | 667.04 → 758.16 | 5.866 → 5.090 | 10.193 → 8.640 | 12.383 → 10.260 | 4/4 |",
                    "| 4 | 667.05 → 758.16 | 5.866 → 5.090 | 10.193 → 8.640 | 12.383 → 10.260 | 4/4 |",
                    "LOAD table row width 4")

    def test_tamper_report_single_thread(self):
        self.tamper("stability/SELECT.md", "相差 −0.44%", "相差 −0.45%",
                    "single thread difference")

    def test_tamper_report_4thread_up(self):
        self.tamper("stability/SELECT.md", "提高 13.66%", "提高 13.60%",
                    "4-thread throughput claim")

    def test_tamper_report_4thread_p95(self):
        self.tamper("stability/SELECT.md", "下降 15.24%", "下降 15.20%",
                    "4-thread p95 claim")

    def test_tamper_report_remaining_rounds(self):
        self.tamper("stability/SELECT.md", "11.7% 至 15.7%", "11.5% 至 15.7%",
                    "remaining rounds claim")

    def test_tamper_report_old_tests(self):
        self.tamper("stability/SELECT.md", "原 13 项也重跑通过", "原 12 项也重跑通过",
                    "duration note")

    # ---- verify.log tampering ----

    def test_tamper_verify_primary_vs_empty(self):
        self.tamper("stability/evidence/select/verify.log",
                    "PASS 70 6299 10704 6288 1078091",
                    "PASS 70 6299 10704 6287 1078091", "EMPTY total vs PASS")

    def test_tamper_verify_empty_vs_quality(self):
        self.tamper("stability/evidence/select/verify.log",
                    "EMPTY 70 0 DS 100 1", "EMPTY 70 0 DS 0 1",
                    "EMPTY rows vs QUALITY empty")

    def test_tamper_verify_check_cadence(self):
        self.tamper("stability/evidence/select/verify.log",
                    "CHECK 70 3000", "CHECK 70 3001", "CHECK cadence")

    # ---- time.log tampering ----

    def test_tamper_time_quality(self):
        self.tamper("stability/evidence/select/time.log",
                    "QUALITY 80 6542 0.18307963 0.27695749 1348 9",
                    "QUALITY 80 6542 0.18307963 0.27695749 1349 9",
                    "time table row t80")

    def test_tamper_time_relation(self):
        self.tamper("stability/evidence/select/time.log",
                    "TIME 70 all 3 6299 2.9850292 2.9912271 1.1684612 6.3386835 -0.0178186 -0.0358096 0.0048633",
                    "TIME 70 all 3 6299 2.9850292 2.9912271 1.1684612 6.3386835 -0.0278186 -0.0358096 0.0048633",
                    "TIME rel arithmetic")

    def test_tamper_time_ci_order(self):
        self.tamper("stability/evidence/select/time.log",
                    "TIME 70 all 3 6299 2.9850292 2.9912271 1.1684612 6.3386835 -0.0178186 -0.0358096 0.0048633",
                    "TIME 70 all 3 6299 2.9850292 2.9912271 1.1684612 6.3386835 -0.0178186 0.0358096 0.0048633",
                    "TIME CI order")

    def test_tamper_time_original(self):
        self.tamper("stability/evidence/select/time.log",
                    "ORIGINAL 70 -0.2689072 -0.4105324 -0.0637967",
                    "ORIGINAL 70 -0.2789072 -0.4105324 -0.0637967",
                    "ORIGINAL rel arithmetic")

    def test_tamper_arm_ci(self):
        self.tamper("stability/evidence/select/time.log",
                    "ARM 80 DS 1268 3.7919377 3.5205726 -0.0715637 -0.0961421 -0.0460684",
                    "ARM 80 DS 1268 3.7919377 3.5205726 -0.0715637 -0.0961421 0.0460684",
                    "DS interval not below zero t80")

    def test_tamper_arm_als25_interval(self):
        self.tamper("stability/evidence/select/time.log",
                    "ARM 70 ALS25 877 3.7526896 3.6513145 -0.027014 -0.0557582 0.0043936",
                    "ARM 70 ALS25 877 3.7526896 3.6513145 -0.027014 -0.0557582 -0.0010000",
                    "ALS25 interval should cross zero t70")

    # ---- micro.log tampering ----

    def test_tamper_micro_relation(self):
        self.tamper("stability/evidence/select/micro.log",
                    "SELECT 70 S 365 0.26089722 0.17397717 -0.33315823 -0.37067167 -0.29072644 0.06196449",
                    "SELECT 70 S 365 0.26089722 0.17397717 -0.32315823 -0.37067167 -0.29072644 0.06196449",
                    "micro rel arithmetic t70 S")

    def test_tamper_micro_amort(self):
        self.tamper("stability/evidence/select/micro.log",
                    "SELECT 70 S 365 0.26089722 0.17397717 -0.33315823 -0.37067167 -0.29072644 0.06196449",
                    "SELECT 70 S 365 0.26089722 0.17397717 -0.33315823 -0.37067167 -0.29072644 0.07196449",
                    "micro amort arithmetic t70 S")

    # ---- load.log tampering ----

    def test_tamper_load_table(self):
        self.tamper("stability/evidence/select/load.log",
                    "LOAD 2 4 1 512 761.23158 5.08278 8.68171 10.11232",
                    "LOAD 2 4 1 512 751.23158 5.08278 8.68171 10.11232",
                    "LOAD table row width 4")

    def test_tamper_load_values(self):
        self.tamper("stability/evidence/select/load.log",
                    "LOAD 0 1 0 512 263.47614 3.2799 7.24948 10.35602",
                    "LOAD 0 1 0 512 263.47614 3.2799 7.24948 0.35602",
                    "LOAD values")

    def test_tamper_load_row_missing(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = self.base(tmp)
            path = root / "stability/evidence/select/load.log"
            lines = [ln for ln in path.read_text(encoding="utf-8").splitlines()
                     if not ln.startswith("LOAD 0 1 0 ")]
            path.write_text("\n".join(lines) + "\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "LOAD row count"):
                independent_select.audit(root)

    # ---- build/unit tampering ----

    def test_tamper_build_hash(self):
        self.tamper("stability/evidence/select/build.log",
                    "f1fbce62a32d7a95ac434fedad8d4521b631a6cb70d46ff06e55ccc5129c0ae2  stability/select100.cpp",
                    "a1fbce62a32d7a95ac434fedad8d4521b631a6cb70d46ff06e55ccc5129c0ae2  stability/select100.cpp",
                    "source hash mismatch stability/select100.cpp")

    def test_tamper_build_versions(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = self.base(tmp)
            path = root / "stability/evidence/select/build.log"
            lines = [ln for ln in path.read_text(encoding="utf-8").splitlines()
                     if ln != "3.12.16 2.3.5 4.6.0"]
            path.write_text("\n".join(lines) + "\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "environment versions missing"):
                independent_select.audit(root)

    def test_tamper_unit_count(self):
        self.tamper("stability/evidence/select/unit.log", "Ran 5 tests", "Ran 4 tests",
                    "unit test count select100")

    # ---- source tampering ----

    def test_tamper_source_heap_tie(self):
        self.tamper("stability/select100.cpp",
                    "a.score>b.score || (a.score==b.score && a.index<b.index)",
                    "a.score>b.score", "heap tie comparison missing")

    def test_tamper_source_nonfinite(self):
        self.tamper("stability/select100.cpp", "if (!std::isfinite(v))", "if (false)",
                    "non-finite guard missing")

    def test_tamper_source_primary_fallback(self):
        self.tamper("stability/select100.cpp",
                    "if (primary && !(v<0)) return -1;",
                    "if (primary && !(v<0)) return 0;", "primary fallback missing")

    def test_tamper_source_heap_skip(self):
        self.tamper("stability/select100.cpp", "if (v<=heap[0].score) continue;",
                    "if (v<heap[0].score) continue;", "heap tie skip missing")

    def test_tamper_source_selector_count(self):
        self.tamper("stability/selector.py", "self.count[int(primary)] += 1",
                    "self.count[int(primary)] += 0", "selector count guard changed")

    def test_tamper_source_intp(self):
        self.tamper("stability/selector.py", "ids = ids.astype(np.intp)",
                    "ids = ids.astype(np.int64)", "primary intp cast missing")

    def test_tamper_source_ease(self):
        self.tamper("stability/selector.py", "a.dtype != np.float32",
                    "a.dtype != np.float64", "EASE dtype guard missing")

    def test_tamper_source_verify_mode(self):
        self.tamper("stability/verify_select.py", "v = Run(w, root, True)",
                    "v = Run(w, root, False)", "verify mode missing")

    def test_tamper_source_time_mapping(self):
        self.tamper("stability/time_select.py",
                    "engine = v.fast if k in (2, 3) else v.raw",
                    "engine = v.fast if k in (1, 3) else v.raw", "time mode mapping changed")

    def test_tamper_source_micro_amort(self):
        self.tamper("stability/select_micro.py", "(x - y).sum() / 512",
                    "(x - y).sum() / len(x)", "micro amortisation formula changed")

    def test_tamper_source_load_reference(self):
        self.tamper("stability/select_load.py",
                    "expected = {i: one(v.raw, request, i) for i in sample}",
                    "expected = {i: one(v.fast, request, i) for i in sample}",
                    "reference expected not built before threads")

    def test_tamper_source_load_handles(self):
        self.tamper("stability/select_load.py", "engine = handles[h][mode]",
                    "engine = handles[0][mode]", "per-slot engine missing")

    def test_tamper_source_load_models(self):
        self.tamper("stability/select_load.py", "a.models = b.models = models",
                    "a.models = b.models = v.raw.models", "per-worker models missing")

    def test_tamper_source_thread_local(self):
        self.tamper("adaptive/score.cpp", "static thread_local std::vector<int> slots;",
                    "static std::vector<int> slots;", "thread-local scratch missing")

    def test_tamper_source_bootstrap(self):
        self.tamper("stability/timing.py", "size=(100, len(x))", "size=(50, len(x))",
                    "bootstrap size changed")

    def test_tamper_source_build_flags(self):
        self.tamper("stability/select_build.sh", "-std=c++17", "-std=c++14",
                    "build flags changed")

    def test_tamper_source_build_threads(self):
        self.tamper("stability/select_build.sh", "OMP_NUM_THREADS=1", "OMP_NUM_THREADS=4",
                    "thread env not pinned")

    def test_tamper_source_unit_boundary(self):
        self.tamper("stability/test_select100.py",
                    "for n in (0, 1, 99, 100, 101, 512, 10000):",
                    "for n in (0, 1, 99, 100, 101, 513, 10000):",
                    "unit boundary sizes changed")


if __name__ == "__main__":
    unittest.main()
