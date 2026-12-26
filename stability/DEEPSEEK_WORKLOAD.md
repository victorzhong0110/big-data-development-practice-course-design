# 独立复核记录 · 工作量预测、同名单对照与上界（workload-audit）

对象：`stability/17-headroom` @ `7b7f587d3325a67aaf901e8541432545b9894c66`（base main `8e1769f4938bded614fca4016bc102e02440d469`；包含 15-workload `a62e85c`、16-cross `e6f1ce5`、17-headroom `7b7f587`），`stability/WORKLOAD.md`、`stability/evidence/workload/*.log` 与 `work.json`。分支 `stability/deepseek-workload` 基于 `7b7f587`，只新增独立文件：`stability/independent_workload.py`、`stability/test_deepseek_workload.py`、`stability/independent.py`（与 `stability/deepseek-gate` @ `f809f41` 的 G1 修复版相同的纯标准库判定器，用于重判 work.json）、`stability/verdicts/{workload.json,README.md}`、本文件、`stability/DEEPSEEK_SCAN.md`。未改已有实验、未改 main、无 PR、不碰 t90、无用户数据。

## 复现与范围

- 纯标准库运行（本机 Python 3.11）：
  - `python3 stability/independent_workload.py` → `{"rows": ["locked:0/0/0",...,"cal:524/523/13"], "requests": 39252, "collection_ms": 1768.36, "headroom_share": 0.00565}`；
  - `python3 stability/test_deepseek_workload.py` → **20 项通过**（含全部篡改负例与独立判定器一致性）；
  - `python3 stability/independent.py stability/evidence/workload/work.json > stability/verdicts/workload.json`。
- 静态阅读：`WORKLOAD.md`、`WORK-PLAN.md`、`work.sh`、`work_probe.py`、`work_rank.py`、`work_check.py`、`work_cross.py`、`headroom.py`、`test_work.py`、`decision.py`、`allocation.py`、`timing.py`。
- 未复跑：无私有 seed42 快照（`probe70/80.npz`、`private-70/80.npz`）、无 nightly numpy/scikit-learn/scipy/lightgbm 环境，未重跑 `work_probe`、`work_rank`、`work_check`、`work_cross`、`headroom` 与 `test_work.py`；仅聚合恒等式、独立判定、报告数字复算与静态代码阅读。

## 判定（work.json，6 行）

两档相同：**HOLD 1（locked）/ REVIEW 5（sticky、cost、likes、work、cal）/ REJECT 0**，与 `check.log` 的 `SCREEN 80 ...` 逐项一致（locked `('HOLD', ['unchanged'])`；其余五个 `('REVIEW', ['ndcg'])`）。

- 五个候选唯一正收益理由均为 `ndcg` 下限 > 0：sticky 0.00014821、cost 0.00031893、likes 0.00021025、work 0.00027257、cal 0.00021025；没有任何 CPU 或 Recall 正收益理由。
- likes 的 NDCG 下限 > 0 只是相对 locked 的筛查结论，不能推断优于 Sticky（相对 Sticky 的 NDCG 差 +0.000051 [−0.000339, +0.000438] 跨零，见下）。
- 本判定器对非法行（switch<changed10、changed10>users、negative>changed10、base_coverage=0、区间反序）一律 HOLD（测试覆盖）。

## 已复核的聚合恒等式与报告数字（全部由日志推出）

