import shutil
import tempfile
import unittest
from pathlib import Path

import independent_exact

ROOT = Path(__file__).resolve().parents[1]


class ExactAudit(unittest.TestCase):
    def base(self, tmp):
        dst = Path(tmp)
        shutil.copytree(ROOT / "stability", dst / "stability")
        (dst / "adaptive").mkdir()
        shutil.copy2(ROOT / "adaptive" / "ranking.py", dst / "adaptive" / "ranking.py")
        return dst

    def tamper(self, rel, old, new, message):
        with tempfile.TemporaryDirectory() as tmp:
            root = self.base(tmp)
            path = root / rel
            text = path.read_text(encoding="utf-8")
            self.assertEqual(text.count(old), 1, (rel, old))
            path.write_text(text.replace(old, new, 1), encoding="utf-8")
            with self.assertRaises(ValueError) as ctx:
                independent_exact.audit(root)
            self.assertIn(message, str(ctx.exception), (rel, old))

    def test_audit_passes(self):
        summary = independent_exact.audit(ROOT)
        width, sample = independent_exact.source_constants(ROOT)
        self.assertEqual(len(summary["windows"]), 2)
        self.assertEqual(summary["scores_total"], summary["nonempty_total"] * width)
        self.assertEqual(summary["requests_total"], sum(
            v["requests"] for v in summary["verify"].values()))
        self.assertEqual(summary["bytes_total"], sum(
            v["total_bytes"] for v in summary["verify"].values()))
        self.assertEqual(summary["test_counts"]["exact"], 4)
        self.assertEqual(summary["test_counts"]["all"], 13)
        self.assertEqual(summary["unit"]["tests"], 4)
        self.assertGreater(sample, 0)

    def test_tamper_scores(self):
        self.tamper("stability/evidence/exact/verify.log", "62880000", "62880002",
                    "dense score count")

    def test_tamper_total_bytes(self):
        self.tamper("stability/evidence/exact/verify.log", "46325200000", "46325200001",
                    "total bytes layout")

    def test_tamper_route_total(self):
        self.tamper("stability/evidence/exact/verify.log", "'DS': 1294", "'DS': 1293",
                    "route total")

    def test_tamper_checked(self):
        self.tamper("stability/evidence/exact/verify.log", "CHECKED 70 6000", "CHECKED 70 6001",
                    "CHECKED cadence")

    def test_tamper_p95(self):
        self.tamper("stability/evidence/exact/time.log", "5.4331399", "5.5000000",
                    "time table row mismatch t70")

    def test_tamper_time_relation(self):
        self.tamper("stability/evidence/exact/time.log", "-0.2071426", "-0.2371426",
                    "time table row mismatch t80")

    def test_tamper_ci_order(self):
        self.tamper("stability/evidence/exact/time.log", "-0.1955499", "-0.3000000",
                    "TIME CI order")

    def test_tamper_quality(self):
        self.tamper("stability/evidence/exact/time.log",
                    "QUALITY 80 6542 0.18307963 0.27695749 1348 9",
                    "QUALITY 80 6542 0.18307963 0.27695749 1349 9",
                    "time table row mismatch t80")

    def test_tamper_history_relation(self):
        self.tamper("stability/evidence/exact/time.log",
                    "HISTORY 70 1 546 2.2885954 2.3606633 0.03149 0.001918 0.0621528",
                    "HISTORY 70 1 546 2.2885954 2.3606633 0.03549 0.001918 0.0621528",
                    "HISTORY rel arithmetic")

    def test_tamper_history_claim(self):
        self.tamper("stability/evidence/exact/time.log", "0.001918", "-0.001918",
                    "expected one significant slowing group")

    def test_tamper_short_est(self):
        self.tamper("stability/evidence/exact/short.log", "-0.0239715", "-0.0139715",
                    "SHORT est arithmetic")

    def test_tamper_short_missing(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = self.base(tmp)
            path = root / "stability/evidence/exact/short.log"
            lines = [ln for ln in path.read_text(encoding="utf-8").splitlines()
                     if not ln.startswith("SHORT 80 mid 1 ")]
            path.write_text("\n".join(lines) + "\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "SHORT rows missing/extra"):
                independent_exact.audit(root)

    def test_tamper_short_ci(self):
        self.tamper("stability/evidence/exact/short.log",
                    "SHORT 80 short 1 292 2.274495 2.2938011 0.0084881 -0.0117833 0.0291355",
                    "SHORT 80 short 1 292 2.274495 2.2938011 0.0084881 -0.0117833 0.0000001",
                    "SHORT CI order")

    def test_tamper_unit_count(self):
        self.tamper("stability/evidence/exact/unit.log", "Ran 4 tests", "Ran 3 tests",
                    "unit.log test count")

    def test_tamper_rounding_diagnostic(self):
        self.tamper("stability/evidence/exact/unit.log", "ROUNDING_DIAGNOSTIC 2742",
                    "ROUNDING_DIAGNOSTIC 2743", "rounding diagnostic in report")

    def test_tamper_report_table(self):
        self.tamper("stability/EXACT.md", "62,880,000", "62,880,001",
                    "verify table row mismatch t70")

    def test_tamper_report_p95_claim(self):
        self.tamper("stability/EXACT.md", "29.16%", "29.15%", "p95 drop claim")

    def test_tamper_report_short_claim(self):
        self.tamper("stability/EXACT.md", "慢了 8.00%", "慢了 7.00%", "t80 short prep claim")

    def test_tamper_build_flags(self):
        self.tamper("stability/exact.sh", "-ffp-contract=off", "-ffp-contract=fast",
                    "FMA contraction not disabled")

    def test_tamper_width_guard(self):
        self.tamper("stability/exact.py", "if table.shape[1] != 10000:",
                    "if table.shape[1] != 10001:", "dense score count")

    def test_tamper_cpp_offset(self):
        self.tamper("stability/stream.cpp", "static_cast<int64_t>(idx[i])*width",
                    "idx[i]*width", "row offset not 64-bit")

    def test_tamper_lean_columns(self):
        self.tamper("stability/exact.py",
                    "np.column_stack((v, x[:, 1:], r[:, 1:], z[:, 1:]))",
                    "np.column_stack((v, x[:, 1:], z[:, 1:], r[:, 1:]))",
                    "Lean feature column order changed")


if __name__ == "__main__":
    unittest.main()
