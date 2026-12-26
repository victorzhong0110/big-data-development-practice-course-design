"""Positive and tamper-negative tests for the independent archive audit."""
import shutil
import tempfile
import unittest
from pathlib import Path

import independent_archive as audit_mod

ROOT = Path(__file__).resolve().parents[1]
D = "stability/evidence/dispatch/"
B = "stability/BRIDGE.md"


class ArchiveAudit(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name) / "repo"
        shutil.copytree(ROOT / "stability", self.root / "stability")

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
        self.assertEqual(out["profile"], {"n": 5151, "source_sorted": False, "ordered_sorted": True})
        self.assertEqual(out["orders"], {"0": [7, 4, 1], "1": [4, 2, 0], "2": [11, 6, 1]})
        self.assertEqual(out["edits"]["one"], {"users": 1, "entries": 1, "rows": 1321253, "union": 1321253})
        self.assertEqual(out["edits"]["order"], {"users": 5, "entries": 10, "rows": 1321252, "union": 1321252})
        self.assertEqual(out["edits"]["both"], {"users": 6, "entries": 11, "rows": 1321253, "union": 1321253})
        self.assertEqual(out["impact_rows"], 12)
        self.assertEqual(out["residual_rows"], 4)
        self.assertEqual(out["archive_rows"], 15)
        self.assertEqual(out["visible"], {"users": 6542, "items": 256685, "missing": 0})
        self.assertEqual(out["unexplained"], [1, 1])
        self.assertEqual(out["legacy_match"], ["C"])
        self.assertEqual(out["legacy_metrics"], {"A": 0.1684252, "B": 0.1793232, "C": 0.1801586})
        self.assertEqual(out["threads"], {"target": 27, "misses": {"1": 26, "2": 32, "3": 32, "4": 32, "8": 32}})
        self.assertEqual(out["bridge"], {"70": {"n": 6299, "calls": 25196, "arrays": 32},
                                           "80": {"n": 6542, "calls": 26168, "arrays": 32}})
        self.assertEqual(out["frozen_drift"], ["70-B", "70-C", "80-B", "80-C"])
        self.assertEqual(out["display_files"], 15)
        self.assertEqual(out["archive_fingerprints"], 3)
        self.assertEqual(out["build_versions"], "3.12.16 2.3.5 4.6.0")

    def test_positive_copy(self):
        out = audit_mod.audit(self.root)
        self.assertEqual(out["visible"]["users"], 6542)
        self.assertEqual(out["channels"]["Half365"], {"total": 32, "users": 27, "a_overlap": 6, "b_overlap": 4})

    def test_bridge_order_sentence(self):
        self.fails((B, "排序前后产生 7 个不同位置，涉及 4 人，1 人换片", "排序前后产生 6 个不同位置，涉及 4 人，1 人换片"),
                   "BRIDGE order sentence")

    def test_bridge_sorted_live_sentence(self):
        self.fails((B, "还有 4 个位置不同，涉及 2 人", "还有 5 个位置不同，涉及 2 人"),
                   "BRIDGE sorted-vs-live sentence")

    def test_profile_flags(self):
        self.fails((D + "order.log", "PROFILE 5151 False True", "PROFILE 5151 True True"),
                   "PROFILE sorted flags changed")

    def test_profile_denominator(self):
        self.fails((D + "order.log", "PROFILE 5151 False True", "PROFILE 5150 False True"),
                   "PROFILE denominator mismatch")

    def test_order_additivity(self):
        self.fails((D + "order.log", "ORDER 0 7 4 1", "ORDER 0 8 4 1"),
                   "ORDER additivity changed")

    def test_edit_counts(self):
        self.fails((D + "influence.log", "EDIT one 1 1 1321253", "EDIT one 1 2 1321253"),
                   "influence EDIT counts changed")

    def test_edit_union(self):
        self.fails((D + "influence.log", "EDIT one 1 1 1321253", "EDIT one 1 1 1321254"),
                   "influence union/row counts changed")

    def test_impact_n(self):
        self.fails((D + "influence.log", "IMPACT 70 one B 6299 6214", "IMPACT 70 one B 6298 6214"),
                   "IMPACT n 70 one B")

    def test_impact_one_both(self):
        self.fails((D + "influence.log", "IMPACT 70 one B 6299 6214", "IMPACT 70 one B 6299 6213"),
                   "IMPACT one/both differ 70 B")

    def test_impact_order_changes(self):
        self.fails((D + "influence.log", "IMPACT 70 order B 6299 0 0 0 0.17699742",
                    "IMPACT 70 order B 6299 1 0 0 0.17699742"),
                   "IMPACT order changes 70 B")

    def test_impact_order_ndcg(self):
        self.fails((D + "influence.log", "IMPACT 70 order C 6299 0 0 0 0.17833336",
                    "IMPACT 70 order C 6299 0 0 0 0.17833335"),
                   "IMPACT order NDCG mismatch 70 C")

    def test_impact_one_frozen(self):
        self.fails([(D + "influence.log", "IMPACT 70 one B 6299 6214 3834 1002 0.17685872",
                     "IMPACT 70 one B 6299 6214 3834 1002 0.17000000"),
                    (D + "influence.log", "IMPACT 70 both B 6299 6214 3834 1002 0.17685872",
                     "IMPACT 70 both B 6299 6214 3834 1002 0.17000000")],
                   "IMPACT one NDCG vs FROZEN 70 B")

    def test_residual_nonzero(self):
        self.fails((D + "influence.log", "RESIDUAL 70 B 0", "RESIDUAL 70 B 1"),
                   "RESIDUAL nonzero 70 B")

    def test_influence_sentence(self):
        self.fails((B, "有 5961 人前十有序列表改变", "有 5960 人前十有序列表改变"),
                   "BRIDGE influence sentence")

    def test_influence_table_row(self):
        self.fails((B, "| 只换一位用户的一个候选位 | 1,321,253 | 6214 / 5886 | 6437 / 5961 |",
                    "| 只换一位用户的一个候选位 | 1,321,253 | 6213 / 5886 | 6437 / 5961 |"),
                   "BRIDGE influence table row 只换一位用户的一个候选位")

    def test_influence_boundary_sentence(self):
        self.fails((B, "单个候选位可同时改变并集大小、分组与特征，不是对单一树节点的因果定位。", ""),
                   "BRIDGE missing 单个候选位可同时改变并集大小、分组与特征，不是对单一树节点的因果定位。")

    def test_archive_row_count(self):
        self.fails((D + "archive.log", "ARCHIVE current C 10 6542 5961 2693 897\n", ""),
                   "ARCHIVE row count changed")

    def test_archive_table_row(self):
        self.fails((B, "| 实时生成训练和验证候选 | 1 | 7 | 6437 | 6533 | 5961 |",
                    "| 实时生成训练和验证候选 | 1 | 7 | 6437 | 6532 | 5961 |"),
                   "BRIDGE archive table row current")

    def test_archive_n(self):
        self.fails((D + "archive.log", "ARCHIVE current C 10 6542 5961 2693 897",
                    "ARCHIVE current C 10 6541 5961 2693 897"), "ARCHIVE n current C 10")

    def test_archive_bounds(self):
        self.fails((D + "archive.log", "ARCHIVE current A 10 6542 1 1 0",
                    "ARCHIVE current A 10 6542 1 1 2"), "ARCHIVE bounds current A 10")

    def test_archive_embedded_drift(self):
        self.fails((D + "archive.log", "DRIFT 80 D90 54 4 0", "DRIFT 80 D90 53 4 0"),
                   "ARCHIVE embedded DRIFT changed")

    def test_visible_legacy_mismatch(self):
        self.fails((D + "visible.log", "ARCHIVE legacy B 30 6542 5 1 0",
                    "ARCHIVE legacy B 30 6542 4 1 0"), "visible legacy mismatch B 30")

    def test_visible_denominator(self):
        self.fails((D + "visible.log", "VISIBLE 6542 256685 0", "VISIBLE 6541 256685 0"),
                   "visible denominator/missing changed")

    def test_visible_missing(self):
        self.fails((D + "visible.log", "VISIBLE 6542 256685 0", "VISIBLE 6542 256685 1"),
                   "visible denominator/missing changed")

    def test_visible_channel_nonzero(self):
        self.fails((D + "visible.log", "CHANNEL D90 0 0 0 0", "CHANNEL D90 1 1 0 0"),
                   "visible channel not zero D90")

    def test_visible_unexplained(self):
        self.fails((D + "visible.log", "UNEXPLAINED 1 1", "UNEXPLAINED 1 2"),
                   "UNEXPLAINED changed")

    def test_visible_partition(self):
        self.fails((D + "visible.log", "CHANNEL Half365 32 27 6 4", "CHANNEL Half365 32 27 5 4"),
                   "visible A/B changed partition")

    def test_visible_sentence(self):
        self.fails((B, "EASE 在 27 人中有 32 个名次不同", "EASE 在 27 人中有 31 个名次不同"),
                   "BRIDGE visible sentence")

    def test_visible_attribution_boundary(self):
        self.fails((B, "不能把全部残差归给 EASE 或把两组人数简单相加", "不能把全部残差归给其他项"),
                   "BRIDGE visible attribution boundary")

    def test_bridge_page_scope(self):
        self.fails((B, "旧页面没有 t70 逐人列表，也没有 A/B 完整百位，不能认证那些位置。", "旧页面包含全部用户列表。"),
                   "BRIDGE old page scope")

    def test_bridge_storage_boundary(self):
        self.fails((B, "仓库不保存用户级榜单、页面数据、权重或画像。", ""),
                   "BRIDGE storage boundary")

    def test_bridge_fingerprint_separation(self):
        self.fails((B, "二者不可互相覆盖", "二者可以互相覆盖"),
                   "BRIDGE fingerprint separation")

    def test_bridge_version_recommendation(self):
        self.fails((B, "禁止静默放宽阈值", "允许静默放宽阈值"),
                   "BRIDGE version switch recommendation")

    def test_bridge_readonly_boundary(self):
        self.fails((B, "共享数组的 Python 只读标记不能防止 C++ 越界写入。", ""),
                   "BRIDGE read-only boundary")

    def test_legacy_match(self):
        self.fails((D + "legacy.log", "MATCH C", "MATCH A C"), "LEGACY MATCH changed")

    def test_legacy_metric(self):
        self.fails((D + "legacy.log", "METRIC B 0.1793232", "METRIC B 0.1793200"),
                   "LEGACY METRIC vs FROZEN B")

    def test_legacy_drift_vs_probe(self):
        self.fails((D + "legacy.log", "LEGACY 80 D90 54 4 0", "LEGACY 80 D90 53 4 0"),
                   "legacy/probe DRIFT mismatch 80 D90")

    def test_probe_transfer(self):
        self.fails((D + "probe.log",
                    "TRANSFER 80 batch_live 0.1684252 0.1793232 0.1801586 1",
                    "TRANSFER 80 batch_live 0.1684252 0.1793232 0.1801586 0"),
                   "probe TRANSFER mismatch 80 batch_live")

    def test_probe_drift_row(self):
        self.fails((D + "probe.log", "DRIFT 70 D90 7 2 0", "DRIFT 70 D90 6 2 0"),
                   "BRIDGE drift row")

    def test_probe_train_set(self):
        self.fails((D + "probe.log", "TRAIN_SET batch 1321253", "TRAIN_SET batch 1321252"),
                   "probe TRAIN_SET changed")

    def test_bridge_drift_table(self):
        self.fails((B, "| t70 | 0/0/0 | 7/2/0 | 0/0/0 | 44/22/0 |",
                    "| t70 | 0/0/0 | 7/2/0 | 0/0/0 | 44/22/1 |"),
                   "BRIDGE drift row")

    def test_threads_target(self):
        self.fails((D + "threads.log", "TARGET 27", "TARGET 26"),
                   "TARGET vs visible users")

    def test_threads_digest(self):
        self.fails((D + "threads.log", "THREADS 2 eb5aa604", "THREADS 2 fb5aa604"),
                   "thread digest groups changed")

    def test_threads_misses(self):
        self.fails((D + "threads.log",
                    "eb5aa6044aad07cd34f483896c3e4bd6143d2fdf58d1c5ffe003fef373b8ec6c 32",
                    "eb5aa6044aad07cd34f483896c3e4bd6143d2fdf58d1c5ffe003fef373b8ec6c 33"),
                   "thread misses vs visible")

    def test_bridge_threads_sentence(self):
        self.fails((B, "仍差 26 处", "仍差 25 处"), "BRIDGE threads sentence")

    def test_bridge_calls(self):
        self.fails((D + "bridge.log", "BRIDGE 70 6299 25196 32", "BRIDGE 70 6299 25195 32"),
                   "BRIDGE calls 70")

    def test_bridge_sentence(self):
        self.fails((B, "共 51,364 次调用无差异", "共 51,365 次调用无差异"),
                   "BRIDGE bridge sentence")

    def test_frozen_table_row(self):
        self.fails((B, "| t70 | B | .1768587 | .17699742 | .07269098 | 1055 |",
                    "| t70 | B | .1768587 | .17699743 | .07269098 | 1055 |"),
                   "BRIDGE frozen/reference row")

    def test_reference_frozen_drift(self):
        self.fails((D + "reference.log", "REFERENCE 70 B 6299 0.17699742",
                    "REFERENCE 70 B 6299 0.1768587"), "frozen drift derivation changed")

    def test_reference_model(self):
        self.fails((D + "reference.log", "MODEL 80 1647261 0 0", "MODEL 80 1647261 0 1"),
                   "model predictions differ 80")

    def test_archive_fp_keys(self):
        self.fails((D + "archive.json", '"A": "19456043062e6cdb', '"D": "19456043062e6cdb'),
                   "archive fingerprint keys changed")

    def test_archive_fp_format(self):
        self.fails((D + "archive.json", "19456043062e6cdb", "z9456043062e6cdb"),
                   "archive fingerprint format A")

    def test_display_schema(self):
        self.fails((D + "display.json", '"schema": 1', '"schema": 2'),
                   "display schema/seed changed")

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

    def test_guard_current_ok(self):
        self.fails((D + "guard.log", "CURRENT OK\n", ""), "display guard current check missing")

    def test_guard_frozen_hold(self):
        self.fails((D + "guard.log", "FROZEN HOLD 70-B 70-C 80-B 80-C", "FROZEN HOLD 70-B 70-C"),
                   "guard frozen drift mismatch")

    def test_guard_archive_tests(self):
        self.fails((D + "guard_archive.log", "Ran 5 tests in 0.076s", "Ran 4 tests in 0.076s"),
                   "archive guard test count")

    def test_guard_archive_mismatch_missing(self):
        self.fails((D + "guard_archive.log", "ValueError: ordered list mismatch A B C\n", ""),
                   "archive guard expected mismatch missing")

    def test_guard_archive_match_rejected(self):
        self.fails((D + "guard_archive.log", "ValueError: ordered list mismatch A B C",
                    "ValueError: ordered list mismatch A B C\nARCHIVED LISTS MATCH"),
                   "archive guard must reject current research version")

    def test_tests_log_count(self):
        self.fails((D + "tests.log", "Ran 5 tests in 0.223s", "Ran 4 tests in 0.223s"),
                   "dispatch unit test count")

    def test_source_tag_order_copy(self):
        self.fails(("stability/tag_order.py", "ordered = source.copy()", "ordered = source"),
                   "tag_order sorted copy")

    def test_source_tag_order_sort(self):
        self.fails(("stability/tag_order.py", "ordered.sort_indices()", "pass"),
                   "tag_order sort_indices")

    def test_source_tag_influence_guard(self):
        self.fails(("stability/tag_influence.py", "changed.sum() != 6 or swap.sum() != 1",
                    "changed.sum() != 5 or swap.sum() != 1"),
                   "tag_influence perturbation guard")

    def test_source_tag_influence_threeway(self):
        self.fails(("stability/tag_influence.py", '("order", changed & ~swap)', '("order", swap)'),
                   "tag_influence three-way edits")

    def test_source_archive_depths(self):
        self.fails(("stability/archive_check.py", "for n in (30, 30, 10)", "for n in (30, 30, 11)"),
                   "archive visible depths")

    def test_source_archive_no_exec(self):
        self.fails(("stability/archive_check.py", "import json", "import json\nimport subprocess"),
                   "archive script must not execute page")

    def test_source_archive_guard_n(self):
        self.fails(("stability/archive_guard.py", "n = 6542", "n = 6541"),
                   "archive guard denominator")

    def test_source_archive_guard_depths(self):
        self.fails(("stability/archive_guard.py", "(30, 30, 10)", "(30, 30, 11)"),
                   "archive guard depths")

    def test_source_legacy_failclosed(self):
        self.fails(("stability/legacy_check.py", "if actual != expected:", "if False:"),
                   "legacy inequality check")

    def test_source_visible_print(self):
        self.fails(("stability/visible_drift.py",
                    'print("VISIBLE", len(rows), sum(len(p[-2]) for p in rows), missing)',
                    'print("VISIBLE", len(rows), missing)'), "visible count print")

    def test_source_threads_list(self):
        self.fails(("stability/ease_threads.py", "for n in (1, 2, 3, 4, 8):",
                    "for n in (1, 2, 4, 8):"), "threads thread list")

    def test_source_threads_confirm_guard(self):
        self.fails(("stability/ease_threads.py", "if misses == 0 and digest not in emitted:",
                    "if True:"), "threads CONFIRM guard")

    def test_source_bridge_selector(self):
        self.fails(("stability/bridge.py", "Selector(root, verify=False)", "Selector(root, verify=True)"),
                   "bridge per-worker selector")

    def test_source_bridge_check_denom(self):
        self.fails(("stability/bridge_check.py",
                    "if n != d.n * len(MODES) or any(x.flags.writeable for x in arrays):",
                    "if False or any(x.flags.writeable for x in arrays):"),
                   "bridge denominator/freeze check")

    def test_source_bridge_reference_fit(self):
        self.fails(("stability/bridge_reference.py", 'model = Window(loc(50), 42).fit("cross")',
                    'model = Window(loc(70), 42).fit("cross")'), "bridge reference fit")

    def test_source_display_path(self):
        self.fails(("stability/display_guard.py",
                    'Path("stability/evidence/dispatch/display.json").read_text()',
                    'Path("stability/evidence/dispatch/display2.json").read_text()'),
                   "display guard research fingerprint path")

    def test_source_bridge_run_sequence(self):
        self.fails(("stability/bridge_run.sh", "python3 -u stability/batch_probe.py",
                    "python3 -u stability/other_probe.py"), "bridge_run sequence")


if __name__ == "__main__":
    unittest.main()
