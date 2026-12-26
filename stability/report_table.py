"""Generate two-window scorecard from public aggregate records."""

import json
import sys
from pathlib import Path

from decision import screen


def table(root):
    rows = json.loads((root / "gate.json").read_text())

    def collect(filename, pre):
        lines = (root / filename).read_text().splitlines()
        return {
            (int(s[1]), s[2]): list(map(float, s[3:]))
            for s in map(str.split, lines)
            if s and s[0] == pre
        }

    quality = collect("quality.log", "OUTCOME")
    runtime = collect("timing.log", "TIME")
    print(
        "# 版本筛查复核表\n\n成本为本轮热索引配对计时，单位毫秒。变化人数相对同窗旧规则。负翻转为原有命中、更新后无命中的人数。正翻转反之。\n"
    )
    for w in [70, 80]:
        print(f"## t{w}\n")
        print(
            "| 方案 | NDCG@10 | Recall@100 | 覆盖 | 换路 | 前十顺序或成员变化 | 首位变化 | 负 / 正翻转 | CPU | p95 | 严格 / 放宽 |"
        )
        print("|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|")
        for row in rows:
            if row["window"] != w:
                continue
            k = row["name"]
            q = quality[w, k]
            t = runtime[w, k]
            assert (
                len(q) == 14
                and row["switch"] == q[2]
                and row["changed10"] == q[3]
                and row["negative"] == q[8]
            )
            assert abs(q[0] - quality[w, "locked"][0] - row["ndcg"][0]) < 2e-8
            assert abs(q[1] - quality[w, "locked"][1] - row["recall"][0]) < 2e-8
            assert abs(t[2] / runtime[w, "locked"][2] - 1 - row["cpu"][0]) < 2e-6
            status = " / ".join(screen(row, r)[0] for r in (False, True))
            print(
                f"| {k} | {q[0]:.6f} | {q[1]:.6f} | {row['coverage']} | {q[2]:.0f} | {q[3]:.0f} | {q[5]:.0f} | {q[8]:.0f} / {q[9]:.0f} | {t[2]:.3f} | {t[6]:.3f} | {status} |"
            )
        print()


if __name__ == "__main__":
    table(Path(sys.argv[1]))
