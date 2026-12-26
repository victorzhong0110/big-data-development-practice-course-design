"""Boundary and contract tests for the independent stability gate (stdlib only)."""

import ast
import copy
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import independent  # noqa: E402


def base(**changes):
    """A synthetic row that passes the main line and the relaxed line."""
    row = {
        "window": 70,
        "name": "candidate",
        "users": 1000,
        "switch": 100,
        "changed10": 80,
        "negative": 5,
        "coverage": 1000,
        "base_coverage": 1000,
        "empty": 3,
        "base_empty": 3,
        "ndcg": [0.002, 0.0005, 0.0035],
        "recall": [0.001, -0.0005, 0.0025],
        "cpu": [-0.02, -0.08, 0.01],
        "p95_ratio": 1.02,
    }
    row.update(changes)
    return row


def verdict(reasons, needle):
    return any(needle in reason for reason in reasons)


class TestVerdicts(unittest.TestCase):
    def test_good_row_is_review_not_deploy(self):
        result = independent.judge(base())
        self.assertEqual(result["verdict"], "REVIEW")
        self.assertEqual(result["relaxed"]["verdict"], "REVIEW")
        self.assertTrue(verdict(result["reasons"], "gain: ndcg lower 0.0005 > 0"))
        self.assertTrue(verdict(result["reasons"], "no automatic deployment"))

    def test_gain_via_recall_lower(self):
        row = base(ndcg=[0.001, 0.0, 0.002], recall=[0.001, 0.0002, 0.002],
                   cpu=[0.01, -0.01, 0.03])
        result = independent.judge(row)
        self.assertEqual(result["verdict"], "REVIEW")
        self.assertTrue(verdict(result["reasons"], "gain: recall lower 0.0002 > 0"))
        self.assertFalse(verdict(result["reasons"], "gain: ndcg"))

    def test_gain_via_cpu_upper_boundary(self):
        row = base(ndcg=[0.001, 0.0, 0.002], recall=[0.001, 0.0, 0.002],
                   cpu=[-0.06, -0.10, -0.05])
        result = independent.judge(row)
        self.assertEqual(result["verdict"], "REVIEW")
        self.assertTrue(verdict(result["reasons"], "gain: cpu upper -0.05 <= -0.05"))

    def test_cpu_upper_just_above_gain_boundary_holds(self):
        row = base(ndcg=[0.001, 0.0, 0.002], recall=[0.001, 0.0, 0.002],
                   cpu=[-0.06, -0.10, -0.0499])
        result = independent.judge(row)
        self.assertEqual(result["verdict"], "HOLD")
        self.assertTrue(verdict(result["reasons"], "no positive gain evidence"))

    def test_no_switch_holds_even_when_other_lines_pass(self):
        row = base(switch=0, changed10=0, negative=0, coverage=1000, empty=3,
                   ndcg=[0.001, 0.0005, 0.002], recall=[0.0, 0.0, 0.0],
                   cpu=[0.0, 0.0, 0.0], p95_ratio=1.0)
        result = independent.judge(row)
        self.assertEqual(result["verdict"], "HOLD")
        self.assertTrue(verdict(result["reasons"], "no_switch"))
        self.assertEqual(result["relaxed"]["verdict"], "HOLD")

    def test_all_zero_row_holds_without_switch_and_without_gain(self):
        row = base(switch=0, changed10=0, negative=0,
                   ndcg=[0.0, 0.0, 0.0], recall=[0.0, 0.0, 0.0],
                   cpu=[0.0, 0.0, 0.0], p95_ratio=1.0)
        result = independent.judge(row)
        self.assertEqual(result["verdict"], "HOLD")
        self.assertTrue(verdict(result["reasons"], "no_switch"))
        self.assertTrue(verdict(result["reasons"], "no positive gain evidence"))


