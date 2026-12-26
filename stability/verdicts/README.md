# 独立工作量判定 · stability/deepseek-workload

- 基线：`stability/17-headroom` @ `7b7f587d3325a67aaf901e8541432545b9894c66`（`stability/evidence/workload/work.json` 6 行）。
- 判定器：`stability/independent.py`（与 `stability/deepseek-gate` @ `f809f41` 的 G1 修复版相同，纯标准库，主线/放宽两档；不依赖 numpy 或私有数据）。
- 命令：`python3 stability/independent.py stability/evidence/workload/work.json > stability/verdicts/workload.json`。
- 结果：两档均为 **HOLD 1 / REVIEW 5 / REJECT 0**；与 `stability/evidence/workload/check.log` 中 `SCREEN 80 ...` 逐项一致。
  - locked：HOLD（unchanged；0 换路，无正收益证据）。
  - sticky、cost、likes、work、cal：REVIEW，唯一理由 `ndcg` 下限 > 0（0.00014821 / 0.00031893 / 0.00021025 / 0.00027257 / 0.00021025）；无任何 CPU 或 Recall 正收益理由。
- 本判定仅回答“相对 locked 是否过筛查”，不代表优于 Sticky；相对 Sticky 的差与区间见 `stability/DEEPSEEK_WORKLOAD.md` 与 `WORKLOAD.md`。
