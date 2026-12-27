"""Tamper-negative and small-sample tests for the pure-stdlib discovery audit."""

import itertools
import random
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from independent_discovery import (
    AuditError,
    ROOT,
    choose_policy,
    decay_weight,
    early_bucket,
    expected_ndcg,
    full_utc_days_after,
    is_cold,
    log2_bucket,
    matched_pick,
    ndcg_for_order,
    prepare_policy,
    shortlist_indices,
    text,
    validate_all,
    validate_attribution_dates,
    validate_cold,
    validate_drift,
    validate_early,
    validate_preview,
    validate_source_guards,
    validate_tails,
    validate_ties,
)


def reject(fn, rel, old, new, count=1):
    src = text(ROOT, rel)
    if old not in src:
        raise AssertionError("anchor not found in %s: %r" % (rel, old))
    ov = {rel: src.replace(old, new, count)}
    try:
        fn(ROOT, ov)
    except AuditError:
        return
    raise AssertionError("validator accepted tamper in %s: %r -> %r" % (rel, old, new))


def brute_expected(y, scores, positives):
    n = len(y)
    best = 0.0
    count = 0
    for perm in itertools.permutations(range(n)):
        if any(scores[perm[i]] < scores[perm[i + 1]] for i in range(n - 1)):
            continue
        best += ndcg_for_order(y, perm, positives)
        count += 1
    return best / count


class Positive(unittest.TestCase):
    def test_full_audit(self):
        out = validate_all(ROOT)
        self.assertEqual(len(out["cold"]["arms"]), 20)
        self.assertEqual(len(out["tails"]["arms"]), 20)
        self.assertEqual(len(out["drift"]["drifts"]), 10)
        self.assertEqual(len(out["attribution"]["effect"]), 8)
        self.assertEqual(out["guards"]["test_defs"], 28)

    def test_source_guards(self):
        self.assertTrue(validate_source_guards(ROOT))