class TestQualityBoundaries(unittest.TestCase):
    def test_ndcg_mean_and_lower_on_floor_pass(self):
        row = base(ndcg=[-0.001, -0.001, 0.001], recall=[0.001, 0.0002, 0.002])
        result = independent.judge(row)
        self.assertEqual(result["verdict"], "REVIEW")

    def test_ndcg_mean_below_floor_rejects(self):
        row = base(ndcg=[-0.0010001, -0.0012, 0.001], recall=[0.001, 0.0002, 0.002])
        result = independent.judge(row)
        self.assertEqual(result["verdict"], "REJECT")
        self.assertTrue(verdict(result["reasons"], "reject_quality: ndcg mean"))
        self.assertEqual(result["relaxed"]["verdict"], "REJECT")

    def test_ndcg_lower_below_floor_with_good_mean_holds(self):
        row = base(ndcg=[0.0, -0.0010001, 0.002], recall=[0.001, 0.0002, 0.002])
        result = independent.judge(row)
        self.assertEqual(result["verdict"], "HOLD")
        self.assertTrue(verdict(result["reasons"], "interval insufficient: ndcg lower"))

    def test_recall_mean_and_lower_on_floor_pass(self):
        row = base(ndcg=[0.001, 0.0002, 0.002], recall=[-0.002, -0.002, 0.001])
        result = independent.judge(row)
        self.assertEqual(result["verdict"], "REVIEW")

    def test_recall_mean_below_floor_rejects(self):
        row = base(ndcg=[0.001, 0.0002, 0.002], recall=[-0.0020001, -0.003, 0.001])
        result = independent.judge(row)
        self.assertEqual(result["verdict"], "REJECT")
        self.assertTrue(verdict(result["reasons"], "reject_quality: recall mean"))

    def test_recall_lower_below_floor_with_good_mean_holds(self):
        row = base(ndcg=[0.001, 0.0002, 0.002], recall=[-0.001, -0.0020001, 0.001])
        result = independent.judge(row)
        self.assertEqual(result["verdict"], "HOLD")
        self.assertTrue(verdict(result["reasons"], "interval insufficient: recall lower"))

    def test_both_lower_bounds_insufficient_listed(self):
        row = base(ndcg=[0.001, -0.0015, 0.002], recall=[0.001, -0.003, 0.002])
        result = independent.judge(row)
        self.assertEqual(result["verdict"], "HOLD")
        self.assertTrue(verdict(result["reasons"], "ndcg lower"))
        self.assertTrue(verdict(result["reasons"], "recall lower"))


