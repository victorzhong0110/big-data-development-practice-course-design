# 独立复核记录 · 固定配额分配、方向与噪声（allocation-audit）

对象：`stability/10-allocation` / `11-noise` / `12-report` @ `795eff9f22521304ad9d1a22bf8f28327a573b20`（base `927bf05c83db3d43fd2274d87f0424eddba5922c`，三次提交 `18300f9`、`ffbdb97`、`795eff9`），以及 `stability/14-overlap` @ `f29a3b677dbe02cad402e0ada99108c7992f4880` 的勘误（`direction.py` 增 `OVERLAP` 打印、`direction-check.log` 与 `ALLOCATION.md` 六处澄清）。分支 `stability/deepseek-allocation` 现基于 `f29a3b6`（变基后历史为 `8e1769f…f29a3b6` + 本次独立复核提交），只新增独立文件（`stability/independent.py`、`stability/verdicts/`、`stability/test_deepseek_allocation.py`、本文件），不改已有实验、不改 main、不开 PR、不碰 t90、无用户数据。

## 范围

- 独立运行（外接盘，Python 3，标准库）：用 `stability/independent.py`（与 `stability/deepseek-gate` @ `f809f41` 的 G1 修复版实现相同）对 `stability/evidence/allocation.json` 5 行做主线/放宽两档判定，输出 `stability/verdicts/allocation.json`；运行 `python3 stability/test_deepseek_allocation.py`（20 项，含负例、篡改测试与 14-overlap 勘误核验），全部通过。
- 静态复核：`ALLOCATION.md`、`allocation.py`、`allocation.sh`、`check_allocation.py`、`direction.py`、`frontier.py`、`measure.py`、`noise.py`、`test_allocation.py`，以及 `evidence/` 下 `allocation.json`、`allocation.log`、`allocation-time.log`、`frontier.log`、`noise.log`、`direction.log`、`measure.log` 全量条目。
- 未复跑：无私有 seed42 快照、ML32、Spark 或线上环境，`allocation.py` 等脚本依赖 numpy/scikit-learn/scipy（以及 `private-70.npz`/`private-80.npz`），未重跑训练、计时、抽样模拟或 `test_allocation.py`；只做标准库聚合复算、恒等式校验、独立判定与篡改负例。

## 判定结果（allocation.json，5 行）

主线与放宽相同：HOLD 2 / REVIEW 3 / REJECT 0，与 `allocation.log` 的 `SCREEN` 行逐项一致。

- locked：HOLD（`unchanged`，无切换）。risk：HOLD（无正收益证据；CPU 上界 −0.51% 未达 −5%，NDCG 下限 < 0）。
- sticky、cost、joint：REVIEW，两档唯一理由均为 `ndcg` 下限 > 0（sticky 0.00014821、cost 0.00031893、joint 0.00010015）；无 CPU 或 Recall 正收益，未触发任何质量/保护线。
- 此判定只是相对 `locked` 的筛查，不回答"是否优于 Sticky"；见下文相对 Sticky 的区间。

## 聚合恒等式复核（全部通过）

