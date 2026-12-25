# 06 工作量证明与研究证据索引

[返回项目](../README.md) · 2026-12-22

## 一、按成果核查

| 工作 | 证据 | 可复核内容 |
| --- | --- | --- |
| 文献比较 | [12 条文献札记](01-review.md) | 方法、适用条件、阅读位置与工程取舍 |
| 数据审查 | [数据契约](02-data.md) | 四个真实数据来源、字段、校验、时间窗口 |
| 评价定义 | [指标字典](03-metrics.md) | 手算样例、缺失处理、成本口径与统计方法 |
| 实验设计 | [复现协议](04-experiments.md) | 组件对照、同榜校验、工作负载和验收方法 |
| 源码与选型 | [架构决策](05-architecture.md) | 分块内积、三个部署方案和交互展示 |
| 版本追踪 | [仓库提交记录](https://github.com/victorzhong0110/big-data-development-practice-course-design/commits/main/) | 对应日期、差异和决策演变 |

## 二、如何复核检索过程

检索范围覆盖 arXiv 标题摘要与全文片段、出版方页面、作者公开 PDF、ACL Anthology、GitHub 仓库、GroupLens 和数据集项目站。下表是可复用的检索词与筛选路径。保留影响设计的资料，不将重复镜像和无关搜索结果累计成阅读量。

| 问题 | 代表检索词 | 证据与调整 |
| --- | --- | --- |
| 多路通道能否按用户分配 | multi-channel fusion retrieval personalized quota；channel routing recall | P07、P08。比较固定配额与个性化融合 |
| 实测资源和预算是否已被考虑 | computation allocation recommender cascade；GreenFlow；RL-MPCA | P03–P06。加入同预算对照，拆训练与推理账 |
| 重叠、增益和成本是否已有联合方案 | channel overlap marginal contribution；budgeted maximum coverage；source selection coverage overlap response time | 推荐领域词汇检索后扩至数据集成，P01、P02 提供选源方法参照 |
| 如何区分局部收益和最终收益 | component interactions two-stage recommender；selective ranking cached outputs | P09、P10。增加同榜单不同执行路径实验 |
| 多样性是否能直接由历史决定 | personalized re-ranking entropy diversity | P11。历史熵降为待验证特征 |
| 真实负例与曝光从何而来 | movie impressions；RecFlow full flow；KuaiRand random exposure | P12、02。显式低分、未评分、未曝光分别处理 |

**阅读深度。** P01、P03、P06、P08、P09、P12 主要依据摘要或出版页，P12 另核对数据目录。P02、P04、P05、P07、P10、P11 查看片段、方法页或表格，具体位置见 01。未进行全文逐篇复现。预印本后续可能修订，仓库默认分支可能变化。

## 三、可现场复核的四条证据链

1. **验证查重结论。** 打开 [WebDB 2004 原文](https://rakaposhi.eas.asu.edu/thomas-multi-obj.pdf)，搜索 Greedy Select、residual coverages、Table 1，对照按单路覆盖与按剩余覆盖选源。重点看引入响应时间后为什么可能改变选源顺序。
2. **验证计算量推导。** 打开 [MovieLens 32M 说明](https://files.grouplens.org/datasets/movielens/ml-32m-README.html) 的 Summary，手算 200,948 × 87,585。再核对 [Spark ALS.scala](https://github.com/apache/spark/blob/v3.5.7/mllib/src/main/scala/org/apache/spark/ml/recommendation/ALS.scala#L470-L493) 的分块、交叉与矩阵向量乘。核对版本 v3.5.7，读取范围 395–515 行，文件 blob 为 d5a7d58480bba766a06cedd8f721eafb202dbcd4。实际训练因子数须另测。
3. **验证回放局限。** 打开 [Agent-R 表 10](https://arxiv.org/html/2612.01134v1)，查看其缓存回放的说明，再检查输出过滤与实际跳过通道是否产生相同列表。后半项是计划中的实证检查。
4. **验证指标与反例。** 按 03 手算理想折损累计增益，再按 03 的摊销公式检查固定开销何时抵平。它们是设计检查，均非真实运行。

## 四、专项选型核查记录

| 问题 | 核对位置 | 对设计的影响 |
| --- | --- | --- |
| Spark 3.5 与 4 的依赖能否互换 | [3.5.10 POM](https://github.com/apache/spark/blob/v3.5.10/pom.xml#L80-L320) 与 [4.3.0 POM](https://github.com/apache/spark/blob/v4.3.0/pom.xml#L80-L320) 的 scala.version、scala.binary.version、hadoop.version | [07](07-stack.md) 按部署环境给两套组合，服务与批作业独立打包 |
| ALS 计算路径是否改动 | [3.5.10](https://github.com/apache/spark/blob/v3.5.10/mllib/src/main/scala/org/apache/spark/ml/recommendation/ALS.scala#L470-L493) 与 [4.3.0](https://github.com/apache/spark/blob/v4.3.0/mllib/src/main/scala/org/apache/spark/ml/recommendation/ALS.scala#L468-L493) 分块、crossJoin 与 sgemv；已核对两版 300–660 行内相关调用 | 两版均保留分块内积路径。[08](08-recommendation.md) 的补取成本需实际计入 |
| 向量查询是否保持排序 | [pgvector 操作符](https://github.com/pgvector/pgvector) 与 [JVM HNSW](https://github.com/jelmerk/hnswlib) 距离列表 | [09](09-serving.md) 用二维反例验收，检索误差与推荐质量分开测 |
| 候选存储能否省略 | [10](10-cost-validation.md) 按用户数、候选深度和字段宽度推导 | 区分只存 100、存 500 和完整原始通道，逐项说明可交互范围 |

核对时点为 2026-12-22。GitHub 源码取发布标签，其他项目 README 与官方站点可能更新。版本与容量仍须通过目标环境的构建、载入和基准测试确认。

## 五、单机实施准备

2026-12-22 只读核对 M4 主机的操作系统、CPU、内存、卷余量、JDK 和开发工具，详见 [11 实机基线](11-m4-roadmap.md)。[12 开发任务](12-development-tasks.md) 对应 04 的 E0–E6，验收后按任务 ID 关联运行证据。[13 部署边界](13-portability.md) 区分本机可检查项与后续多机实测项。计划和任务卡不计作运行结果。

## 六、后续留痕规则

关键判断变化、完成实验或排查异常时记录依据。已有提交、论文札记或运行清单直接链接。

| 日期 / 版本 | 待验证问题 | 输入版本 | 方法与选择依据 | 证据定位 | 结果及下一步 |
| --- | --- | --- | --- | --- | --- |
| 2026-12-24 | ItemCF 为何领先 | 32M 全历史 t50/t80 | 固定用户与预算、目标及特征对照、首评审计 | [全量复核](runs/P3-full.md) | 6,542 人，原精排落后 0.02864，保留 ItemCF 参照 |
| 2026-12-24 | 用户级配额与排序能否跨期迁移 | 32M t50/60/70/80 | [文献及实现](14-routing.md)、打乱对照、重排损失预算 | [双窗验证](runs/P3-routing.md) | 短历史分支值得确认，保留正式测试窗 |
| 2026-12-25 | 短历史能否代表新用户、新通道如何公平比较 | 32M 与 latest 官方说明、Spark 与 RecBole | [样本限制、容量推算和实验约定](15-recall.md) | 资料核查完成，训练见下一行 |
| 2026-12-25 | 强单路与用户分配如何取舍 | 32M 全历史、latest 敏感性 | [复现脚本](../research/README.md)、[聚合证据](runs/P3-channels.txt) | [双窗比较](runs/P3-channels.md)，保留正式测试窗 |
| 2026-12-25 | 多路名次、扩池与用户分配的增益 | 32M 全历史 t50–t80 | [事前约定](../research/protocol.md)、[聚合输出](runs/P3-controls.txt) | [精排与覆盖](runs/P3-controls.md)，两窗三种子，保留正式测试窗 |
| 2026-12-25 | P4 第二轮默认 C，保留 A/B | 双窗统计、t80 个人榜 | [构建](../studio2/run.sh)、[浏览器验证](runs/P4-round2.txt) | [离线体验与边界](runs/P4-round2.md) |

阶段实测见 [P0 运行时](runs/P0.md)、[P1 数据与评价](runs/P1.md)、[P2 离线榜单](runs/P2.md)。新增 [P3 抽样诊断与观众变化](runs/P3-study.md)、[P3 排序与重排](runs/P3.md)、[P4 交互验收](runs/P4.md)。正式资源对照和多机实测尚未执行。


附记：[已有的同名额旁路检查](runs/P3-seats.txt)使用 [seat_budget.py](../research/seat_budget.py)，对 10、6、7 三种保留位数固定各自人数，按精排分的折损重新分配。仅控制名额，不代表节约计算。BUDGET 依次为窗口、种子、改变人数、C 和旁路的 NDCG、旁路覆盖、相对 C 和随机配比期望的配对差及区间。六次相对 C 的区间均跨零，未纳入 P4。

## 条件检索与真实请求成本 · 2026-12-25

[方法及消融](runs/P3-adaptive.md) · [论文和实现比较](../adaptive/PROTOCOL.md) · [逐窗聚合日志](runs/P3-adaptive.txt) · [复现命令](../adaptive/run.sh) · [边界测试](../adaptive/test_paths.py)。全量双开发窗评估，计时独立抽样。另附同名额历史分层、种子敏感性与补尾失败结果。

## 动态通道职责与名额 · 2026-12-26

[探索起点、进展和停止理由](runs/P3-roles.md) · [阅读笔记](../roles/README.md) · [三种子摘录](../roles/first.tsv) · [复测质量与 CPU](runs/P3-roles-metrics.md) · [聚合证据](runs/P3-roles.txt) · [测试](../roles/test_roles.py)。计时对照已修正无效项选前百的额外开销，旧实验的成本节省比例不可直接用于优化后的实现。