class SmallAlgorithms(unittest.TestCase):
    def test_expected_ndcg_matches_bruteforce_small(self):
        cases = [
            ([0, 1, 0, 0], [1, 1, 0, 0], 1),
            ([1, 0, 1, 0], [2, 1, 1, 0], 2),
            ([1, 1, 0, 0, 0], [3, 2, 2, 1, 0], 2),
            ([0, 0, 1, 1], [1, 1, 1, 0], 2),
        ]
        for y, scores, positives in cases:
            self.assertAlmostEqual(expected_ndcg(y, scores, positives),
                                   brute_expected(y, scores, positives), places=12)

    def test_expected_ndcg_strict_order(self):
        y = [0, 1, 0, 1, 0]
        scores = [5, 4, 3, 2, 1]
        self.assertAlmostEqual(expected_ndcg(y, scores, 2),
                               ndcg_for_order(y, list(range(5)), 2), places=12)

    def test_expected_ndcg_tie_crosses_tenth(self):
        y = [0] * 10 + [1, 0]
        scores = [1] * 11 + [0]
        ideal = [1.0 / __import__("math").log2(i + 2) for i in range(10)]
        self.assertAlmostEqual(expected_ndcg(y, scores, 1), sum(ideal) / 11, places=12)

    def test_expected_ndcg_all_equal(self):
        n, p = 12, 3
        y = [1] * p + [0] * (n - p)
        scores = [7] * n
        ideal = [1.0 / __import__("math").log2(i + 2) for i in range(10)]
        want = (p / n) * sum(ideal) / sum(ideal[: min(10, p)])
        self.assertAlmostEqual(expected_ndcg(y, scores, p), want, places=12)

    def test_expected_ndcg_zero_positives_rejected(self):
        with self.assertRaises(AuditError):
            expected_ndcg([0, 0], [1, 0], 0)

    def test_shortlist_tie_at_cutoff(self):
        self.assertEqual(shortlist_indices([5, 4, 4, 4, 1], [False] * 5, width=2),
                         [0, 1, 2, 3])
        self.assertEqual(shortlist_indices([5, 4, 4, 4, 1], [False] * 5, width=3),
                         [0, 1, 2, 3])
        self.assertEqual(shortlist_indices([5, 4, 4, 4, 1], [True, False, False, False, False], width=2),
                         [1, 2, 3])
        self.assertEqual(shortlist_indices([5, 4, 4], [False] * 3, width=10), [0, 1, 2])

    def test_matched_pick_without_replacement(self):
        bucket = {1: 0, 2: 0, 3: 0, 4: 1}
        picked = matched_pick([1, 2, 3, 4], [1, 2], bucket, random.Random(11))
        self.assertEqual(len(picked), 2)
        self.assertEqual(len(set(picked)), 2)
        self.assertTrue(all(bucket[x] == 0 for x in picked))
        self.assertEqual(matched_pick([1, 2, 3, 4], [4], bucket, random.Random(0)), [4])
        self.assertEqual(matched_pick([1, 2, 3, 4], [1, 2], bucket, random.Random(11)), picked)

    def test_matched_pick_empty_bucket_rejected(self):
        bucket = {1: 0, 2: 1}
        with self.assertRaises(AuditError):
            matched_pick([1, 2], [2, 2], bucket, random.Random(1))

    def test_prepare_policy_seats(self):
        code = {1: 0b0001, 2: 0b0010, 3: 0b0001, 4: 0b0100, 5: 0b1000}
        c = [1, 2]
        b = [1, 2, 3, 4, 5, 0, -1]
        original, extras, unfamiliar, linked, seats = prepare_policy(c, b, 0b0011, 5, code)
        self.assertEqual(original, [1, 2])
        self.assertEqual(extras, [3, 4, 5])
        self.assertEqual(unfamiliar, [4, 5])
        self.assertEqual(linked, [])
        self.assertEqual(seats, 1)
        self.assertEqual(prepare_policy(c, b, 0b0011, 20, code)[4], 1)
        wide = {1: 0b00001, 2: 0b00010, 3: 0b00100, 4: 0b01000, 5: 0b10000}
        self.assertEqual(prepare_policy([1, 2], [3, 4, 5], 0b11111, 20, wide)[4], 2)
        self.assertEqual(prepare_policy([1, 2], [3, 4, 5], 0b00111, 20, wide)[4], 1)
        self.assertEqual(prepare_policy([1, 2], [3, 4, 5], 0b11111, 4, wide)[4], 0)
        self.assertEqual(prepare_policy(c, b, 0, 20, code)[4], 0)
        self.assertEqual(prepare_policy(c, b, 0, 20, code)[2:4], ([], []))

    def test_prepare_policy_original_outside_blocks(self):
        code = {1: 0b0101}
        self.assertEqual(prepare_policy([1], [], 0b0001, 20, code)[4], 0)

    def test_choose_policy_bounds(self):
        self.assertEqual(choose_policy([1, 2, 3], [7, 8], 2, None), [1, 7, 8])
        self.assertEqual(choose_policy([1, 2, 3], [7, 8], 1, None), [1, 2, 7])
        self.assertEqual(choose_policy([1, 2, 3], [7], 2, None), [1, 2, 7])
        self.assertEqual(choose_policy([1, 2, 3], [], 2, None), [1, 2, 3])
        self.assertEqual(choose_policy([1, 2, 3], [7, 8], 0, None), [1, 2, 3])

    def test_cold_boundary_is_inclusive(self):
        cut = 2000 * 86400
        self.assertTrue(is_cold(cut - 90 * 86400, cut))
        self.assertFalse(is_cold(cut - 90 * 86400 - 1, cut))

    def test_early_bucket_is_strict(self):
        self.assertTrue(early_bucket(7 * 86400 - 1, 7))
        self.assertFalse(early_bucket(7 * 86400, 7))

    def test_full_utc_days_boundary(self):
        end = 31 * 86400
        self.assertTrue(full_utc_days_after(0, end))
        self.assertFalse(full_utc_days_after(1, end))

    def test_decay_weight(self):
        tmax = 100 * 86400
        self.assertEqual(decay_weight(tmax, tmax), 1.0)
        self.assertAlmostEqual(decay_weight(tmax - 365 * 86400, tmax), 0.5, places=12)
        self.assertGreater(decay_weight(tmax - 100, tmax), decay_weight(tmax - 200, tmax))

    def test_log2_bucket(self):
        self.assertEqual([log2_bucket(x) for x in (1, 2, 3, 4, 7, 8, 9)], [0, 1, 1, 2, 2, 3, 3])
        with self.assertRaises(AuditError):
            log2_bucket(0)