class TestProtectionBoundaries(unittest.TestCase):
    def test_coverage_exact_98_percent_passes(self):
        self.assertEqual(
            independent.judge(base(coverage=980, base_coverage=1000))["verdict"],
            "REVIEW",
        )

    def test_coverage_one_film_short_rejects(self):
        result = independent.judge(base(coverage=979, base_coverage=1000))
        self.assertEqual(result["verdict"], "REJECT")
        self.assertTrue(verdict(result["reasons"], "reject_protection: coverage"))

    def test_coverage_fractional_threshold_rounds_up(self):
        # 98% of 1234 is 1209.32, so 1209 films still violate and 1210 pass.
        self.assertEqual(
            independent.judge(base(coverage=1209, base_coverage=1234))["verdict"],
            "REJECT",
        )
        self.assertEqual(
            independent.judge(base(coverage=1210, base_coverage=1234))["verdict"],
            "REVIEW",
        )

    def test_coverage_with_zero_base_holds(self):
        result = independent.judge(base(coverage=0, base_coverage=0))
        self.assertEqual(result["verdict"], "HOLD")
        self.assertTrue(verdict(result["reasons"], "base_coverage"))

    def test_empty_equal_passes_and_one_more_rejects(self):
        self.assertEqual(independent.judge(base(empty=3, base_empty=3))["verdict"],
                         "REVIEW")
        result = independent.judge(base(empty=4, base_empty=3))
        self.assertEqual(result["verdict"], "REJECT")
        self.assertTrue(verdict(result["reasons"], "reject_protection: empty"))

    def test_switch_rate_main_and_relaxed_boundaries(self):
        # 15% of 1000 passes the main line; 16% rejects main but passes relaxed.
        self.assertEqual(independent.judge(base(switch=150))["verdict"], "REVIEW")
        at_16 = independent.judge(base(switch=160))
        self.assertEqual(at_16["verdict"], "REJECT")
        self.assertTrue(verdict(at_16["reasons"], "switch rate 160/1000 = 16.00% > 15.00%"))
        self.assertEqual(at_16["relaxed"]["verdict"], "REVIEW")
        # Relaxed cap is exactly 30%.
        self.assertEqual(independent.judge(base(switch=300))["relaxed"]["verdict"],
                         "REVIEW")
        at_31 = independent.judge(base(switch=310))
        self.assertEqual(at_31["verdict"], "REJECT")
        self.assertEqual(at_31["relaxed"]["verdict"], "REJECT")

    def test_changed10_rate_main_and_relaxed_boundaries(self):
        self.assertEqual(
            independent.judge(base(switch=100, changed10=100))["verdict"], "REVIEW"
        )
        at_11 = independent.judge(base(switch=110, changed10=110))
        self.assertEqual(at_11["verdict"], "REJECT")
        self.assertEqual(at_11["relaxed"]["verdict"], "REVIEW")
        self.assertEqual(
            independent.judge(base(switch=250, changed10=200))["relaxed"]["verdict"],
            "REVIEW",
        )
        self.assertEqual(
            independent.judge(base(switch=260, changed10=210))["relaxed"]["verdict"],
            "REJECT",
        )

    def test_negative_rate_main_and_relaxed_boundaries(self):
        self.assertEqual(independent.judge(base(negative=10))["verdict"], "REVIEW")
        at_11 = independent.judge(base(negative=11))
        self.assertEqual(at_11["verdict"], "REJECT")
        self.assertEqual(at_11["relaxed"]["verdict"], "REVIEW")
        self.assertEqual(independent.judge(base(negative=20))["relaxed"]["verdict"],
                         "REVIEW")
        self.assertEqual(independent.judge(base(negative=21))["relaxed"]["verdict"],
                         "REJECT")

    def test_p95_ratio_boundary(self):
        self.assertEqual(independent.judge(base(p95_ratio=1.05))["verdict"], "REVIEW")
        result = independent.judge(base(p95_ratio=1.0500001))
        self.assertEqual(result["verdict"], "REJECT")
        self.assertTrue(verdict(result["reasons"], "reject_protection: p95_ratio"))

    def test_non_divisible_rates_use_exact_fractions(self):
        # 1/7 = 14.29% passes the 15% main cap; 2/7 = 28.57% fails main, passes 30%.
        row = base(users=7, switch=1, changed10=0, negative=0)
        self.assertEqual(independent.judge(row)["verdict"], "REVIEW")
        row = base(users=7, switch=2, changed10=0, negative=0)
        self.assertEqual(independent.judge(row)["verdict"], "REJECT")
        self.assertEqual(independent.judge(row)["relaxed"]["verdict"], "REVIEW")
        # One negative flip in 7 users is 14.29%, above both the 1% and 2% caps.
        row = base(users=7, switch=1, changed10=1, negative=1)
        self.assertEqual(independent.judge(row)["verdict"], "REJECT")
        self.assertEqual(independent.judge(row)["relaxed"]["verdict"], "REJECT")