- **6×6542=39,252 次主请求**：`bench.log` 6 行 `TIME 80 <name> 6542 1`；`TIME` 字段 v[0] 为 CPU 均值、v[4] p95、v[5:8] 为相对 locked 的比率及区间，v[5] 重算 = v[0]/locked v[0]−1（容差 1e-7）；p95 比 = v[4]/locked v[4] ≤ 1.05，与 work.json 的 cpu/p95_ratio 一致。主表 6 行 NDCG/Recall/覆盖/翻转/CPU/p95/相对 Sticky 变化逐格与日志一致（测试按数据拼出每一行验证）。
- **两种参照与方向**：`RELATIVE` 相对 Sticky：save = sticky v[0]−v[0]，ratio = v[0]/sticky v[0]−1，两者符号相反（锁定行 save<0/ratio>0；其余按行检查）；区间包含点估计；sticky 全 0。likes 对 locked CPU −5.49% [−7.42%, −3.89%]，上界 −3.89% 未低于 −5% → “不足以保证至少节省 5%”；对 Sticky 的收益（−1.41%）小于对 locked。主测对 Sticky 的省时点估计（likes +0.05788 ms）超过事后上界 0.023144，属分批/共同阶段抖动，报告已说明不能直接当作可实现动作节省。
- **等人数与预算**：6 行 `users=6542`、`base_coverage=1341`、`empty/base_empty=9`；五个候选 switch=524（382+142）、changed10=523（382+141）；每组 `GROUP` 人数 [292,464,5786] 合计 6542，加权 NDCG/Recall 与 `OUTCOME−locked` 一致；`MOVE` 结构恒为 ST→ALS40 1 人（ch=0）+ B→ST 382 人（ch=382）+ B→DS 141 人（ch=141），其他转移合计 2 负/4 正，故各版 OUTCOME 负/正 = B→ST 负/正 + 2/4；`PAIR` 与 work.json 的 ndcg/recall 区间逐位吻合。
- **方向/翻转**：sticky 10/20、cost 11/18、likes 13/17、work 12/17、cal 13/17；likes 相对 Sticky 负翻转 +3、正翻转 −3（由 OUTCOME 得，work.json 不存正翻转数）；work.json 与 `allocation.json` 的 locked/sticky/cost 质量字段（ndcg/recall/negative/coverage/switch/changed10）逐项相同。
- **重复测量与名单稳定性**：`REPEAT` 6 对齐全；新测量相关 t70 = .175、.087、.091，t80 = .158、.122、.091；差值区间仅 2/6 整体 >0（其余跨零）；`PRED` 新标签 Spearman cost .458、likes .510、work .480、cal .510，旧标签 .187/.228/.208/.228；与 sticky/cost/likes 的单侧换出数：cost 178/0/33、likes 181/33/0、work 177/42/26、cal 181/33/0；`CAL_REPLACE` = 0、17、17；`EQUAL True`；`DEGREE` t70=23/t80=19（报告只引 t80 19/727）；旧成本森林 REPLACE 三轮对 69/106/83 → 报告“69–106”一致。
- **likes 与 cal 同名单**：`EQUAL True`、cal 相对 likes 换出 0、三轮路径节省 reps 完全相同、work.json 的 ndcg/recall/negative/coverage/switch/changed10 全等；主测 CPU 差 4.0608766−4.0386077=0.0222689 ms → “0.02227 ms”；`DISAGREE 362 0`：与 Sticky 换路不同的 362 人 = likes 换入 181 + cal 换入 181（PRED 对 sticky 的换出数均 181），两者之间 0 分歧。
- **六轮 CROSS**：三对（sticky→likes、sticky→cal、likes→cal）各有 15 个数（路径/调度/总节省/NDCG/Recall 各 点估计+区间）与 6 个 SIX；total = path + dispatch（1e-8 内）、mean(SIX) = total、SIX 5 正 1 负（两个 sticky 对；likes-cal 4 正 2 负）；likes-cal 的 path 三段与 NDCG/Recall 六项严格为 0，仅 dispatch −0.00010626 非零；sticky→likes 路径 +0.009545、调度 +0.000751、总 +0.010296 [−0.007304, +0.027344]，cal 总 +0.010190 区间跨零；NDCG +0.000051 [−0.000339, +0.000438]、Recall −0.000328 [−0.001142, +0.000520] 与报告逐字对应。
- **采集/拟合成本**：`FIT_WORK cpu=1638.5185` 在三份日志相同（样本 CPU 相同），系数 `near=1.1667147902238808e-05`（报告 0.00001167）、`tag=0.0`；拟合毫秒仅 bench=2.0631（2.06 ms），check=1.14424、cross=1.61091 为其他批次；`COUNTS`：t70 895 人 / 片库 36,529、t80 727 人 / 片库 50,977；t80 构建 3.94963 + 计数 100.32266 = 104.27229 → 104.27 ms；全流程 = 1638.5185 + 2.0631 + (2.51962+20.52387) + (3.94963+100.32266) + SORT 合计 0.466152 = 1768.3635 ms → 1,768 ms；/1e6 = 0.0017684 ms/请求 → 0.00177；100 万次摊入 0.00177 ms 远大于交叉复核的节省下限（≤0，区间跨零）→ “不能确认回本”成立。
- **HELD / 上界**：`EMPIRICAL 382 0.02314369 200` → 额外空间 0.023144 ms（与 Sticky 名单重合 200≤382）；0.02314369 / 主测 Sticky 4.0964913 = 0.56496% → “约 0.565%”；5% 线 = 4.0964913×0.05 = 0.2048246 → “约 0.204825 ms”；`HELD` 三次留出收益 +0.006636、−0.002358、+0.002033 与报告一致；均值 = 0.00210364 ≈ +0.002104，MECHANIC：`MEAN_HELD` 三项 [mean,lo,hi] 含均值且区间 [−0.010590,+0.014683] 跨零；每轮单轮事后上界（0.0316725 / 0.0331740 / 0.0324964）≥ 该轮留出收益，满足“事后上界 ≥ 任何选人收益”的性质；`CHURN` (0,1)=96、(0,2)=114、(1,2)=115 与“三份名单两两替换 96、114、115 人”一致且均 ≤382。