- **等人数与结构**：5 行 `users=6542`、`base_coverage=1341`、`empty/base_empty=9`。四个更新版均为 `switch=524`、`changed10=523`；`MOVE` 组成固定为 `ST→ALS40` 1 人（ch=0）+ `B→ST` 382 人（ch=382）+ `B→DS` 141 人（ch=141），合计 524/523、142 次其他换路；`B→DS` 恒为 2 负/4 正，故各方案 `OUTCOME` 负/正 = SELECT 负/正 + 2/4。三组人数 `[292, 464, 5786]`，加权差值与 `OUTCOME−locked` 一致；`OUTCOME−PAIR`、`GROUP`/`MOVE` 贡献、`PAIR` 区间全部自洽。
- **等人数选择（SELECT/REPS/VERSUS_STICKY）**：四方案各选 382 人，与 Sticky 重合数分别为 sticky 382（自身）、risk 205、cost 204、joint 200。SELECT 与 `MOVE B→ST` 的 382/6542 贡献一致（负/正翻转数完全相等），`REPS` 三轮均值等于 SELECT save，`VERSUS_STICKY` 五项均值等于 SELECT 与 Sticky 之差、区间均含均值。具体：sticky NDCG 0.00040562、Recall −0.00012329、8 负/16 正、save 0.18134007；risk 0.00017745 / −0.00003582 / 8 / 8 / 0.17878904；cost 0.00055658 / −0.00049877 / 9 / 14 / 0.18316592；joint 0.00030787 / −0.00032669 / 7 / 7 / 0.17721478。
- **随机期望与负翻转范围（纯标准库精确超几何）**：`M=727, N=20, K=382`，用 `math.comb` + `fractions.Fraction` 独立算得期望负翻转 `7640/727 = 10.5089408528`，2.5%/97.5% 分位 `ppf=6/15`；正翻转期望 `26×382/727 = 13.66162311`；与 `EXPECTED 382 ... 10.50894085 13.66162311 ... 6.0 15.0` 一致。四方案负翻转 8/8/9/7 全部落在 [6,15]；`EXPECTED` 其余三项等于 `POINT 727` 总量 × 382/727。
- **配额敏感性（frontier）**：5 档 `[182,364,382,545,727]` 齐全；每档 `random` 等于 727 总量 × n/727，各族 neg/pos 随 n 单调不减；727 时五规则完全相同（20 负/26 正，0.00058639 / −0.00065941 / 0.32615907）；382 时四规则与 SELECT 完全一致。risk 在 182 人为 3 负/5 正（Sticky 5/4：少 2 负、多 1 正），到 382 人为 8 负/8 正（Sticky 8/16：损失相同、少 8 新增）；545 时 joint 12 负/18 正（净 +6）对 Sticky 15 负/19 正（净 +4）。
- **噪声（noise）**：`AUC loss 20 0.604314`、`gain 26 0.609048`、`flip 46 0.610531`、`old_hit 405 0.475493`；`loss+gain=flip=46`，`CONDITIONAL 405 0.618571` 与 `old_hit` 支持数一致。`FIT cost median`（rho 0.187488、save 0.18316592、9 负/14 正）与 SELECT cost 完全一致，`FIT joint median`（0.137294、0.17721478、7/7）与 SELECT joint 完全一致；`MODEL` 的 20/26/0.604314/0.187488/0.083903 与 AUC、FIT、CORR 对应。`REPLACE` 每规则六对、共 12 条齐全（三轮之间 cost 69/106/83、joint 70/68/56；含 median 对 cost 76/42/65、joint 60/46/41）；`CORR` t70 为 0.030713–0.112067、t80 为 −0.031509–0.103558。
- **方向（direction）**：`SUPPORT 22 42`（22 与全部五份日志的 `TRAIN 895 22` 一致）；`FLIP_DIRECTION_AUC 0.573077 0.484615`（后者 < 0.5）。`DIR 382` 为 8 负/12 正；`DIFF` 前三块等于 `DIR 382 − Sticky SELECT`：loss 0.0 [−6.025, +7.0]、gain −4.0 [−11.0, +3.0]、NDCG −0.00023381 [−0.00065337, +0.00015397]、Recall +0.000048 [−0.00049375, +0.00067098]（NDCG 与 Recall 区间均跨零）；`DIR 727` 等于全组总量。方向模型未写入 `allocation.json`，也未进 `SCREEN`。
- **计时与测量（allocation-time / measure）**：5 行 `TIME` 均为窗 80、6542 人、reps=1，合计 32,710 次主请求（报告"6,542 人各跑 5 版"）。locked 4.2322357 ms、p95 8.6184434；sticky 4.0726005（−3.77189% [−4.97822, −2.51972]）；risk −2.26896% [−3.85448, −0.50555]；cost −2.25022% [−3.98033, −0.46237]；joint −3.28945% [−4.65071, −1.97175]。p95 比 sticky 0.97268、risk 0.99484、cost 1.00226、joint 1.00355，均 ≤1.05。`measure.log`：t70 895 人、t80 727 人，各两路径三遍（5370 / 4362 次）；t70 六均值求和 ×895 = 16080.842 ms，与 `LABEL_CPU_MS 16080.8425` 一致（差 <0.001 ms）。报告主表的 NDCG/Recall/覆盖/翻转/CPU/墙钟/判定逐项与日志舍入一致。
- **回本口径**：`VERSUS_STICKY cost` 的 save 差 +0.00182586 ms/全窗请求，区间 [−0.02702078, +0.0255919] 跨零；`16080.8425 / 0.00182586 = 8,807,270` 次 ≈ 881 万次；每 100 万次请求需 ≥0.01608 ms/请求，点估计 0.001826 低约 8.8 倍。主测端到端 cost 比 sticky 多 0.0644007 ms（+1.58%）、joint 多 0.020418 ms（+0.50%）。`106/382 = 27.75%`。**"相对 Sticky 暂无正向回本证据"核算成立。**

## 两个挑战点的反例与建议