class ColdTamper(unittest.TestCase):
    rel = "discovery/evidence/cold.log"

    def test_catalog_wall(self):
        reject(validate_cold, self.rel, "3749 32534 0.305", "3749 32534 -0.305")

    def test_catalog_duplicate_window(self):
        reject(validate_cold, self.rel, "CATALOG 80 ", "CATALOG 70 ")

    def test_cold_width(self):
        reject(validate_cold, self.rel, "0.088908 0.080792 0.133353 0.165854",
               "0.088908 0.080792 0.133353")

    def test_cold_hit_count_rate(self):
        reject(validate_cold, self.rel, "COLD 70 global 0.00211232 0.0130663 0.01427623 43 11",
               "COLD 70 global 0.00211232 0.0130663 0.01427623 430 11")

    def test_cold_cost_order(self):
        reject(validate_cold, self.rel, "0.080792 0.133353", "0.180792 0.133353")

    def test_random_not_seed_mean(self):
        reject(validate_cold, self.rel, "RANDOM 70 0.00385983", "RANDOM 70 0.00386983")

    def test_gap_ci_order(self):
        reject(validate_cold, self.rel, "GAP 70 personal global 0.00298224 0.00154098",
               "GAP 70 personal global 0.00298224 0.00354098")

    def test_gap_mean_relation(self):
        reject(validate_cold, self.rel, "GAP 70 personal global 0.00298224",
               "GAP 70 personal global 0.00299224")

    def test_cold_doc_claim(self):
        reject(validate_cold, "discovery/COLD.md", "约 14.6% 和 14.8%", "约 14.7% 和 14.8%")

    def test_gap_duplicate(self):
        reject(validate_cold, self.rel, "GAP 70 recent personal ", "GAP 70 personal global ")


class EarlyTamper(unittest.TestCase):
    rel = "discovery/evidence/early.log"

    def test_early_counts(self):
        reject(validate_early, self.rel, "EARLY 70 892 ", "EARLY 70 891 ")

    def test_score_duplicate(self):
        reject(validate_early, self.rel, "SCORE 70 0p ", "SCORE 70 1v ")

    def test_diff_mean_relation(self):
        reject(validate_early, self.rel, "DIFF 70 1v 0p 0.02709561", "DIFF 70 1v 0p 0.02719561")

    def test_score_missing(self):
        src = text(ROOT, self.rel)
        line = [x for x in src.splitlines() if x.startswith("SCORE 80 28p ")][0]
        reject(validate_early, self.rel, line + "\n", "")

    def test_early_doc_claim(self):
        reject(validate_early, "discovery/COLD.md", ".00316 / .01537", ".00317 / .01537")

    def test_diff_ci_order(self):
        reject(validate_early, self.rel, "DIFF 80 7p 7v 0.00029118 -1.37e-06",
               "DIFF 80 7p 7v 0.00029118 0.00039118")


class TiesTamper(unittest.TestCase):
    rel = "discovery/evidence/tie.log"

    def test_exact_mean_relation(self):
        reject(validate_ties, self.rel, "EXACT 70 1 0.03819643 0.03678832 0.03933257 0.00113613",
               "EXACT 70 1 0.03819643 0.03678832 0.03933257 0.00123613")

    def test_exact_duplicate(self):
        reject(validate_ties, self.rel, "EXACT 70 7 ", "EXACT 70 1 ")

    def test_target_n(self):
        reject(validate_ties, self.rel, "TARGET 70 1 1620", "TARGET 70 1 1619")

    def test_target_vs_early(self):
        reject(validate_ties, self.rel, "TARGET 70 1 1620 0.0360721", "TARGET 70 1 1620 0.0361721")

    def test_check_order_count(self):
        reject(validate_ties, self.rel, "0.03253073 0.03504895 0.0935879 45",
               "0.03253073 0.03504895 0.0935879 44")

    def test_check_duplicate_kind(self):
        reject(validate_ties, self.rel, "CHECK 70 1 shuffle ", "CHECK 70 1 order ")

    def test_check_width(self):
        reject(validate_ties, self.rel, "0.03676963 0.03745735 0.03832353 50 0.00173223 0.00056299 0.00306333",
               "0.03676963 0.03745735 0.03832353 50 0.00173223 0.00056299")

    def test_ties_doc_claim(self):
        reject(validate_ties, "discovery/TIES.md", "个人类型跑赢 45 次", "个人类型跑赢 44 次")


