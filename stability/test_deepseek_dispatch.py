"""Positive and tamper-negative tests for the independent dispatch audit."""
import shutil
import tempfile
import unittest
from pathlib import Path

import independent_dispatch as audit_mod

ROOT = Path(__file__).resolve().parents[1]
D = "stability/evidence/dispatch/"
S = "stability/evidence/select/time.log"


class DispatchAudit(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name) / "repo"
        shutil.copytree(ROOT / "stability", self.root / "stability")
        (self.root / "adaptive").mkdir()
        shutil.copy(ROOT / "adaptive" / "engine.py",
                    self.root / "adaptive" / "engine.py")

    def tamper(self, rel, old, new, count=1):
        p = self.root / rel
        text = p.read_text(encoding="utf-8")
        self.assertIn(old, text, f"missing tamper anchor in {rel}")
        p.write_text(text.replace(old, new, count), encoding="utf-8")

    def fails(self, tampers, message):
        if isinstance(tampers, tuple):
            tampers = [tampers]
        for item in tampers:
            rel, old, new = item[:3]
            count = item[3] if len(item) > 3 else 1
            self.tamper(rel, old, new, count)
        with self.assertRaises(ValueError) as ctx:
            audit_mod.audit(self.root)
        self.assertIn(message, str(ctx.exception))

    def test_positive_summary(self):
        out = audit_mod.audit(ROOT)
        self.assertEqual(out["windows"], [70, 80])
        self.assertEqual(out["obs_rows"], 60)
        self.assertEqual(out["pair_rows"], 84)
        self.assertEqual(out["frozen"], {70: 32, 80: 32})
        self.assertEqual(out["formal_requests"], 51364)
        self.assertEqual(out["frozen_drift"], ["70-B", "70-C", "80-B", "80-C"])
        self.assertEqual(out["display_files"], 15)
        self.assertEqual(out["build_versions"], "3.12.16 2.3.5 4.6.0")
        self.assertEqual(out["arm_counts"]["70"], {"ALS25": 877, "B": 2413, "DS": 1294, "ST": 1715})
        self.assertEqual(out["arm_counts"]["80"],
                         {"ALS25": 950, "ALS40": 1, "B": 2328, "DS": 1268, "ST": 1995})
        self.assertEqual(out["w_axis"],
                         {"main": "EASE", "aux": "Signed ALS", "guard": "ok.any()"})
        self.assertEqual(out["models"][70], {"len": 1534463, "pred_diff": 0, "top_diff": 0})
        self.assertEqual(out["models"][80], {"len": 1647261, "pred_diff": 0, "top_diff": 0})

    def test_positive_copy(self):
        out = audit_mod.audit(self.root)
        self.assertEqual(out["quality"][70]["n"], 6299)
        self.assertEqual(out["quality"][80]["n"], 6542)

    def test_report_quality_row(self):
        self.fails(("stability/DISPATCH.md", "| t70 | 6299 | .17991727 |", "| t70 | 6299 | .17991728 |"),
                   "quality table row t70")

    def test_report_time_base_row(self):
        self.fails(("stability/DISPATCH.md", "| t70 | 原方式 | 2.617 | 基线 | 5.190 |",
                    "| t70 | 原方式 | 2.618 | 基线 | 5.190 |"), "time table row t70 base")

    def test_report_time_all_row(self):
        self.fails(("stability/DISPATCH.md", "−2.71% [−3.99%, −1.47%]", "−2.70% [−3.99%, −1.47%]"),
                   "time table row t70 all")

    def test_report_decision(self):
        self.fails(("stability/DISPATCH.md", "全通道满足本轮接入候选标准。", ""),
                   "dispatch decision claim")

    def test_report_savings(self):
        self.fails(("stability/DISPATCH.md", "省 0.071 / 0.073 ms", "省 0.070 / 0.073 ms"),
                   "savings claim")

    def test_report_direct_to_all(self):
        self.fails(("stability/DISPATCH.md", "仅 ALS 多用 1.98%", "仅 ALS 多用 1.97%"),
                   "direct-to-all sentence")

    def test_report_sample(self):
        self.fails(("stability/DISPATCH.md", "−4.82% / −2.90%", "−4.82% / −2.91%"),
                   "sample claim")

    def test_report_withs_count(self):
        self.fails(("stability/DISPATCH.md", "4584 / 4547", "4584 / 4548"),
                   "withS count sentence")

    def test_report_withs_als(self):
        self.fails(("stability/DISPATCH.md", "−1.55% / −0.60%", "−1.55% / −0.61%"),
                   "withS ALS sentence")

    def test_report_dynamic_sample(self):
        self.fails(("stability/DISPATCH.md", "31/304 和 12/273", "30/304 和 12/273"),
                   "dynamic SAMPLE sentence")

    def test_report_formal_requests(self):
        self.fails(("stability/DISPATCH.md", "51,364 次正式请求", "51,365 次正式请求"),
                   "formal request claim")

    def test_report_warmup(self):
        self.fails(("stability/DISPATCH.md", "每窗预热 32 人", "每窗预热 31 人"), "warmup claim")

    def test_report_bootstrap(self):
        self.fails(("stability/DISPATCH.md", "区间为同窗逐人配对 bootstrap 2,000 次",
                    "区间为同窗逐人配对 bootstrap 1,000 次"), "bootstrap claim")

    def test_report_subset(self):
        self.fails(("stability/DISPATCH.md",
                    "每窗 512 人额外对原 Live 独立重算并核对动态选择的辅助向量",
                    "每窗 512 人额外对原 Live 独立重算"), "512 subset claim")

    def test_report_scope_phrase(self):
        self.fails(("stability/DISPATCH.md", "不把此样本说成对旧引擎全量逐项复核", ""),
                   "report missing 不把此样本说成对旧引擎全量逐项复核")

    def test_plan_threshold(self):
        self.fails(("stability/DISPATCH-PLAN.md", "长度小于 16384 保留原逻辑",
                    "长度小于 8192 保留原逻辑"),
                   "plan missing 长度小于 16384 保留原逻辑")

    def test_quality_row_from_paired(self):
        self.fails((D + "paired.log", "QUALITY 70 6299 0.17991727 0.277691 1142 10",
                    "QUALITY 70 6299 0.17991728 0.277691 1142 10"), "quality table row t70")

    def test_select_quality_crosscheck(self):
        self.fails((S, "QUALITY 70 6299 0.17991727 0.277691 1142 10",
                    "QUALITY 70 6299 0.17991727 0.277691 1143 10"),
                   "select QUALITY mismatch t70")

    def test_select_arm_crosscheck(self):
        self.fails((S, "ARM 70 B 2413", "ARM 70 B 2412"), "select ARM count t70 B")

    def test_route_sum(self):
        self.fails([(D + "paired.log", "OBS 70 ST 1715 ", "OBS 70 ST 1700 ", -1),
                    (S, "ARM 70 ST 1715", "ARM 70 ST 1700")], "route sum 70")

    def test_obs_cpu_pair_arithmetic(self):
        self.fails((D + "paired.log", "OBS 70 full 6299 base 2.6169782",
                    "OBS 70 full 6299 base 2.7000000"),
                   "PAIR rel arithmetic t70 full all/base")

    def test_pair_rel(self):
        self.fails((D + "paired.log", "PAIR 70 full all base -0.0270766",
                    "PAIR 70 full all base -0.0270000"),
                   "PAIR rel arithmetic t70 full all/base")

    def test_pair_ci_order(self):
        self.fails((D + "paired.log", "PAIR 70 full als base -0.0078457 -0.0242876 0.0110878",
                    "PAIR 70 full als base -0.0078457 0.0200000 0.0110878"),
                   "PAIR CI order t70 full als/base")

    def test_pair_missing_row(self):
        self.fails((D + "paired.log", "PAIR 70 full dynamic als -0.0001862 -0.0190346 0.0183991\n", ""),
                   "PAIR set t70 full")

    def test_route_count_vs_select(self):
        self.fails((D + "paired.log", "OBS 70 ST 1715 ", "OBS 70 ST 1700 ", -1),
                   "select ARM count t70 ST")

    def test_withs_denominator(self):
        self.fails((D + "paired.log", "OBS 70 withS 4584 ", "OBS 70 withS 4583 ", -1),
                   "withS denominator 70")

    def test_frozen_count(self):
        self.fails((D + "paired.log", "FROZEN 80 32", "FROZEN 80 31"), "FROZEN count 80")

    def test_check_cadence(self):
        self.fails((D + "paired.log", "CHECK 70 3000\n", ""), "CHECK cadence 70")

    def test_sample_counts(self):
        self.fails((D + "paired.log", "SAMPLE 70 D 1 31", "SAMPLE 70 D 1 30"),
                   "dynamic SAMPLE sentence")

    def test_reference_frozen_drift(self):
        self.fails((D + "reference.log", "REFERENCE 70 B 6299 0.17699742",
                    "REFERENCE 70 B 6299 0.1768587"), "frozen drift derivation changed")

    def test_reference_model_diff(self):
        self.fails((D + "reference.log", "MODEL 70 1534463 0 0", "MODEL 70 1534463 1 0"),
                   "model predictions differ 70")

    def test_guard_frozen_hold(self):
        self.fails((D + "guard.log", "FROZEN HOLD 70-B 70-C 80-B 80-C", "FROZEN HOLD 70-B 70-C"),
                   "guard frozen drift mismatch")

    def test_guard_current_ok(self):
        self.fails((D + "guard.log", "CURRENT OK\n", ""), "display guard current check missing")

    def test_display_schema(self):
        self.fails((D + "display.json", '"schema": 1', '"schema": 2'), "display schema/seed changed")

    def test_display_file_list(self):
        self.fails((D + "display.json", '"roles/prices.txt"', '"roles/prices2.txt"'),
                   "display file list changed")

    def test_display_hash_format(self):
        self.fails((D + "display.json", "50210cba", "50210cbg"),
                   "display hash format roles/prices.txt")

    def test_build_source_hash(self):
        self.fails((D + "build.log", "699420d11b3fd80f", "799420d11b3fd80f"),
                   "source hash mismatch stability/stream.cpp")

    def test_build_versions(self):
        self.fails((D + "build.log", "3.12.16 2.3.5 4.6.0", "3.12.16 2.3.5"),
                   "environment versions missing")

    def test_build_flags(self):
        self.fails((D + "build.log", "-fno-fast-math", "-ffast-math"),
                   "build command metadata changed")

    def test_tests_log_count(self):
        self.fails((D + "tests.log", "Ran 5 tests in 0.223s", "Ran 4 tests in 0.223s"),
                   "dispatch unit test count")

    def test_source_modes(self):
        self.fails(("stability/dispatch.py", 'MODES = ("base", "all", "als", "dynamic")',
                    'MODES = ("base", "all", "dynamic")'), "MODES changed")

    def test_source_probe_formula(self):
        self.fails(("stability/dispatch.py", "sample = z[:: len(z) // 64][:64]", "sample = z"),
                   "probe formula missing")

    def test_source_base_rule(self):
        self.fails(("stability/dispatch.py", 'if mode == "base":\n        return False',
                    'if mode == "base":\n        return True'), "base rule missing")

    def test_source_als_rule(self):
        self.fails(("stability/dispatch.py", 'return channel == "S"', 'return channel == "T"'),
                   "als rule changed")

    def test_source_freeze_list(self):
        self.fails(("stability/dispatch.py",
                    "for obj in (e, e.d, e.d.seen, e.tag, e.prof, e.post):",
                    "for obj in (e, e.d, e.d.seen, e.tag, e.prof):"),
                   "freeze object list changed")

    def test_source_audit_equality(self):
        self.fails(("stability/dispatch.py",
                    "if self.counts is not None:\n            self.counts[name, int(heap)] += 1\n            equal(ids, compact(z))",
                    "if self.counts is not None:\n            self.counts[name, int(heap)] += 1"),
                   "audit counts/equality changed")

    def test_source_pick_boundary(self):
        self.fails(("stability/dispatch.py", "ids = self.select.aux(z) if heap else compact(z)",
                    "ids = self.select.aux(z)"), "pick selector boundary changed")

    def test_source_latin(self):
        self.fails(("stability/dispatch_bench.py", "[3, 0, 2, 1]]", "[3, 0, 2, 2]]"),
                   "Latin rows invalid")

    def test_source_pair_list(self):
        self.fails(("stability/dispatch_bench.py",
                    "for k, l in [(1, 0), (2, 0), (3, 0), (2, 1), (3, 1), (3, 2)]:",
                    "for k, l in [(1, 0), (2, 0), (3, 0), (2, 1), (3, 1), (2, 2)]:"),
                   "PAIR comparison list changed")

    def test_source_bootstrap(self):
        self.fails(("stability/timing.py", "for _ in range(20):", "for _ in range(10):"),
                   "bootstrap size changed")

    def test_source_bridge_denominator(self):
        self.fails(("stability/bridge_check.py",
                    "if n != d.n * len(MODES) or any(x.flags.writeable for x in arrays):",
                    "if False or any(x.flags.writeable for x in arrays):"),
                   "bridge denominator check changed")

    def test_w_source_guard_removed(self):
        self.fails(("stability/exact.py", "if ok.any():", "if True:"),
                   "W selection guard changed")

    def test_w_source_unconditional_reduce(self):
        self.fails(("stability/exact.py", "    ok = col >= 0\n    if ok.any():",
                    "    ok = col >= 0\n    z = reduce(e.ease, ix, w)\n    if ok.any():"),
                   "unconditional W reduce present")

    def test_w_source_empty_branch_removed(self):
        self.fails(("stability/exact.py",
                    '    else:\n        primary = np.empty(0, "i4")\n        signal = np.empty(0, "f4")',
                    '    else:\n        primary = np.empty(0, "i4")'),
                   "empty W branch missing")

    def test_w_selector_import_changed(self):
        self.fails(("stability/selector.py",
                    "from exact import Live, Stream, equal, request, vector",
                    "from exact import Live, Stream, equal, vector"),
                   "selector request source changed")

    def test_w_dispatch_channel_guard(self):
        self.fails(("stability/dispatch.py", 'Only "all" ever switches this channel',
                    "Only base ever switches this channel"),
                   "W main channel guard changed")

    def test_w_engine_guard_changed(self):
        self.fails(("adaptive/engine.py", "if ok.any():", "if True:"),
                   "engine W guard changed")

    def test_w_doc_naming_tampered(self):
        self.fails(("stability/DEEPSEEK_DISPATCH.md", "W 是 EASE 全库主向量",
                    "W 是 Signed ALS 辅助向量", -1),
                   "W/S axis guard missing W 是 EASE 全库主向量")

    def test_w_doc_obsolete_claim(self):
        self.fails(("stability/DEEPSEEK_DISPATCH.md", "## 4. W/S 命名",
                    "## 4. W/S 命名\n\n所有 12,841 个请求都使用 W 主向量。"),
                   "obsolete W/S phrase present: 所有 12,841 个请求都使用")

    def test_unit_test_count(self):
        self.fails(("stability/test_dispatch.py", "def test_parallel_selector(self):",
                    "def parallel_selector(self):"), "dispatch unit test count")

    def test_guard_test_count(self):
        self.fails(("stability/test_display_guard.py", "def test_hash(self):", "def hash(self):"),
                   "display guard test count")


if __name__ == "__main__":
    unittest.main()
