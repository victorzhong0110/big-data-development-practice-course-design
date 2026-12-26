# 独立固定配额判定 · stability/deepseek-allocation

- 基线：`stability/12-report` @ `795eff9f22521304ad9d1a22bf8f28327a573b20`（10-allocation/11-noise 的聚合证据在 12-report 未改动）。
- 判定器：`stability/independent.py`（与 `stability/deepseek-gate` @ `f809f41` 的 G1 修复版相同，纯标准库，主线/放宽两档）。
- 输入：`stability/evidence/allocation.json`（5 行：t80 的 locked、sticky、risk、cost、joint）。
- 命令：`python3 stability/independent.py stability/evidence/allocation.json > stability/verdicts/allocation.json`。

## 计数

| 档次 | HOLD | REVIEW | REJECT |
|---|---:|---:|---:|
| 主线 | 2 | 3 | 0 |
| 放宽 | 2 | 3 | 0 |

- locked：HOLD（`unchanged`，0 切换）。
- risk：HOLD（无正收益证据；NDCG 下限 −0.00002827 < 0，CPU 上界 −0.51% 未达 −5%）。
- sticky、cost、joint：两档均 REVIEW，唯一理由为 `ndcg` 下限 > 0（0.00014821 / 0.00031893 / 0.00010015）；没有任何 CPU 或 Recall 正收益理由。
- 与 `allocation.log` 的 `SCREEN` 行（locked HOLD unchanged；sticky REVIEW ndcg；risk HOLD no_gain；cost REVIEW ndcg；joint REVIEW ndcg）完全一致。
- 本判定仅回答"相对 locked 是否通过筛查"；相对 Sticky 的增量见 `stability/DEEPSEEK_ALLOCATION.md`（cost 相对 Sticky 的 NDCG/CPU 区间均跨零，暂无正向回本证据）。
