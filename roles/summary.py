"""Produce the linked Markdown table from aggregate logs alone."""

import sys
from pathlib import Path

import numpy as np


def table(folder):
    lines = []
    for filename in ["audit2", "tiny2", "main2", "time2"]:
        lines.extend(
            p.split()
            for p in (folder / (filename + ".log")).read_text().splitlines()
            if p.strip()
        )
    print("# 联合分流复测逐窗表\n")
    print(
        "质量用全体有效用户。CPU、墙钟、p95 均以毫秒计。两种负载各有自己的 B 对照，节省列为相对同组 B 的平均 CPU 变化，正值表示节省。未计时的消融见聚合记录。\n"
    )
    for w in ["70", "80"]:
        quality = {}
        bench = {}
        for a in lines:
            if a[1] != w:
                continue
            if a[0] == "RESULT":
                quality[a[3]] = a[4:8]
            if a[0] == "TREE":
                quality[a[3]] = [a[4], a[11], a[18], a[19]]
            if a[0] == "TIME":
                assert int(a[-1]) == 0
                bench.setdefault(a[3], []).append(
                    np.array(a[5:7] + [a[10]], float) / 1000
                )
        quality["old"] = quality["B"]
        assert len(bench) == 20 and all(len(v) == 2 for v in bench.values())
        extra = {
            a[2]: [np.array([a[4], a[6], a[7]], float)]
            for a in lines
            if a[:2] == ["EXTRA", w]
        }
        assert len(extra) == 6
        for label, values in [
            ("主回放，每路径 256 人 × 2 轮", bench),
            ("配对复测，每路径 512 人 × 1 轮", extra),
        ]:
            print(f"## t{w} · {label}\n")
            print(
                "| 策略 | NDCG@10 | Recall@100 | 前十片数 | 空榜 | CPU | 墙钟 | p95 | 节省 |"
            )
            print("|---|---:|---:|---:|---:|---:|---:|---:|---:|")
            for key, v in values.items():
                n, r, cover, empty = quality[key]
                c, t, p = np.mean(v, axis=0)
                gain = 1 - c / np.mean(values["B"], axis=0)[0]
                print(
                    f"| {key} | {n} | {r} | {cover} | {empty} | {c:.3f} | {t:.3f} | {p:.3f} | {gain:.1%} |"
                )
            print()


if __name__ == "__main__":
    table(Path(sys.argv[1]))