class TestInputValidation(unittest.TestCase):
    def test_every_missing_field_holds_and_lists_the_field(self):
        fields = [
            "window", "name", "users", "switch", "changed10", "negative",
            "coverage", "base_coverage", "empty", "base_empty",
            "ndcg", "recall", "cpu", "p95_ratio",
        ]
        for field in fields:
            row = base()
            del row[field]
            with self.subTest(field=field):
                result = independent.judge(row)
                self.assertEqual(result["verdict"], "HOLD")
                self.assertEqual(result["relaxed"]["verdict"], "HOLD")
                self.assertTrue(verdict(result["reasons"], f"missing: {field}"))

    def test_missing_beats_point_violation(self):
        row = base(ndcg=[-0.5, -0.6, -0.4])
        del row["cpu"]
        result = independent.judge(row)
        self.assertEqual(result["verdict"], "HOLD")
        self.assertTrue(verdict(result["reasons"], "missing: cpu"))

    def test_none_and_non_finite_numbers_hold(self):
        for field in ("users", "ndcg", "p95_ratio"):
            row = base()
            row[field] = None
            with self.subTest(field=field, value=None):
                self.assertEqual(independent.judge(row)["verdict"], "HOLD")
        row = base(ndcg=[0.001, float("nan"), 0.002])
        self.assertEqual(independent.judge(row)["verdict"], "HOLD")
        row = base(p95_ratio=float("inf"))
        self.assertEqual(independent.judge(row)["verdict"], "HOLD")

    def test_wrong_types_hold(self):
        self.assertEqual(independent.judge(base(users=1000.0))["verdict"], "HOLD")
        self.assertEqual(independent.judge(base(users=True))["verdict"], "HOLD")
        self.assertEqual(independent.judge(base(switch=100.0))["verdict"], "HOLD")
        self.assertEqual(independent.judge(base(switch="100"))["verdict"], "HOLD")
        self.assertEqual(independent.judge(base(ndcg=["0.001", 0.0, 0.002]))["verdict"],
                         "HOLD")
        self.assertEqual(independent.judge(base(p95_ratio="1.02"))["verdict"], "HOLD")

    def test_malformed_intervals_hold(self):
        self.assertEqual(independent.judge(base(ndcg=[0.001, 0.002]))["verdict"], "HOLD")
        self.assertEqual(independent.judge(base(ndcg=0.001))["verdict"], "HOLD")
        # lower > upper
        self.assertEqual(independent.judge(base(ndcg=[0.001, 0.002, 0.0]))["verdict"],
                         "HOLD")
        # mean outside [lower, upper]
        self.assertEqual(independent.judge(base(ndcg=[0.003, 0.0, 0.002]))["verdict"],
                         "HOLD")
        self.assertEqual(independent.judge(base(ndcg=[-0.001, 0.0, 0.002]))["verdict"],
                         "HOLD")

    def test_count_consistency_holds(self):
        for changes in (
            dict(users=0),
            dict(users=-1),
            dict(switch=1001),
            dict(changed10=1001),
            dict(negative=1001),
            dict(negative=-1),
            dict(coverage=-1),
            dict(base_empty=-1),
            dict(switch=1, changed10=80),
            dict(changed10=4, negative=5),
            dict(switch=50, changed10=120),
            dict(empty=1001),
            dict(base_empty=1001),
            dict(base_coverage=0),
            dict(base_coverage=-1),
        ):
            with self.subTest(changes=changes):
                self.assertEqual(independent.judge(base(**changes))["verdict"], "HOLD")

    def test_g1_mutated_margin_row_holds(self):
        row = base(
            window=80,
            name="margin",
            users=6542,
            switch=1,
            changed10=215,
            negative=2,
            coverage=1342,
            base_coverage=1341,
            empty=9,
            base_empty=9,
            ndcg=[0.00039477, 0.0001029, 0.00069743],
            recall=[-0.00038784, -0.00074113, -6.267e-05],
            cpu=[-0.0233738, -0.0729744, 0.0126263],
            p95_ratio=1.00041,
        )
        result = independent.judge(row)
        self.assertEqual(result["verdict"], "HOLD")
        self.assertEqual(result["relaxed"]["verdict"], "HOLD")
        self.assertTrue(verdict(result["reasons"], "missing or invalid input"))

    def test_count_ordering_boundary_accepted(self):
        row = base(users=1000, switch=8, changed10=5, negative=1)
        self.assertEqual(independent.judge(row)["verdict"], "REVIEW")
        self.assertEqual(
            independent.judge(base(users=1000, switch=0, changed10=0, negative=0))[
                "verdict"
            ],
            "HOLD",
        )

    def test_window_name_and_p95_hold(self):
        for changes in (
            dict(window=60),
            dict(window="70"),
            dict(window=70.0),
            dict(window=True),
            dict(name=""),
            dict(name="   "),
            dict(name=5),
            dict(p95_ratio=0),
            dict(p95_ratio=-1.0),
        ):
            with self.subTest(changes=changes):
                self.assertEqual(independent.judge(base(**changes))["verdict"], "HOLD")

    def test_window_80_accepted(self):
        result = independent.judge(base(window=80, name="t80"))
        self.assertEqual(result["window"], 80)
        self.assertEqual(result["name"], "t80")
        self.assertEqual(result["verdict"], "REVIEW")

    def test_non_object_row_holds(self):
        for row in ([], "row", 3, None):
            result = independent.judge(row)
            self.assertEqual(result["verdict"], "HOLD")
            self.assertIsNone(result["window"])
            self.assertIsNone(result["name"])

    def test_multiple_point_violations_all_reported(self):
        row = base(switch=200, empty=5, ndcg=[-0.01, -0.02, 0.0])
        result = independent.judge(row)
        self.assertEqual(result["verdict"], "REJECT")
        self.assertTrue(verdict(result["reasons"], "reject_quality: ndcg"))
        self.assertTrue(verdict(result["reasons"], "reject_protection: switch rate"))
        self.assertTrue(verdict(result["reasons"], "reject_protection: empty"))

    def test_boundary_numbers_from_json_floats_are_exact(self):
        # Same values after round-trip through JSON text, as the CLI sees them.
        text = json.dumps(base(ndcg=[-0.001, -0.001, 0.001], p95_ratio=1.05,
                               cpu=[-0.06, -0.10, -0.05]))
        row = json.loads(text)
        self.assertEqual(independent.judge(row)["verdict"], "REVIEW")

    def test_judge_does_not_mutate_input(self):
        row = base()
        snapshot = copy.deepcopy(row)
        independent.judge(row)
        self.assertEqual(row, snapshot)

    def test_input_order_and_names_preserved(self):
        rows = [
            base(name="a", ndcg=[-0.5, -0.6, -0.4]),
            base(name="b"),
            base(name="c", switch=0, changed10=0, negative=0,
                 ndcg=[0, 0, 0], recall=[0, 0, 0], cpu=[0, 0, 0], p95_ratio=1.0),
        ]
        out = independent.judge_all(rows)
        self.assertEqual([r["name"] for r in out], ["a", "b", "c"])
        self.assertEqual([r["verdict"] for r in out], ["REJECT", "REVIEW", "HOLD"])


