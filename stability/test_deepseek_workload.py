"""Independent stdlib audit tests for the stability/workload branch.

Run from repository root: python3 stability/test_deepseek_workload.py

Pure standard library; reads only aggregate logs/JSON and static source text.
It never touches private data, user identifiers or the network.

Derived (not hand-written) checks:
  * 6 rows x 6542 users = 39,252 main requests; TIME / RELATIVE identities;
  * OUTCOME / GROUP / MOVE / PAIR identities, fixed 1+382+141 = 524 moves;
  * work.json equivalence to independent.py verdicts and check.log SCREEN;
  * PRED / REPEAT / CAL_REPLACE / EQUAL / DEGREE / counts;
  * CROSS / SIX: path + dispatch = total, mean(SIX) = total mean, flip counts;
  * collection cost 1638.52 + 2.06 + both-window counts + sorts ~ 1768 ms;
  * EMPIRICAL / HELD / CHURN arithmetic and the "hindsight upper >= held"
    property; report phrases built from the parsed numbers are present.
"""

from __future__ import annotations

import ast
import copy
import json
import math
import re
import unittest
from pathlib import Path

import independent
import independent_workload as w

ROOT = Path(__file__).resolve().parent
REWORK = ROOT / "WORKLOAD.md"
REPORT = REWORK.read_text().replace("−", "-")
VERDICTS = ROOT / "verdicts" / "workload.json"
RANK_SOURCE = (ROOT / "work_rank.py").read_text()

PAIRS = ((0, 1), (0, 2), (1, 2))


def load():
    return w.audit()