class TailsTamper(unittest.TestCase):
    rel = "discovery/evidence/tails.log"

    def test_info_values(self):
        reject(validate_tails, self.rel, "INFO 70 6299 3274 ", "INFO 70 6299 3275 ")

    def test_info_width(self):
        reject(validate_tails, self.rel, "0.117089 0.109816 0.187916 0.336615",
               "0.117089 0.109816 0.187916")

    def test_follow_values(self):
        reject(validate_tails, self.rel, "FOLLOW 70 C 381 5 227 53", "FOLLOW 70 C 382 5 227 53")

    def test_arm_embedded_label(self):
        reject(validate_tails, self.rel, " COVER ", " COVFR ")

    def test_arm_time_order(self):
        reject(validate_tails, self.rel, "TIME 0.004413 0.002013 0.002806 0.080002",
               "TIME 0.004413 0.003013 0.002806 0.080002")

    def test_counts_vs_arm(self):
        reject(validate_tails, self.rel, "COUNTS 70 C 229.0", "COUNTS 70 C 230.0")

    def test_vs_c_relation(self):
        reject(validate_tails, self.rel, "VS_C 70 link1 -0.00163374", "VS_C 70 link1 -0.00173374")

    def test_paired_gate(self):
        reject(validate_tails, self.rel, "0.00469916 0.00247658 0.00711224 0.0043499 0.00228608 0.00657247 1",
               "0.00469916 0.00247658 0.00711224 0.0043499 0.00228608 0.00657247 0")

    def test_group_partition(self):
        reject(validate_tails, self.rel, "GROUP 70 link1 short 287 ", "GROUP 70 link1 short 286 ")

    def test_group_duplicate(self):
        reject(validate_tails, self.rel, "GROUP 70 link1 mid ", "GROUP 70 link1 short ")

    def test_tails_doc_head_claim(self):
        reject(validate_tails, "discovery/TAILS.md", "366.4 / 372", "366.5 / 372")

    def test_arm_coverage_missing(self):
        src = text(ROOT, self.rel)
        line = [x for x in src.splitlines() if x.startswith("ARM 80 dm ")][0]
        reject(validate_tails, self.rel, line + "\n", "")


class AttributionDatesTamper(unittest.TestCase):
    rel = "discovery/evidence/attribution.log"

    def test_aligned_count(self):
        reject(validate_attribution_dates, "discovery/evidence/dates.log",
               "ALIGNED 70 222908", "ALIGNED 70 222909")

    def test_aligned_duplicate(self):
        reject(validate_attribution_dates, "discovery/evidence/dates.log",
               "ALIGNED 80 226357", "ALIGNED 70 226357")

    def test_opportunity_values(self):
        reject(validate_attribution_dates, self.rel, "OPPORTUNITY 70 6299 3274 ",
               "OPPORTUNITY 70 6299 3275 ")

    def test_effect_net_mean(self):
        reject(validate_attribution_dates, self.rel, "EFFECT 70 firstU 164.0 ", "EFFECT 70 firstU 165.0 ")

    def test_effect_coverage_missing(self):
        src = text(ROOT, self.rel)
        line = [x for x in src.splitlines() if x.startswith("EFFECT 80 anyLinked ")][0]
        reject(validate_attribution_dates, self.rel, line + "\n", "")

    def test_source_decomposition(self):
        reject(validate_attribution_dates, self.rel, "SOURCE 70 total 0.00430517",
               "SOURCE 70 total 0.00440517")

    def test_source_ci_order(self):
        reject(validate_attribution_dates, self.rel, "SOURCE 70 filter 6.832e-05 -0.00018151",
               "SOURCE 70 filter 6.832e-05 0.00018151")

    def test_attribution_doc_claim(self):
        reject(validate_attribution_dates, "discovery/TAILS.md", "| +.4305 | +.4015 |",
               "| +.4306 | +.4015 |")