1. **"风险模型可能同时避开正负翻转"——方向正确，但只是点估计提示。**
   - 支持证据（均复算成立）：预测正翻转 AUC 0.609 不低于预测负翻转 0.604（旧命中 0.475）；46 个翻转样本上用低风险预测新增命中 AUC 0.485 < 0.5；182 配额 risk 少 2 负但多 1 正；382 配额 risk 损失与 Sticky 相同（8 负）却少 8 个新增（8 正 vs 16 正）；方向模型 382 选人 8 负/12 正，相对 Sticky 的 NDCG 差 −0.000234，区间 [−0.000653, +0.000154] 跨零。
   - 反例/限制：AUC 支持只有 20/26/46（t70 方向支持 22/42），全部无区间或置换检验；方向模型选出的 382 集合与 Sticky 的 382 集合不同（重叠未记录），报告第 41 行 **"Sticky 在该组为 8 负、16 正"** 的"该组"指代错误——16 正来自 Sticky 自己选出的 382 人，不是方向模型的 382 人。建议改为"Sticky 自己选出的 382 人为 8 负、16 正"，并补报方向选人与 Sticky 的重叠数；如有条件，对 AUC 与 DIFF 补 bootstrap 区间/置换检验。
   - 在现有证据下最稳妥的表述是："风险分数不特异于损失（gain AUC 与 loss 接近，翻转子集方向 AUC<0.5），提示它同时捕捉了变化机会；小样本区间未算，不能升级为显著结论。"

2. **"稳定工作量信号替代逐请求计时作为训练输入"——建议按预注册条件检验，否则先停。**
   - 现有支持：t70 三轮计时两两 Spearman 仅 0.031–0.112，t80 仅 −0.032–0.104；同训练用户、同种子，仅更换一轮计时标签，cost 需替换 69–106/382 名额（含 median 参照为 42–76），joint 56–70（含 median 41–60）；预测节省与实测节省 Spearman 仅 0.187；成本回本期在当前标签下遥不可及。
   - 可验证反例/验收线（写进下一任务合同再用同一套 382/727/6542 口径测）：
     1. 信号只用**采集时可见且与请求计时无关**的历史工作量特征定义，禁止用同一请求的实测 CPU 回灌；
     2. 在 t70 内做重复测量或人类不可见的分窗验证稳定性：至少报告信号与实测 CPU 的 Spearman 及其区间，要求显著优于当前计时标签的 0.031–0.112 且不靠单次划分；
     3. 用同一随机种子/tie 规则在 t70 训练、t80 样本外检验：报告 top-382 集合对现有 cost 的替换数，要求稳定低于 41–106 区间；风险/质量筛查沿用 `independent.py` 两档；
     4. 回本验收线：在端到端主测（含调度、名单查询、模型推理、采集摊销）相对 Sticky 的 CPU 差 95% 上界 ≤ −5%，或点估计额外节省 ≥ 0.01608 ms/请求（1M 次请求回收 16.08 s 采集成本）；当前点估计 0.001826 ms、区间跨零、端到端反而慢 0.064 ms，三条均未过；达不到就停止该方向并记为负结果。
     5. 若进入下一轮，报告需给出种子的稳定性与区间；本轮 46 个翻转样本、20/26 个 AUC 支持与三组相关均不足以支撑更大投入。

## 发现的报告/留痕问题（非阻断，已于 14-overlap 修正，见下文补充复核）

1. `ALLOCATION.md:41` 的"Sticky 在该组为 8 负、16 正"：Sticky 的 8/16 是 SELECT sticky（Sticky 自己按哈希选出的 382 人），不是方向模型的 382 人；`DIFF` 是两个不同 382 集合之差，方向选人与 Sticky 的 overlap 未记录。建议改写并补 overlap。
2. `ALLOCATION.md:45` 的"cost 两两比较需要替换 69–106 个名额，joint 为 56–70 个"仅覆盖 rep1/2/3 三轮之间；若把 median 作参照，cost 为 42–76、joint 为 41–60。建议写明"三轮之间"或同时列出 median 比较。
3. `ALLOCATION.md:45` 的"森林拟合合计约 160 ms 和一次批量名单构建约 67 ms"取自 `allocation-time.log`（TRAIN 159.5973、BATCH_MS 66.544）；同一分支其余日志为 TRAIN 155.61–197.59 ms、BATCH 53.23–75.06 ms（allocation.log 191.7915/75.0591、frontier 197.5909/66.7461、noise 166.1406/66.1161、direction 155.6125/53.2303）。建议注明批次来源或写波动范围；这些是各脚本独立启动（ALLOC 73.9–111.3 ms），不能当作同一次运行精确相减。
4. AUC、方向/前沿、端到端差值均只报点估计：loss/gain/flip 支持仅 20/26/46，方向训练支持 22/42；cost−sticky 端到端 +0.0644 ms、joint−sticky +0.0204 ms 没给差值区间（只有各自对 locked 的比值区间）。建议补区间或明确写"未计算区间/仅为点估计"。
5. "约 881 万次请求"只除以局部路径节省 0.001826 ms/请求，未计森林拟合+批量构建（159.6+66.5=226.1 ms，折合约 12.4 万次请求，虽量级小）及推理调度开销；端到端主测反而多用 0.064 ms。报告已声明"仅补回采集费用/假设情景"，建议保留该限制并补上合计口径，避免被当作完整回本周期。
6. 小格式：`allocation.log` 的 `SCREEN` 行不带窗口（`SCREEN sticky ...`），与 `fraction.log` 的 `SCREEN 80 sticky ...` 不一致；本复核按实际格式解析，下游统一解析时需注意。