class TestCommandLine(unittest.TestCase):
    SCRIPT = str(HERE / "independent.py")

    def run_cli(self, payload, *args):
        return subprocess.run(
            [sys.executable, self.SCRIPT, *args],
            input=payload,
            capture_output=True,
            text=True,
            check=False,
        )

    def test_stdin_pretty_json_output(self):
        rows = [base(name="pass"), base(name="reject", p95_ratio=1.2)]
        proc = self.run_cli(json.dumps(rows))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = json.loads(proc.stdout)
        self.assertEqual([r["name"] for r in out], ["pass", "reject"])
        self.assertEqual([r["verdict"] for r in out], ["REVIEW", "REJECT"])
        self.assertIn("relaxed", out[0])

    def test_dash_reads_stdin_and_file_path_reads_file(self):
        rows = json.dumps([base(name="x")])
        proc = self.run_cli(rows, "-")
        self.assertEqual(proc.returncode, 0)
        self.assertEqual(json.loads(proc.stdout)[0]["name"], "x")
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "rows.json"
            path.write_text(rows, encoding="utf-8")
            proc = subprocess.run(
                [sys.executable, self.SCRIPT, str(path)],
                capture_output=True, text=True, check=False,
            )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(json.loads(proc.stdout)[0]["verdict"], "REVIEW")

    def test_empty_array_gives_empty_array(self):
        proc = self.run_cli("[]")
        self.assertEqual(proc.returncode, 0)
        self.assertEqual(json.loads(proc.stdout), [])

    def test_bad_input_exits_2(self):
        for payload in ("{not json", '{"window": 70}', "null"):
            with self.subTest(payload=payload):
                proc = self.run_cli(payload)
                self.assertEqual(proc.returncode, 2)

    def test_example_file_is_consistent(self):
        example = HERE / "independent.example.json"
        if not example.exists():
            self.skipTest("no example file")
        proc = self.run_cli(example.read_text(encoding="utf-8"))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = json.loads(proc.stdout)
        self.assertEqual(sum(1 for r in out if r["verdict"] == "REVIEW"), 1)
        self.assertEqual(sum(1 for r in out if r["verdict"] == "REJECT"), 3)
        self.assertEqual(sum(1 for r in out if r["verdict"] == "HOLD"), 3)
        relaxed_only = next(r for r in out if r["name"] == "synthetic_relaxed_only")
        self.assertEqual(relaxed_only["verdict"], "REJECT")
        self.assertEqual(relaxed_only["relaxed"]["verdict"], "REVIEW")


class TestStdlibOnly(unittest.TestCase):
    def test_module_imports_only_stdlib(self):
        tree = ast.parse((HERE / "independent.py").read_text(encoding="utf-8"))
        imported = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported.update(alias.name.split(".")[0] for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported.add(node.module.split(".")[0])
        self.assertTrue(imported)
        self.assertLessEqual(imported, set(sys.stdlib_module_names))


if __name__ == "__main__":
    unittest.main()