class PreviewTamper(unittest.TestCase):
    rel = "discovery/evidence/preview.log"

    def test_open_values(self):
        reject(validate_preview, self.rel, "OPEN 70 6299 all", "OPEN 70 6300 all")

    def test_valid_values(self):
        reject(validate_preview, self.rel, "VALID 70 6299 3274 2571", "VALID 70 6299 3275 2571")

    def test_ms_order(self):
        reject(validate_preview, self.rel, "MS 70 request 4.805609 4.178734 8.709492 14.029803",
               "MS 70 request 4.805609 9.178734 8.709492 14.029803")

    def test_ms_combined_vs_request(self):
        reject(validate_preview, self.rel, "MS 70 combined 5.125071 4.459227 9.140282 14.478185",
               "MS 70 combined 4.125071 4.459227 9.140282 14.478185")

    def test_ms_coverage_missing(self):
        src = text(ROOT, self.rel)
        line = [x for x in src.splitlines() if x.startswith("MS 80 combined ")][0]
        reject(validate_preview, self.rel, line + "\n", "")

    def test_preview_doc_claim(self):
        reject(validate_preview, "discovery/PREVIEW.md", "5.125", "1.125")


class DriftTamper(unittest.TestCase):
    rel = "discovery/evidence/drift.log"

    def test_pool_count(self):
        reject(validate_drift, self.rel, "POOL 50 42 5151 514000 1321253 45548 72279\n", "")

    def test_edit_flag(self):
        reject(validate_drift, self.rel, "[12, 13]", "[12, 14]")

    def test_fit_bins(self):
        reject(validate_drift, self.rel,
               "[102, 255, 254, 255, 255, 255, 255, 255, 255, 255, 102, 102, 102, 5]",
               "[102, 255, 254, 255, 255, 255, 255, 255, 255, 255, 102, 102, 102]")

    def test_fit_cpu_total(self):
        reject(validate_drift, self.rel, "FIT60 AA 27.484 ", "FIT60 AA 27.584 ")

    def test_arm_vs_tails_link1(self):
        reject(validate_drift, self.rel, "ARM 70 AA 3274 396 0.17669963",
               "ARM 70 AA 3274 396 0.17679963")

    def test_drift_width(self):
        reject(validate_drift, self.rel, "24 26 44 51 ", "24 26 44 ")

    def test_drift_inclusion_exclusion(self):
        reject(validate_drift, self.rel, "DRIFT 70 AA BB 2809 3090 302 21",
               "DRIFT 70 AA BB 2809 3091 302 21")

    def test_drift_ci_order(self):
        reject(validate_drift, self.rel, "-0.00018241 -0.00110301 0.00070323",
               "-0.00018241 0.00110301 0.00070323")

    def test_drift_same_order_count(self):
        reject(validate_drift, self.rel, " 658 61 20 203 ", " 658 61 21 203 ")

    def test_drift_base_vs_mechanism(self):
        mech_rel = "stability/evidence/mechanism/trees.log"
        src = text(ROOT, mech_rel)
        anchor = "CHANGE 70 AA BB C 5886 2809 1002"
        if anchor not in src:
            raise AssertionError("mechanism anchor missing")
        ov = {mech_rel: src.replace(anchor, "CHANGE 70 AA BB C 5886 2810 1002", 1)}
        try:
            validate_drift(ROOT, ov)
        except AuditError:
            return
        raise AssertionError("drift accepted mechanism C swap mismatch")

    def test_drift_doc_claim(self):
        reject(validate_drift, "discovery/DRIFT.md", "2809 + 302 − 21 = 3090", "2809 + 302 − 21 = 3091")


