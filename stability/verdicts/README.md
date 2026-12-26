# 独立盲判记录 · stability/deepseek-gate

- 判定器：`stability/independent.py`（stability/deepseek-gate @ `b59ff2ab59fff1c5a843f55c2c26faf1ef9dcaf7`）。
- 输入：`stability/06-budget` @ `82c82d9cf88205b5930c6958d8955b7d3efd9995` 的 `stability/evidence/{gate,forward,budget}.json`。
  盲判时只取这三份 JSON 作为输入；提交本目录前未读该分支的源码、报告或其他输出。
- 命令：`python3 stability/independent.py <input.json> > stability/verdicts/<name>.json`。
- 输出：每行保留主线与放宽线的 verdict 与逐条理由（`reasons` / `relaxed.reasons`），原始顺序不变。

## 结果计数

| 文件 | 行数 | 主线 REVIEW / HOLD / REJECT | 放宽线 REVIEW / HOLD / REJECT |
|---|---:|---|---|
| gate.json | 14 | 1 / 7 / 6 | 1 / 9 / 4 |
| forward.json | 5 | 0 / 1 / 4 | 1 / 1 / 3 |
| budget.json | 6 | 0 / 5 / 1 | 1 / 5 / 0 |

两档结论不同的行：

- gate：`t70 fee`、`t80 fee` 主线 REJECT（换路率与前十变化率超主线）→ 放宽线 HOLD（无正收益证据）。
- forward：`t80 rolling_margin` 主线 REJECT（前十变化率 13.27% > 10%）→ 放宽线 REVIEW（放宽后前十变化率达标，正收益证据为 NDCG 下限 > 0 且 CPU 上限 −0.069629 ≤ −0.05）。
- budget：`t80 free_margin` 主线 REJECT（前十变化率 13.27% > 10%）→ 放宽线 REVIEW（放宽后前十变化率达标，正收益证据为 NDCG 下限 > 0）。

主线结论只有一行 REVIEW：gate 的 `t80 margin`（NDCG 下限 0.0001029 > 0）。`locked` 行因 `switch = 0` 按约定 HOLD；其余多数为无正收益证据 HOLD 或保护线/质量线 REJECT，逐行理由见对应 JSON。