## 对 14-overlap 勘误的复核（补充）

`f29a3b6` 对上文六处问题的处理逐项核对：

1. **Sticky 指代（原 ①）**：改为“Sticky 在自己选的 382 人中为 8 负、16 正”，并补“两份名单[重合 203 人](evidence/direction-check.log)”。`direction.py` 仅在 `DIR` 满 382 的分支新增一行 `print("OVERLAP", …)`（`mask & base` 计数），`direction-check.log` 的 `DIR 382 8/12`、`DIFF` 12 项、`SUPPORT 22 42`、`FLIP_DIRECTION_AUC 0.573077 0.484615` 与 `direction.log` 逐项相同，仅计时字段（ALLOC/EXTRA/TRAIN/BATCH_MS）属另一批次。`OVERLAP 203` 满足 `0 ≤ 203 ≤ 382`，且两名单同属 727 人候选，并集 `2×382−203 = 561 ≤ 727`。测试新增 `validate_direction_check` 与 `OVERLAP` 越界/并集超界/与 `direction.log` 不一致三个篡改负例。
2. **REPLACE 范围（原 ②）**：补“若与三轮中位数训练的名单比较，cost 换出 42–76 人、joint 换出 41–60 人”，与 `noise.log` 六条 median 对比一致（已由 `test_noise_invariants` 断言）。
3. **160/67 ms 来源（原 ③）**：改为“主计时批次另有森林拟合合计约 160 ms 和一次批量名单构建约 67 ms（其他诊断批次另计）”，与 `allocation-time.log` 的 `TRAIN 159.5973`、`BATCH_MS 66.544` 一致（四舍五入 160/67）。
4. **无区间（原 ④）**：方向句补“翻转 AUC 只报点估计，未估计其区间”；回本段补“旧全窗计时未保留对 Sticky 的逐人差值区间，不能做显著性推断”。
5. **回本合计口径（原 ⑤）**：补“若在假设情景中另计主测约 226 ms 的建模和批量开销，按同一局部点估计还需要约 12.4 万次请求”。核算：`159.5973+66.544 = 226.1413 ms`，`226.1413 / 0.00182586 = 123,856` 次 ≈ 12.4 万次。
6. **SCREEN 行（原 ⑥）**：补“旧 SCREEN 行省略了唯一的 t80 窗口编号”。

勘误只改 `ALLOCATION.md`、`direction.py`、新增 `direction-check.log`；`allocation.json`、`allocation.log`、`allocation-time.log`、`frontier.log`、`noise.log`、`direction.log`、`measure.log` 未变，原 19 项断言仍全部成立。`13-work-plan` 的 `WORK-PLAN.md` 是下一实验设计，不在本次固定配额契约内，未作判定。

## 无法复核之处

- 逐用户结果、hash 分桶、名单内容、森林拟合/预测、20×100 次 bootstrap 抽样、原始计时样本（主测 6542×5、t70/t80 两路径 895×2×3 与 727×2×3）、`random` 的抽样分布（日志里是精确期望与超几何分位，不是实际随机抽取）均无法从公开聚合日志重放。
- 方向选人 382 集合与 Sticky 的重叠数现由 `direction-check.log` 记录为 203（该重算是唯一来源，仍无法从聚合日志重建两份名单）；方向模型各配额也没有完整服务成本；AUC 支持子集（405 人、46 人）与 t70 支持 22/42 只能在日志中读到计数，无法重建个体归属。
- 计时不可重放；5 个实验脚本独立运行，不同批次（TRAIN/BATCH/ALLOC 时间不同）不能精确相减；报告引用的 160/67 ms 只对应 allocation-time.log。
- 结论只适用开发窗 t80 的离线条件（已知评估资格、冻结策略、固定名单）；报告已声明不能外推到未定义用户集合的在线服务、新请求/变组、并发/网络/漂移、t90/P5，也不能外推为底层 ALS 的重训周期。
- `test_allocation.py` 的 2 项单测与 Ruff/bash 检查未在本机执行（缺 numpy/scipy 与私有快照）；静态阅读 `score_order`：risk 取预测风险最低、cost 取预测节省最高、joint 取 `rank(cost)−rank(risk)` 最高、相同分数按 `bucket(u,42)` 升序，边界 `n` 非法抛 `ValueError`，与报告描述一致。