class SourceGuardTamper(unittest.TestCase):
    def test_content_cut(self):
        reject(validate_source_guards, "discovery/content.py", "CUT = {70: 1476381981, 80: 1538547585}",
               "CUT = {70: 1476381982, 80: 1538547585}")

    def test_content_missing(self):
        reject(validate_source_guards, "discovery/content.py",
               'MISSING = "(no genres listed)"', 'MISSING = "(unknown)"')

    def test_content_freq_guard(self):
        reject(validate_source_guards, "discovery/content.py",
               "freq * 20 <= len(codes)", "freq * 20 < len(codes)")

    def test_cold_cutoff(self):
        reject(validate_source_guards, "discovery/cold.py",
               "cold = first >= CUT[w] - 90 * 86400", "cold = first >= CUT[w] - 91 * 86400")

    def test_cold_profile_leak(self):
        reject(validate_source_guards, "discovery/cold.py",
               "def profile(d, cold, vec, i):", "def profile(d, cold, vec, i):\n    leak = d.y")

    def test_prepare_past_cut(self):
        reject(validate_source_guards, "research/prepare.py", "past = t < cut", "past = t <= cut")

    def test_early_age(self):
        reject(validate_source_guards, "discovery/early.py", "age < k * 86400", "age <= k * 86400")

    def test_tie_clip(self):
        reject(validate_source_guards, "discovery/tie_control.py", "ends.clip(max=10)", "ends.clip(max=11)")

    def test_tie_reps(self):
        reject(validate_source_guards, "discovery/tie_control.py", "REPS = 50", "REPS = 49")

    def test_tail_seats(self):
        reject(validate_source_guards, "discovery/tail_policy.py",
               "seats = 2 if profile.n >= 20 and profile.known.bit_count() >= 5 else 1",
               "seats = 2 if profile.n >= 21 and profile.known.bit_count() >= 5 else 1")

    def test_tail_matched_pick(self):
        reject(validate_source_guards, "discovery/tail_policy.py",
               "mid = rng.choice(same)", "mid = rng.choice(available)")

    def test_preview_catalogue_pin(self):
        reject(validate_source_guards, "discovery/preview.py",
               "b37ca1abc7798de741138ed252b62f69f7e37c84b8a8fab1b82d409b4c6c5cc2",
               "b37ca1abc7798de741138ed252b62f69f7e37c84b8a8fab1b82d409b4c6c5cc3")

    def test_preview_hidden_both_lists(self):
        reject(validate_source_guards, "discovery/preview.py",
               "b = tuple(x for x in self._result.b if x not in blocked)",
               "b = self._result.b")

    def test_check_preview_blocks_data(self):
        reject(validate_source_guards, "discovery/check_preview.py",
               'patch("common.Data.__init__", side_effect=AssertionError("unexpected labels"))',
               'patch("common.Data.__init__", side_effect=AssertionError("labels allowed"))')

    def test_drift_stable_order(self):
        reject(validate_source_guards, "discovery/drift.py",
               "stable_order = (c == cc).all(1)", "stable_order = (c == cc).any(1)")

    def test_evaluation_seed(self):
        reject(validate_source_guards, "discovery/evaluation.py",
               "np.random.default_rng(816)", "np.random.default_rng(817)")

    def test_tails_must_not_import_dates(self):
        reject(validate_source_guards, "discovery/tails.py",
               'if __name__ == "__main__":', 'import dates\n\nif __name__ == "__main__":')

    def test_attribution_assert_allclose(self):
        reject(validate_source_guards, "discovery/attribution.py",
               "np.testing.assert_allclose(", "np.allclose(")

    def test_readme_count(self):
        reject(validate_source_guards, "discovery/README.md", "28 项探索测试", "29 项探索测试")

    def test_test_definition_count(self):
        src = text(ROOT, "discovery/test_cold.py")
        ov = {"discovery/test_cold.py": src.replace("    def test_", "    def helper_", 1)}
        try:
            validate_source_guards(ROOT, ov)
        except AuditError:
            return
        raise AssertionError("guard accepted missing discovery test definition")


if __name__ == "__main__":
    unittest.main()
