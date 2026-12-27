"""Tamper-negative and positive tests for the pure-stdlib sensitivity audit."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from independent_sensitivity import (
    AuditError,
    ROOT,
    text,
    validate_all,
    validate_boundary,
    validate_history,
    validate_mechanism,
    validate_rebuild,
    validate_source_guards,
    validate_sources,
    validate_unified,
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


class Positive(unittest.TestCase):
    def test_full_audit(self):
        out = validate_all(ROOT)
        self.assertEqual(len(out["mechanism"]["fits"]), 9)
        self.assertEqual(len(out["history"]["paired"]), 16)
        self.assertEqual(out["unified"]["tests"], 37)
        self.assertEqual(out["unified"]["checked"], 38523)
        self.assertEqual(len(out["boundary"]["fits"]), 11)
        self.assertEqual(out["sources"]["missing_from_manifest"],
                         ["stability/dispatch.py", "stability/selector.py"])

    def test_source_guards(self):
        self.assertTrue(validate_source_guards(ROOT))


class MechanismTamper(unittest.TestCase):
    rel = "stability/evidence/mechanism/trees.log"

    def test_pool_count(self):
        reject(validate_mechanism, self.rel, "POOL 70 42 6299 628800 1534463 44902 67273",
               "POOL 70 42 6299 628800 1534464 44902 67273")

    def test_edit_flag(self):
        reject(validate_mechanism, self.rel, "new_y 0 group_positives 4 group_rows 303",
               "new_y 1 group_positives 4 group_rows 303")

    def test_fit_negative(self):
        reject(validate_mechanism, self.rel, "FIT60 AA 23.717 8.198", "FIT60 AA -1.0 8.198")

    def test_fit_missing(self):
        src = text(ROOT, self.rel)
        line = [x for x in src.splitlines() if x.startswith("FIT60 seedB ")][0]
        reject(validate_mechanism, self.rel, line + "\n", "")

    def test_fit_bins(self):
        reject(validate_mechanism, self.rel, "[102, 255, 254, 255, 255, 255, 255, 255, 255, 255, 102, 102, 102, 5]",
               "[102, 255, 254, 255, 255, 255, 255, 255, 255, 255, 102, 102, 5]")

    def test_sample_key_relation(self):
        reject(validate_mechanism, self.rel, "SAMPLE 175 200000 199998 197717",
               "SAMPLE 175 200000 197717 199998")

    def test_sample_seed(self):
        reject(validate_mechanism, self.rel, "SAMPLE 173 200000 199999 197678",
               "SAMPLE 174 200000 199999 197678")

    def test_tree_split_missing_first(self):
        reject(validate_mechanism, self.rel, "TREE AA BB 57 1 (2, 'LRL'",
               "TREE AA BB 57 1 None (2, 'LRL'")

    def test_tree_zero_with_first(self):
        reject(validate_mechanism, self.rel, "TREE AA repeat 0 None None",
               "TREE AA repeat 0 None (2, 'L')")

    def test_tree_first_order(self):
        reject(validate_mechanism, self.rel, "TREE AA BB 57 1 (2, 'LRL'",
               "TREE AA BB 57 1 (1, 'LRL'")

    def test_level_duplicate(self):
        reject(validate_mechanism, self.rel, "LEVEL 70 repeat 0.27468906 0.17833336",
               "LEVEL 70 AA 0.27468906 0.17833336")

    def test_level_range(self):
        reject(validate_mechanism, self.rel, "LEVEL 70 BB 0.27435484 0.17832782",
               "LEVEL 70 BB 0.27435484 1.2")

    def test_change_inequality(self):
        reject(validate_mechanism, self.rel, "CHANGE 70 AA BB C 5886 2809 1002 38 44",
               "CHANGE 70 AA BB C 2000 2809 1002 38 44")

    def test_change_delta(self):
        reject(validate_mechanism, self.rel, "CHANGE 70 AA BB C 5886 2809 1002 38 44 0.17832782 0.07256946 1563 10 -5.55e-06",
               "CHANGE 70 AA BB C 5886 2809 1002 38 44 0.17832782 0.07256946 1563 10 0.0001")

    def test_change_level_c(self):
        reject(validate_mechanism, self.rel, "CHANGE 80 AA BB C 5961 2693 897 48 41 0.18015855",
               "CHANGE 80 AA BB C 5961 2693 897 48 41 0.18015858")

    def test_invariant_nonzero(self):
        reject(validate_mechanism, self.rel, "CHANGE 70 AA repeat C 0 0 0 0 0 0.17833336",
               "CHANGE 70 AA repeat C 0 0 0 1 0 0.17833336")

    def test_missing_change_row(self):
        src = text(ROOT, self.rel)
        line = [x for x in src.splitlines() if x.startswith("CHANGE 80 seedA seedB C ")][0]
        reject(validate_mechanism, self.rel, line + "\n", "")

    def test_doc_claim(self):
        reject(validate_mechanism, "stability/MECHANISM.md", "2,693", "2,694")


class HistoryTamper(unittest.TestCase):
    rel = "stability/evidence/mechanism/history.log"

    def test_timing_calls(self):
        reject(validate_history, self.rel, "TIMING 70 44093", "TIMING 70 44094")

    def test_activity_width(self):
        reject(validate_history, self.rel, "ACTIVITY 70 flat 4745 4016 2624 414 309 0.16383211 0.06138772 1929 11 -0.00605885 0.25323828",
               "ACTIVITY 70 flat 4745 4016 2624 414 309 0.16383211 0.06138772 1929 11 -0.00605885")

    def test_activity_delta(self):
        reject(validate_history, self.rel, "-0.00605885 0.25323828", "-0.00500000 0.25323828")

    def test_true_not_zero(self):
        reject(validate_history, self.rel, "ACTIVITY 70 true 0 0 0 0 0 0.16989096",
               "ACTIVITY 70 true 1 0 0 0 0 0.16989096")

    def test_paired_partition(self):
        reject(validate_history, self.rel, "PAIRED 70 short flat 3252", "PAIRED 70 short flat 3251")

    def test_zero_group_not_zero(self):
        reject(validate_history, self.rel, "PAIRED 70 zero flat 34 0.0 0.0 0.0 0.0 0.0 0.0",
               "PAIRED 70 zero flat 34 0.1 0.0 0.0 0.0 0.0 0.0")

    def test_paired_mean(self):
        reject(validate_history, self.rel, "PAIRED 70 all flat 6299 0.00605885",
               "PAIRED 70 all flat 6299 0.00610000")

    def test_ci_order(self):
        reject(validate_history, self.rel, "PAIRED 80 all flat 6542 0.0047859 0.00180285 0.00774372",
               "PAIRED 80 all flat 6542 0.0047859 0.00880285 0.00774372")

    def test_short_claim(self):
        reject(validate_history, self.rel, "PAIRED 80 short flat 2484 0.0009235 -0.00012004 0.00195462",
               "PAIRED 80 short flat 2484 0.0009235 0.00012004 0.00195462")

    def test_doc_claim(self):
        reject(validate_history, "stability/HISTORY.md", "89,887", "89,888")


class RebuildTamper(unittest.TestCase):
    rel = "stability/evidence/mechanism/rebuild.log"

    def test_order(self):
        reject(validate_rebuild, self.rel, "ORDER 1 4 2 0", "ORDER 1 4 3 0")

    def test_profile(self):
        reject(validate_rebuild, self.rel, "PROFILE 5151 False True", "PROFILE 5151 True True")

    def test_frozen(self):
        reject(validate_rebuild, self.rel, "FROZEN HOLD 70-B 70-C 80-B 80-C",
               "FROZEN HOLD 70-B 70-C 80-B")

    def test_reference_c(self):
        reject(validate_rebuild, self.rel, "REFERENCE 70 C 6299 0.17833336",
               "REFERENCE 70 C 6299 0.17833337")

    def test_pass_count(self):
        reject(validate_rebuild, self.rel, "PASS work/early/50 Signed 42\n", "")


class SourcesTamper(unittest.TestCase):
    ss = "stability/evidence/unified/sources.sha256"
    pin = "stability/evidence/unified/candidate.json"

    def test_hash_changed(self):
        reject(validate_sources, self.ss, "2d6e0dde0ee1298a3f63cc6c9b12f4b98ff364ee21d6a158a3236f24327ab701",
               "0000000000000000000000000000000000000000000000000000000000000000")

    def test_manifest_count(self):
        src = text(ROOT, self.ss)
        line = [x for x in src.splitlines() if "test_unified.py" in x][0]
        reject(validate_sources, self.ss, line + "\n", "")

    def test_build_hash_changed(self):
        reject(validate_sources, "stability/evidence/mechanism/build.log",
               "c9de38f761865bc054642d3935b70c96a6b6961022860389054e722e325d1831",
               "0000000000000000000000000000000000000000000000000000000000000000")

    def test_pin_seed(self):
        reject(validate_sources, self.pin, '\"seed\": 42', '\"seed\": 41')

    def test_pin_cut(self):
        reject(validate_sources, self.pin, '\"cut\": 1476381981', '\"cut\": 1476381982')

    def test_pin_optional(self):
        reject(validate_sources, self.pin,
               '\"select100.so\": \"f771ae1dfce2916e17f5e48706974c8e7df0c6e5af1043cddd865f59be66938f\"',
               '\"select100.so\": \"not-a-hash\"')

    def test_pin_shared_hash(self):
        src = text(ROOT, self.pin)
        # Change only the 70 stream digest, leaving 80 intact.
        old = '\"work/dispatch/stream.so\": \"5316a6c23c35154ee2c7314c94c5bcffa260a2cadcfa4ed15f9543a730d82bfd\"'
        reject(validate_sources, self.pin, old,
               '\"work/dispatch/stream.so\": \"0000000000000000000000000000000000000000000000000000000000000000\"', 1)

    def test_build_environment(self):
        reject(validate_sources, "stability/evidence/mechanism/build.log",
               "AMD EPYC 9V74", "Generic CPU")


class SourceGuardTamper(unittest.TestCase):
    uni = "stability/unified.py"

    def test_version(self):
        reject(validate_source_guards, self.uni, 'VERSION = "ml32-display-1"', 'VERSION = "ml32-display-2"')

    def test_required(self):
        reject(validate_source_guards, self.uni, 'if pin.get("files") != {str(p): digest(p) for p in required(w)}:',
               'if False:')

    def test_optional_set(self):
        reject(validate_source_guards, self.uni, 'if set(pin.get("optional", {})) != {"select100.so"}:',
               'if False:')

    def test_missing_optional_branch(self):
        reject(validate_source_guards, self.uni, 'return "base-missing-selector", best, compact',
               'return "base", best, compact')

    def test_lock(self):
        reject(validate_source_guards, self.uni, "self.lock = Lock()", "self.lock = None")

    def test_adapter_schema(self):
        reject(validate_source_guards, "stability/recommend.py",
               'set(request) - {"uid", "policy"}', 'set(request) - {"uid"}')

    def test_adapter_error(self):
        reject(validate_source_guards, "stability/recommend.py",
               'return {"error": "invalid request"}', 'return {"error": "bad", "uid": 0}')

    def test_exact_guard(self):
        reject(validate_source_guards, "stability/exact.py", "if ok.any():", "if True:")

    def test_isolated_mode(self):
        reject(validate_source_guards, "stability/isolated_check.py",
               'assert worker.mode == "base-missing-selector"', 'assert True')

    def test_check_bootstrap(self):
        reject(validate_source_guards, "stability/unified_check.py",
               "np.random.default_rng(614)", "np.random.default_rng(615)")

    def test_check_readonly(self):
        reject(validate_source_guards, "stability/unified_check.py",
               "any(x.flags.writeable for x in e.readonly)", "False")

    def test_forbidden_data_import(self):
        reject(validate_source_guards, self.uni, "import lightgbm as lgb\n",
               "import lightgbm as lgb\nfrom common import Data\n")


class UnifiedTamper(unittest.TestCase):
    run_log = "stability/evidence/unified/run.log"

    def test_open_readonly(self):
        reject(validate_unified, self.run_log, "OPEN 70 0.963 720170007 25", "OPEN 70 0.963 720170007 24")

    def test_serial_order(self):
        reject(validate_unified, self.run_log, "SERIAL 70 base 6299 5.28847 4.53685 9.69837 15.11847",
               "SERIAL 70 base 6299 5.28847 10.53685 9.69837 15.11847")

    def test_serial_count(self):
        reject(validate_unified, self.run_log, "SERIAL 80 all 6542", "SERIAL 80 all 6541")

    def test_delta_mean(self):
        reject(validate_unified, self.run_log, "DELTA 70 -0.037156 -0.059836 -0.012284",
               "DELTA 70 -0.030000 -0.059836 -0.012284")

    def test_delta_ci(self):
        reject(validate_unified, self.run_log, "DELTA 80 -0.047081 -0.060954 -0.032488",
               "DELTA 80 -0.047081 -0.060954 0.032488")

    def test_batch_count(self):
        reject(validate_unified, self.run_log, "BATCH 80 6542 matched maxrss_kib 1007148",
               "BATCH 80 6541 matched maxrss_kib 1007148")

    def test_batch_rss(self):
        reject(validate_unified, self.run_log, "BATCH 70 6299 matched maxrss_kib 888972",
               "BATCH 70 6299 matched maxrss_kib 0")

    def test_adapter_valid(self):
        reject(validate_unified, "stability/evidence/unified/adapter.log",
               "ADAPTER 70 base 96 6 OK", "ADAPTER 70 base 95 6 OK")

    def test_adapter_invalid(self):
        reject(validate_unified, "stability/evidence/unified/adapter.log",
               "ADAPTER 80 all 96 6 OK", "ADAPTER 80 all 96 5 OK")

    def test_isolation(self):
        reject(validate_unified, "stability/evidence/unified/isolated.log",
               "ISOLATION 70 128 base-missing-selector", "ISOLATION 70 127 base-missing-selector")

    def test_tests_count(self):
        reject(validate_unified, "stability/evidence/unified/tests.log", "Ran 37 tests", "Ran 36 tests")

    def test_tests_status(self):
        reject(validate_unified, "stability/evidence/unified/tests.log", "OK", "FAILED")

    def test_test_definition_count(self):
        # Deleting a test definition must trigger the 37-definition check.
        src = text(ROOT, "stability/test_unified.py")
        start = src.index("    def test_empty(self):")
        end = src.index("    def test_quota_and_ties(self):")
        ov = {"stability/test_unified.py": src[:start] + src[end:]}
        with self.assertRaises(AuditError):
            validate_unified(ROOT, ov)

    def test_doc_claim(self):
        reject(validate_unified, "stability/UNIFIED.md", "38,523", "38,524")


class BoundaryTamper(unittest.TestCase):
    rel = "stability/evidence/boundary/stress.log"

    def test_eligible(self):
        reject(validate_boundary, self.rel, "ELIGIBLE 3781", "ELIGIBLE 3780")

    def test_fit_total(self):
        reject(validate_boundary, self.rel, "FIT60 base 31.07 10.849", "FIT60 base 30.07 10.849")

    def test_drop_positive(self):
        reject(validate_boundary, self.rel, "DROP 10 rows 1321251 y 0 positives 15",
               "DROP 10 rows 1321251 y 0 positives 16")

    def test_drop_rows(self):
        reject(validate_boundary, self.rel, "DROP 50 rows 1321251 y 0 positives 0",
               "DROP 50 rows 1321250 y 0 positives 0")

    def test_shape_count(self):
        reject(validate_boundary, self.rel, "SHAPE fixed10 50 1", "SHAPE fixed10 51 1")

    def test_shape_leaf(self):
        reject(validate_boundary, self.rel, "SHAPE full10 0 1 None", "SHAPE full10 0 None None")

    def test_impact_delta(self):
        reject(validate_boundary, self.rel,
               "IMPACT 70 base10 5950 3012 1019 40 60 0.17927158 0.07261577 1562 10 0.00093821",
               "IMPACT 70 base10 5950 3012 1019 40 60 0.17927158 0.07261577 1562 10 0.00090000")

    def test_impact_zero_arm(self):
        reject(validate_boundary, self.rel, "IMPACT 80 fixed50 0 0 0 0 0",
               "IMPACT 80 fixed50 1 0 0 0 0")

    def test_impact_bounds(self):
        reject(validate_boundary, self.rel, "IMPACT 70 base50 5984 3344 1089 44 62",
               "IMPACT 70 base50 2000 3344 1089 44 62")

    def test_impact_full10_swap(self):
        reject(validate_boundary, self.rel, "IMPACT 70 full10 1 1 0 0 0",
               "IMPACT 70 full10 1 0 0 0 0")

    def test_base10_table(self):
        reject(validate_boundary, self.rel, "IMPACT 80 base10 6046 2966 948 49 55",
               "IMPACT 80 base10 6046 2967 948 49 55")

    def test_doc_claim(self):
        reject(validate_boundary, "stability/BOUNDARY.md", "319.372", "319.373")


if __name__ == "__main__":
    unittest.main()
