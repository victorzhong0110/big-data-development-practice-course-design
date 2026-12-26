# 独立分流判定 · stability/deepseek-fraction

- 基线：`stability/09-census` @ `927bf05c83db3d43fd2274d87f0424eddba5922c`（08-fraction 的三类实验证据在 09-census 未改动）。
- 判定器：`stability/independent.py`（与 `stability/deepseek-gate` @ `8897baf` 的 b59ff2a 实现相同，纯标准库，两档：主线/放宽 ×2）。
- 输入：`stability/evidence/fraction.json`（10 行：t70/t80 各 locked、free_margin、budget、sticky、target）。
- 命令：`python3 stability/independent.py stability/evidence/fraction.json > stability/verdicts/fraction.json`。

## 计数

| 档次 | HOLD | REVIEW | REJECT |
|---|---:|---:|---:|
| 主线 | 7 | 2 | 1 |
| 放宽 | 7 | 3 | 0 |

- 主线 REJECT：t80 free_margin（前十变化 868/6542=13.27% > 10%）；放宽线转 REVIEW（仅 ndcg 下限 > 0）。
- 主线 REVIEW：t80 sticky、t80 target（均为 NDCG 下限 > 0；放宽线相同，理由仍只有 ndcg）。
- t70 全部 HOLD：无拆分剩余额度（sticky/target 退化为 budget），无正收益证据；locked 无切换 HOLD。
- 全窗计时（09-census）不写入 fraction.json，另由 `stability/evidence/census.log` 在原质量行上替换 CPU/p95 后复判，见 `stability/DEEPSEEK_FRACTION.md`。