class TestWorkRows(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.a = load()
        cls.rows = cls.a["rows"]

    def test_rows_structure(self):
        self.assertEqual(len(self.rows), 6)
        self.assertEqual(list(self.rows), list(w.POLICIES))
        for name, r in self.rows.items():
            self.assertEqual(r["window"], 80)
            self.assertEqual(r["users"], w.USERS)
            self.assertLessEqual(r["empty"], r["users"])
            self.assertLessEqual(r["base_empty"], r["users"])
            self.assertEqual(r["users"] >= r["switch"] >= r["changed10"] >= r["negative"], True)
        self.assertEqual(self.rows["locked"]["switch"], 0)
        for name in w.POLICIES[1:]:
            self.assertEqual(self.rows[name]["switch"], w.SWITCH)
            self.assertEqual(self.rows[name]["changed10"], w.CHANGED)
        self.assertEqual(w.SWITCH - w.K, w.FIXED_MOVES)
        self.assertEqual(w.CHANGED - w.K, w.FIXED_MOVES - 1)

    def test_likes_cal_same_outcome(self):
        for key in ("ndcg", "recall", "negative", "coverage", "switch", "changed10"):
            self.assertEqual(self.rows["likes"][key], self.rows["cal"][key])


class TestTiming(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.a = load()
        cls.bench = cls.a["bench"]
        cls.rows = cls.a["rows"]

    def test_requests_and_ratios(self):
        times = self.bench["time"]
        self.assertEqual(set(times), set(w.POLICIES))
        total = sum(e["users"] * e["reps"] for e in times.values())
        self.assertEqual(total, w.USERS * len(w.POLICIES))
        self.assertEqual(total, 39252)
        base = times["locked"]["v"]
        for name, e in times.items():
            self.assertEqual((e["window"], e["users"], e["reps"]), (80, w.USERS, 1))
            v = e["v"]
            self.assertLessEqual(v[6], v[5], name)
            self.assertLessEqual(v[5], v[7], name)
            self.assertLessEqual(v[4] / base[4], 1.05, name)
            self.assertAlmostEqual(self.rows[name]["p95_ratio"], v[4] / base[4], delta=5e-7)

    def test_relative_two_references(self):
        times, rel = self.bench["time"], self.bench["relative"]
        sticky = times["sticky"]["v"][0]
        for name, r in rel.items():
            save = sticky - times[name]["v"][0]
            self.assertAlmostEqual(r[0], save, delta=1e-7)
            ratio = times[name]["v"][0] / sticky - 1
            self.assertAlmostEqual(r[1], ratio, delta=1e-7)
            if name != "sticky":
                self.assertEqual(r[0] > 0, r[1] < 0, name)
        # likes vs locked: point -5.49%, CI [-7.42%, -3.89%], never 5%
        v = times["likes"]["v"]
        self.assertEqual(f"{v[5] * 100:+.2f}%", "-5.49%")
        self.assertGreater(v[7], -0.05)  # upper bound not below -5%
        self.assertEqual(f"{v[6] * 100:+.2f}% {v[7] * 100:+.2f}%", "-7.42% -3.89%")
        # gain vs sticky smaller than gain vs locked
        self.assertLess(abs(rel["likes"][1]), abs(v[5]))
        # main-test point saving (likes vs sticky) exceeds the action upper bound
        emp = self.a["head"]["empirical"]["upper"]
        self.assertGreater(rel["likes"][0], emp)


class TestOutcomes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.a = load()
        cls.log = cls.a["check"]
        cls.rows = cls.a["rows"]

    def test_outcome_groups_moves(self):
        for name in w.POLICIES:
            g = self.log["groups"][name]
            self.assertEqual(sum(x["n"] for x in g), w.USERS)
            o = self.log["outcome"][name]
            self.assertEqual(sum(x["neg"] for x in g), int(round(o[8])))
            self.assertEqual(sum(x["pos"] for x in g), int(round(o[9])))
        for name in w.POLICIES[1:]:
            m = self.log["moves"][name]
            sig = sorted((x["old"], x["new"], x["n"], x["ch"]) for x in m)
            self.assertEqual(sig, [("B", "DS", 141, 141), ("B", "ST", 382, 382), ("ST", "ALS40", 1, 0)])
            other = [x for x in m if (x["old"], x["new"]) != ("B", "ST")]
            self.assertEqual(sum(x["neg"] for x in other), 2)
            self.assertEqual(sum(x["pos"] for x in other), 4)
            self.assertEqual(sum(x["neg"] for x in m), int(round(self.log["outcome"][name][8])))

    def test_sticky_and_reference_rows(self):
        out = self.log["outcome"]
        s, l = out["sticky"], out["locked"]
        self.assertEqual((int(s[8]), int(s[9])), (10, 20))
        for name in ("sticky", "cost"):
            alloc = {r["name"]: r for r in w.parse_allocation_json()}[name]
            for k in ("ndcg", "recall", "negative", "coverage", "switch", "changed10"):
                self.assertEqual(self.rows[name][k], alloc[k], f"{name} {k} vs allocation.json")
        self.assertEqual(self.rows["likes"]["negative"], 13)
        self.assertEqual(self.rows["work"]["negative"], 12)
        self.assertEqual(self.rows["cal"]["negative"], 13)


class TestVerdicts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.a = load()

    def test_independent_verdicts_match_screen(self):
        saved = json.loads(VERDICTS.read_text())
        raw = w.parse_work_json()
        fresh = independent.judge_all(raw)
        self.assertEqual(saved, fresh)
        counts = {}
        for row, j in zip(raw, fresh):
            counts[j["verdict"]] = counts.get(j["verdict"], 0) + 1
            strict, relaxed = self.a["check"]["screen"][row["name"]]
            self.assertEqual(strict[0], j["verdict"], row["name"])
            self.assertEqual(relaxed[0], j["relaxed"]["verdict"], row["name"])
        self.assertEqual(counts, {"HOLD": 1, "REVIEW": 5})
        self.assertEqual(self.a["check"]["screen"]["locked"][0], ("HOLD", ["unchanged"]))
        for name in ("sticky", "cost", "likes", "work", "cal"):
            self.assertEqual(self.a["check"]["screen"][name][0], ("REVIEW", ["ndcg"]))

    def test_independent_gate_rejects_invalid_rows(self):
        base = copy.deepcopy(self.a["rows"]["likes"])
        bad = copy.deepcopy(base)
        bad["switch"] = 1  # below changed10
        self.assertEqual(independent.judge(bad)["verdict"], "HOLD")
        bad = copy.deepcopy(base)
        bad["changed10"] = 6000
        self.assertEqual(independent.judge(bad)["verdict"], "HOLD")
        bad = copy.deepcopy(base)
        bad["negative"] = 524
        self.assertEqual(independent.judge(bad)["verdict"], "HOLD")
        bad = copy.deepcopy(base)
        bad["base_coverage"] = 0
        self.assertEqual(independent.judge(bad)["verdict"], "HOLD")
        bad = copy.deepcopy(base)
        bad["ndcg"] = [0.001, 0.002, 0.0005]  # malformed interval
        self.assertEqual(independent.judge(bad)["verdict"], "HOLD")


class TestStabilityAndFit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.a = load()
        cls.check = cls.a["check"]

    def test_repeat_ranges(self):
        repeat = self.check["repeat"]
        self.assertEqual(len(repeat), 6)
        for wv, want in ((70, [".175", ".087", ".091"]), (80, [".158", ".122", ".091"])):
            got = [f"{repeat[(wv, i, j)][3]:.3f}"[1:] for i, j in PAIRS]
            self.assertEqual(got, want)
        above = [k for k, z in repeat.items() if z[7] > 0]
        self.assertEqual(len(above), 2)  # only two difference intervals entirely > 0
        for k, z in repeat.items():
            if k not in above:
                self.assertLessEqual(z[7], 0, k)
                self.assertGreater(z[8], 0, k)

    def test_pred_and_calibration(self):
        pred = self.check["pred"]
        want_new = {"cost": ".458", "likes": ".510", "work": ".480", "cal": ".510"}
        want_old = {"cost": ".187", "likes": ".228", "work": ".208", "cal": ".228"}
        for k in w.CANDIDATES:
            self.assertEqual(f"{pred[k]['rho_new'][0]:.3f}"[1:], want_new[k])
            self.assertEqual(f"{pred[k]['rho_old'][0]:.3f}"[1:], want_old[k])
        self.assertEqual(self.check["equal"], True)
        self.assertEqual(sorted(self.check["cal_replace"].values()), [0, 17, 17])
        # previous cost forest baseline from allocation noise.log
        legacy = w.parse_legacy_noise()
        self.assertEqual((min(legacy.values()), max(legacy.values())), (69, 106))
        self.assertEqual(self.check["degree"], {70: 23, 80: 19})
        counts = self.a["probe"]["counts"]
        self.assertEqual((counts[70]["catalog"], counts[80]["catalog"]), (36529, 50977))

    def test_fit_work_and_collection_cost(self):
        fit = self.a["bench"]["fit_work"]  # 2.06 ms belongs to the bench batch
        self.assertEqual(f"{fit['near']:.8f}", "0.00001167")
        self.assertEqual(fit["tag"], 0.0)
        self.assertEqual(f"{fit['cpu']:,.2f}", "1,638.52")
        self.assertEqual(f"{fit['fit']:.2f}", "2.06")
        self.assertNotEqual(fit["fit"], self.a["check"]["fit_work"]["fit"])
        self.assertEqual(f"{self.a['total_ms']:,.0f}", "1,768")
        self.assertEqual(f"{self.a['total_ms'] / 1e6:.5f}", "0.00177")
        c80 = self.a["probe"]["counts"][80]
        self.assertEqual(f"{c80['build'] + c80['elapsed']:.2f}", "104.27")
        # cal vs likes identical decisions but 0.02227 ms slower in main timing
        diff = self.a["bench"]["time"]["cal"]["v"][0] - self.a["bench"]["time"]["likes"]["v"][0]
        self.assertEqual(f"{diff:.5f}", "0.02227")

    def test_source_definitions_match_report(self):
        self.assertIn("z = features[:, 2]", RANK_SOURCE)          # likes
        self.assertIn("z = features[:, :2].sum(1)", RANK_SOURCE)  # near + tag inverted
        self.assertIn("LinearRegression(positive=True)", RANK_SOURCE)
        self.assertIn("rng.choice(len(x), 128, replace=False)", RANK_SOURCE)


class TestCrossAndHeadroom(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.a = load()
        cls.cross = cls.a["cross"]
        cls.head = cls.a["head"]
        cls.head_share = cls.a["share"]
        cls.five = cls.a["five"]

    def test_cross_six(self):
        cross, six = self.cross["cross"], self.cross["six"]
        self.assertEqual(self.cross["disagree"], (362, 0))
        pred = self.a["check"]["pred"]
        self.assertEqual(pred["likes"]["vs_sticky"] + pred["cal"]["vs_sticky"], 362)
        z = cross[("sticky", "likes")]
        self.assertEqual([f"{x:+.6f}" for x in (z[0], z[3])], ["+0.009545", "+0.000751"])
        self.assertEqual([f"{x:+.6f}" for x in (z[6], z[7], z[8])], ["+0.010296", "-0.007304", "+0.027344"])
        self.assertEqual([f"{x:+.6f}" for x in z[9:15]],
                         ["+0.000051", "-0.000339", "+0.000438", "-0.000328", "-0.001142", "+0.000520"])
        zc = cross[("sticky", "cal")]
        self.assertEqual(f"{zc[6]:.6f}", "0.010190")
        self.assertLess(zc[7], 0)
        self.assertGreater(zc[8], 0)
        for key in cross:
            zz, ss = cross[key], six[key]
            self.assertEqual(sum(1 for x in ss if x > 0) + sum(1 for x in ss if x < 0), 6, key)
            if key[0] == "sticky":
                self.assertEqual((sum(1 for x in ss if x > 0), sum(1 for x in ss if x < 0)), (5, 1), key)
            self.assertAlmostEqual(sum(ss) / 6, zz[6], delta=2e-8)
        lc = cross[("likes", "cal")]
        self.assertEqual(lc[0:3] + lc[9:15], [0.0] * 9)
        self.assertNotEqual(lc[3], 0.0)  # dispatch overhead is not zero
        out = self.a["check"]["outcome"]
        self.assertEqual(int(round(out["likes"][8] - out["sticky"][8])), 3)
        self.assertEqual(int(round(out["likes"][9] - out["sticky"][9])), -3)

    def test_headroom_arithmetic(self):
        emp, held, churn, mean = (self.head["empirical"], self.head["held"],
                                  self.head["churn"], self.head["mean_held"])
        self.assertEqual(emp["k"], w.K)
        self.assertLessEqual(emp["overlap"], w.K)
        self.assertEqual(f"{emp['upper']:.6f}", "0.023144")
        self.assertEqual(f"{self.head_share * 100:.3f}%", "0.565%")
        self.assertEqual(f"{self.five:.6f}", "0.204825")
        self.assertEqual(sorted(churn.values()), [96, 114, 115])
        self.assertEqual(sorted(held), [0, 1, 2])
        for h, e in held.items():
            self.assertGreaterEqual(e["single"], e["held"], h)
        got = [f"{held[h]['held']:+.6f}" for h in (0, 1, 2)]
        self.assertEqual(got, ["+0.006636", "-0.002358", "+0.002033"])
        self.assertEqual(f"{mean[0]:+.6f} {mean[1]:+.6f} {mean[2]:+.6f}",
                         "+0.002104 -0.010590 +0.014683")


class TestReportClaims(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.a = load()

    def test_report_phrases(self):
        out = self.a["check"]["outcome"]
        times = self.a["bench"]["time"]
        rel = self.a["bench"]["relative"]
        check = self.a["check"]
        cross = self.a["cross"]["cross"]
        head = self.a["head"]
        # main table lines derived from OUTCOME/TIME/RELATIVE + work.json
        for name in w.POLICIES:
            o, row, v = out[name], self.a["rows"][name], times[name]["v"]
            if name == "locked":
                r = rel["locked"]
                cell = f"{r[1] * 100:+.2f}% [{r[2] * 100:+.2f}%, {r[3] * 100:+.2f}%]"
            elif name == "sticky":
                cell = "基准"
            else:
                r = rel[name]
                cell = f"{r[1] * 100:+.2f}% [{r[2] * 100:+.2f}%, {r[3] * 100:+.2f}%]"
            nd = f"{o[0]:.6f}"[1:]
            rc = f"{o[1]:.6f}"[1:]
            line = (f"| {name} | {nd} | {rc} | {row['coverage']} | "
                    f"{int(round(o[8]))}/{int(round(o[9]))} | {v[0]:.3f} | {v[4]:.3f} | {cell} |")
            self.assertIn(line, REPORT, name)
        # claim phrases
        pred = check["pred"]
        mean = head["mean_held"]
        for phrase in (
            "t70、t80 片库大小分别为 36,529 与 50,977",
            "每批每人一次，6 版共 39,252 个正式请求",
            "五个候选均为 524 人换路、523 人前十变化",
            "对 locked 的严格筛查都因 NDCG 进入 REVIEW",
            "仍不足以保证至少节省 5%",
            "t80 只有 19/727 人的有效近邻条数不等于喜欢数 × 100",
            "与上次成本森林 69–106 人相比",
            "对两者与 Sticky 路径不同的 362 人重测。两边各换入 181 人",
            "t80 工作量元数据构建与全部 727 人计数约 104.27 ms",
            "按本轮采集实现连同两窗完整计数和名单排序，约 1,768 ms",
            "100 万次请求只摊一次相当于每次 0.00177 ms",
            "约 0.565%",
            "5% 需要约 0.204825 ms",
            "三份名单两两替换 96、114、115 人",
            "如果把两轮实测最省的人留给第三轮",
        ):
            self.assertIn(phrase, REPORT)
        # numbers rebuilt from logs appear in the report
        r70 = "、".join(f"{check['repeat'][(70, i, j)][3]:.3f}"[1:] for i, j in PAIRS)
        r80 = "、".join(f"{check['repeat'][(80, i, j)][3]:.3f}"[1:] for i, j in PAIRS)
        self.assertIn(f"t70 三对差值排序相关分别为 {r70}，t80 为 {r80}", REPORT)
        new_txt = "、".join(
            f"{k} {pred[k]['rho_new'][0]:.3f}"[1:] if False else f"{k} " + f"{pred[k]['rho_new'][0]:.3f}"[1:]
            for k in w.CANDIDATES
        )
        self.assertIn(f"与新三轮动作节省中位数的 t80 Spearman 相关为 {new_txt}", REPORT)
        old_txt = "、".join(f"{pred[k]['rho_old'][0]:.3f}"[1:] for k in w.CANDIDATES)
        self.assertIn(f"若改用旧整请求差值，分别为 {old_txt}", REPORT)
        self.assertIn(f"HELD" if False else "固定名单按用户重采样的区间 "
                      f"[{mean[1]:+.6f},{mean[2]:+.6f}]", REPORT.replace("−", "-"))
        self.assertIn(f"均值 **{mean[0]:+.6f} ms**", REPORT)
        self.assertIn("三次验证为 " + "、".join(f"{head['held'][h]['held']:+.6f}" for h in (0, 1, 2)) + " ms", REPORT)
        lc = cross[("sticky", "likes")]
        self.assertIn(f"路径贡献 {lc[0]:+.6f} ms，调度贡献 {lc[3]:+.6f} ms", REPORT)
        self.assertIn(f"折合全窗每请求节省 {lc[6]:.6f} ms", REPORT)
        zc = cross[("sticky", "cal")]
        self.assertIn(f"cal 同口径节省 {zc[6]:.6f} ms", REPORT)
        self.assertIn(f"负翻转多 3 人、正翻转少 3 人", REPORT)
        self.assertIn(f"额外空间只有 **0.023144 ms**", REPORT)
        self.assertIn("0.165246", REPORT)
        self.assertIn("0.142102", REPORT)
        self.assertAlmostEqual(0.165246 - 0.142102, 0.023144, delta=1e-9)

    def test_report_scope_and_limits(self):
        # the report explicitly says the upper bound is conditional and not a
        # cross-machine guarantee, and that t90 stays sealed.
        self.assertIn("该上界仅对本批固定动作样本与相加假设成立", REPORT)
        self.assertIn("不是对新机器、未来请求或含缓存交互的整机服务的理论保证", REPORT)
        self.assertIn("未在 M4 或集群验证", REPORT)
        self.assertIn("不能把目标口径改变说成模型本身的提升", REPORT)


class TestNegativeCases(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.a = load()

    def _raise(self, fn, *args):
        with self.assertRaises(AssertionError):
            fn(*args)

    def test_tampered_rows_rejected(self):
        raw = copy.deepcopy(w.parse_work_json())
        w.validate_work_rows(raw)
        bad = copy.deepcopy(raw)
        bad[1]["switch"] = 500
        self._raise(w.validate_work_rows, bad)
        bad = copy.deepcopy(raw)
        bad[2]["negative"] = 600
        self._raise(w.validate_work_rows, bad)
        bad = copy.deepcopy(raw)
        bad[0]["cpu"] = [0.0, 0.001, 0.0]
        self._raise(w.validate_work_rows, bad)
        bad = copy.deepcopy(raw)
        del bad[5]
        self._raise(w.validate_work_rows, bad)
        bad = copy.deepcopy(raw)
        bad[4]["p95_ratio"] = 0.0
        self._raise(w.validate_work_rows, bad)

    def test_tampered_outcomes_groups_moves_rejected(self):
        log = copy.deepcopy(self.a["check"])
        rows = self.a["rows"]
        w.validate_outcomes(log, rows)
        log["outcome"]["sticky"][0] += 0.0001
        self._raise(w.validate_outcomes, log, rows)
        log2 = copy.deepcopy(self.a["check"])
        log2["pair"]["likes"][1] += 0.0001
        self._raise(w.validate_outcomes, log2, rows)
        log3 = copy.deepcopy(self.a["check"])
        log3["groups"]["work"][0]["n"] += 1
        self._raise(w.validate_groups_moves, log3, rows)
        log4 = copy.deepcopy(self.a["check"])
        m = log4["moves"]["cal"]
        for x in m:
            if x["new"] == "DS":
                x["neg"] += 1
        self._raise(w.validate_groups_moves, log4, rows)
        log5 = copy.deepcopy(self.a["check"])
        for x in log5["moves"]["cost"]:
            if (x["old"], x["new"]) == ("B", "ST"):
                x["n"] = 383
        self._raise(w.validate_groups_moves, log5, rows)

    def test_tampered_timing_rejected(self):
        bench = copy.deepcopy(self.a["bench"])
        rows = self.a["rows"]
        w.validate_timing(bench, rows)
        bench["time"]["likes"]["v"][5] += 0.001
        self._raise(w.validate_timing, bench, rows)
        bench2 = copy.deepcopy(self.a["bench"])
        bench2["time"]["work"]["v"][4] = 20.0
        self._raise(w.validate_timing, bench2, rows)
        bench3 = copy.deepcopy(self.a["bench"])
        bench3["relative"]["cost"][0] = -abs(bench3["relative"]["cost"][0])
        self._raise(w.validate_timing, bench3, rows)
        bench4 = copy.deepcopy(self.a["bench"])
        bench4["time"]["sticky"]["users"] = 6541
        self._raise(w.validate_timing, bench4, rows)
        bench5 = copy.deepcopy(self.a["bench"])
        bench5["time"]["cal"]["v"][7] = bench5["time"]["cal"]["v"][5] - 1  # interval order
        self._raise(w.validate_timing, bench5, rows)

    def test_tampered_stability_cross_fit_headroom_rejected(self):
        check = copy.deepcopy(self.a["check"])
        rows = self.a["rows"]
        probe = self.a["probe"]
        w.validate_stability(check, rows, probe)
        check["pred"]["likes"]["vs_sticky"] = 383
        self._raise(w.validate_stability, check, rows, probe)
        check2 = copy.deepcopy(self.a["check"])
        check2["equal"] = False
        self._raise(w.validate_stability, check2, rows, probe)
        check3 = copy.deepcopy(self.a["check"])
        check3["cal_replace"][(0, 1)] = 383
        self._raise(w.validate_stability, check3, rows, probe)
        cross = copy.deepcopy(self.a["cross"])
        w.validate_cross(cross, self.a["check"], rows)
        cross["cross"][("sticky", "likes")][6] += 0.001
        self._raise(w.validate_cross, cross, self.a["check"], rows)
        cross2 = copy.deepcopy(self.a["cross"])
        cross2["cross"][("likes", "cal")][0] = 0.0001
        self._raise(w.validate_cross, cross2, self.a["check"], rows)
        cross3 = copy.deepcopy(self.a["cross"])
        cross3["disagree"] = (362, 1)
        self._raise(w.validate_cross, cross3, self.a["check"], rows)
        head = copy.deepcopy(self.a["head"])
        w.validate_headroom(head, self.a["bench"])
        head["held"][0]["single"] = 0.0001
        self._raise(w.validate_headroom, head, self.a["bench"])
        head2 = copy.deepcopy(self.a["head"])
        head2["empirical"]["overlap"] = 383
        self._raise(w.validate_headroom, head2, self.a["bench"])
        head3 = copy.deepcopy(self.a["head"])
        head3["mean_held"][0] += 0.001
        self._raise(w.validate_headroom, head3, self.a["bench"])
        head4 = copy.deepcopy(self.a["head"])
        head4["churn"][(0, 1)] = 383
        self._raise(w.validate_headroom, head4, self.a["bench"])


if __name__ == "__main__":
    unittest.main()
