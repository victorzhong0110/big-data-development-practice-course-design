# 独立复核记录 · 组内分流与全窗计时（fraction-audit）

对象：`stability/08-fraction` @ `24e4543502bc1b4c72fdb300a664265dd4cb3a36` 与 `stability/09-census` @ `927bf05c83db3d43fd2274d87f0424eddba5922c`（base `8e1769f`）。分支 `stability/deepseek-fraction` 基于 `927bf05`，只新增独立文件，不改已有实验、不改 main、不开 PR、不碰 t90、无用户数据。

## 范围

- 独立运行（外接盘，Python 3.13，标准库）：用 `stability/independent.py`（实现同 `deepseek-gate` b59ff2a）对 `stability/evidence/fraction.json` 两档判定，输出 `stability/verdicts/fraction.json`；运行 `python3 stability/test_deepseek_fraction.py`（15 项，含负例），全部通过。
- 静态复核：`08-fraction`（fraction.py、matched.py、route_cost.py、evaluate.py/timing.py 改动、运行日志与 JSON）、`09-census`（census.py、census_check.py、census.log、census-screen.log）、`FRACTION.md` 及与 `07-review` 的差异。`git diff 08..09` 确认未改 `fraction.json`、`fraction.log`、`fraction-time.log`、`matched.log`、`route.log`。
- 未复跑：无私有 seed42 快照、ML32、Spark 或线上环境，未重跑训练、计时或抽样模拟；仅做聚合一致性、算术关系与独立判定复核。

## 判定结果（fraction.json，10 行）

主线：HOLD 7 / REVIEW 2 / REJECT 1；放宽：HOLD 7 / REVIEW 3。
- t80 sticky、t80 target：严格与放宽均 REVIEW，正收益证据均只有 NDCG 下限 > 0（sticky 0.00014821，target 0.00007285）；无 CPU 或 Recall 理由。
- t80 free_margin：严格 REJECT（前十变化 13.27% > 10%），放宽 REVIEW（仅 ndcg 下限 0.00023333 > 0）。
- t70 全部 HOLD（无可分配剩余额度，sticky/target 与 budget 数值完全相同，属退化一致性对照）；locked 按无切换 HOLD。逐行理由见 `verdicts/fraction.json`。

## 全窗计时复核（census.log + census-screen.log）

- 四行 TIME 均为 t80、6542 人、每版 1 次（合计 26,168 次正式请求，与 FRACTION.md 一致），版本集合为 locked/budget/sticky/target。
- CPU 相对旧规则：budget +1.11% [−0.32%, +2.68%]，sticky −2.37% [−3.67%, −0.98%]，target −0.44% [−2.00%, +1.16%]，与 census.log 的 ratios/区间逐项一致（重算差 ≤1.5e-8）。
- p95 比：budget 0.987625、sticky 1.008338、target 0.998700，均 ≤1.05；与 census-screen.log 一致。
- 用原质量行（fraction.json t80）替换全窗 CPU/p95 后独立判定：locked HOLD unchanged，budget HOLD no_gain，sticky/target 两档均 REVIEW 且唯一理由为 ndcg，与 census-screen.log 一致。没有方案达到 CPU 上限 ≤−5%（三者上界均 > −0.05）。
- 报告数值核对：sticky 相对旧规则平均省 0.092 ms（重算 0.09179），调度多 0.028 ms（0.02789）；报告表格的 3/4/6 位舍入与日志一致。

## 两个挑战点

1. **“挑人比随机好”**：等人数对照中，sticky 观测 NDCG 贡献 0.00040562、期望 0.00030812、随机 95% 范围 [0.00003502, 0.00058155]；target 观测 0.00026593、期望 0.00021536、范围 [−0.00005274, 0.00048624]（Recall 与负翻转同样落在范围内）。两者都在随机范围内；target 负翻转 3 人恰在随机范围 [3, 12] 下界，组内 Recall 对全窗贡献比期望低 0.000189。聚合证据不支持“特征树选人优于同人数随机”；主表 NDCG 增益含原本允许的整组切换，不能全归给分流。报告已写“尚不能认定特征树具有组内选人优势”，核对成立。
2. **“局部节省能否外推”**：route.log 的 −51.29% [−52.48%, −50.08%] 只属于 t80 的 727 名 B→ST 子集，且跳过调度、其他动作与网络。折算到全窗，727 人平均省 0.246 ms，sticky 382 人省 0.129 ms，target 267 人省 0.091 ms；即便直接按全窗均值，相对 locked 3.875 ms 也仅约 3.3%。实际全窗 census 的 sticky 仅 −2.37% 且区间上界 −0.98% 未达 −5%，调度开销反而 +0.028 ms；两次计时为独立运行不能精确相减归因。把局部比例当成全窗 CPU 变化会不当地触发 CPU 正收益，报告明确“不能将局部百分比外推为系统收益”“没有方案可靠节省至少 5%”，核对成立。

## 舍入容差

- 计数、人数、转移数与分组加总：精确整数相等。
- `TOL_PAIR = 2e-8`：OUTCOME 差值与 PAIR 均值、fraction.json 均值比对（实测最大 1.0e-8）。
- `TOL_WEIGHTED = 2e-7`：由 7 位小数的 GROUP/MOVE 均值重建总体差值（实测最大 3.8e-8）。
- `TOL_MATCH = 2e-8`：matched 观测/期望对比 MOVE 贡献（实测最大 6.0e-9）。
- `TOL_ROUTE = 1e-7`：route 比值与摊销节省算术（实测最大 4.6e-8）。
- `TOL_CENSUS = 1e-7`：census 比值的 7 位小数重算（实测最大 1.5e-8）；表格按 3/4/6 位小数精确比对。

## 无法复核之处

- 逐用户结果、hash 分桶、叶归属、树拟合、bootstrap 抽样与 matched 的 10,000 次抽样分位只能验证区间包含观测和内部恒等式，不能从聚合日志重放。
- 512 人主测中各路径实际人数（38/24）未入日志；各盐的区间下限未记录；计时样本本身不可复现，且各脚本独立运行（fraction.log ALLOC 82.17 ms、fraction-time 70.88 ms、matched 100.59 ms、route 112.63 ms、census 84.28 ms），只能核对其算术与报告引用的对应日志。
- 私有快照未重跑，08/09 的原始实验与 512/6542 请求级原始数据不在公开仓库。