## 挑战点、反例与未验证范围

1. **“上界”口径**：0.165246 ms（全部 B→ST 走 B 的上界）与 0.142102 ms（Sticky 已得）未出现在任何日志行，只能核对报告内部减法 0.165246−0.142102=0.023144 与 EMPIRICAL 的 0.02314369 一致；`headroom.py` 只打印 EMPIRICAL/HELD/CHURN/MEAN_HELD，**没有打印这两个分量**，建议下一版把 `upper+sticky`（或两个分量）也写入 headroom.log 便于审计。报告已声明该上界仅对本批固定动作样本与相加假设成立、不是对新机器/未来请求/缓存交互的整机理论保证，也与“主测点估计 0.05788 > 0.023144”的批次抖动提示一致——**不能把它写成跨机器理论上界**。
2. **HELD 区间边界**：报告写明三轮训练彼此重叠、不是三个独立时间窗，区间不含重选名单不确定性；[−0.010590,+0.014683] 跨零，均值 +0.002104 仅为点估计，不能据此说“留出选人有正收益”。测试只验证算术与“单轮上界 ≥ 留出”性质。
3. **likes 的 −1.41% [−2.42%, −0.30%]（vs Sticky）**：上界小于 0 但幅度远低于 5%，且 CROSS 分解的路径+调度总节省区间 [−0.007304, +0.027344] 跨零、6 轮 5 正 1 负；不能据主测单批点估计宣称稳定收益。likes/cal 同名单差 0.02227 ms 说明主测批次噪声量级足以改变“是否越过零”。
4. **满意度/达标不足**：报告称 likes 对 locked −5.49% 区间 [−7.42%, −3.89%] “仍不足以保证至少节省 5%”——上界 −3.89% > −5% 成立；若以“95% 上界 ≤ −5%”为强收益线，本批无一版本达标（vs locked 的 CPU 区间上界：sticky −2.47%、cost −2.68%、likes −3.89%、work −2.21%、cal −3.32%，均 > −5%）。
5. **无法从聚合日志恢复**：逐人名单与哈希桶、原始计时样本、727 人的三轮动作差值、128 人子集归属、bootstrap 重采样、partition 的独立复算、`test_work.py` 的 9 项（需 numpy）、真实 wall-clock 与并发。结论仅限 t80 离线开发窗、已知评估人群、固定名单、单机热索引；t90 与 t5 未读。
6. **报告留痕小建议（非阻断）**：① `check.log` 的 `OUTCOME` 不含 coverage（1341/1348/1344/1346/1347 仅见 work.json），下游若只读日志无法重算覆盖；② `PRED` 没有 positive 计数，正翻转差只能靠 OUTCOME；③ `headroom.log` 未打印 0.165246/0.142102 分量；④ 报告“9 项单测通过”依赖私有数据/依赖，本机只静态读了 test_work.py（4 个测试方法）。

## 给下一实验的可验证建议

- 若要继续“固定名额以外的成本大头”，先按报告建议测**共同请求准备、全库扫描、排序**的分项成本，并保持与 Sticky 同请求交错；任何共享准备优化都须先过本目录 `DEEPSEEK_SCAN.md` 的位等价测试，再单独做配对计时，不能混入“等价优化”。
- 上界公式只对同一批动作样本与相加假设成立；换机器/未来请求需重新测 727 人三轮动作差并重算上界，同时把分量（全 B 上界与 Sticky 起点）写入日志。
- likes 作为无成本标签的简单对照可以保留，但在固定 382 名额、5% 强收益线下已无正收益证据；下一轮若要投入，应先预注册“端到端 95% 上界 ≤ −5%”或明确放弃 5% 线再讨论。
