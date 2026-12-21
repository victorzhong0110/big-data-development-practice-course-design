# 06 工作量证明与研究证据索引

[返回项目](../README.md) · 2026-12-22 · 本阶段交付范围为调研与设计

本页供教师抽查。研究资料由 AI 辅助检索和整理，课程目标与选题取舍来自项目讨论。下列证据能说明完成了哪些分析，不能证明特定人员投入的小时数。未把摘要阅读计作全文精读，未把拟议实验计作已完成实验。

## 一、成果与提交对应

| 工作 | 证据 | 实际产出 |
| --- | --- | --- |
| 研究任务分解 | [e8411eb](https://github.com/victorzhong0110/big-data-development-practice-course-design/commit/e8411ebcec0b169718ad6ec463cff3bbb314bfb7) | 明确课程约束、待证问题和评审路径 |
| 前人研究对照 | [b14b00e](https://github.com/victorzhong0110/big-data-development-practice-course-design/commit/b14b00e3b2c296589b0a82231e2c04487b7ac1bd) | [12 条文献札记](01-review.md)，含跨领域直接先例、反例和设计改变 |
| 数据可用性审查 | [69835a8](https://github.com/victorzhong0110/big-data-development-practice-course-design/commit/69835a8fbdb6f9a01e57a64268ed18c463d8a9d1) | [4 个真实数据来源](02-data.md)，主集字段、文件校验与五个时间窗口 |
| 评价定义 | [6147feb](https://github.com/victorzhong0110/big-data-development-practice-course-design/commit/6147feb7b299ba62dcaf59d1bf0bee23175d0ad3) | [指标字典](03-metrics.md)，手算样例、缺失处理、成本账本及判定门槛 |
| 研究设计 | [35cb17c](https://github.com/victorzhong0110/big-data-development-practice-course-design/commit/35cb17c5c5c3539ba7228a0691b9a282ae881173) | [实验协议](04-experiments.md)，七组合、分组反例、B0–B7 与 X、停止条件 |
| 源码和架构分析 | [0156127](https://github.com/victorzhong0110/big-data-development-practice-course-design/commit/01561272d3b185ab6b9232bb7444b9955089767d) | [4 项架构决策](05-architecture.md)，开源取舍、可视化验收和追踪字段 |

## 二、如何复核检索过程

检索范围覆盖 arXiv 标题摘要与全文片段、出版方页面、作者公开 PDF、ACL Anthology、GitHub 仓库、GroupLens 和数据集项目站。下表是可复用的检索词与筛选路径。保留影响设计的资料，不将重复镜像和无关搜索结果累计成阅读量。

| 问题 | 代表检索词 | 证据与调整 |
| --- | --- | --- |
| 多路通道能否按用户分配 | multi-channel fusion retrieval personalized quota；channel routing recall | P07、P08。撤回将个性化通道权重作为首创的说法 |
| 实测资源和预算是否已被考虑 | computation allocation recommender cascade；GreenFlow；RL-MPCA | P03–P06。加入同预算对照，拆训练与推理账 |
| 重叠、增益和成本是否已有联合方案 | channel overlap marginal contribution；budgeted maximum coverage；source selection coverage overlap response time | 推荐领域词汇检索后扩至数据集成，P01、P02 改变了创新结论 |
| 如何区分局部收益和最终收益 | component interactions two-stage recommender；selective ranking cached outputs | P09、P10。增加同榜单不同执行路径实验 |
| 多样性是否能直接由历史决定 | personalized re-ranking entropy diversity | P11。历史熵降为待验证特征 |
| 真实负例与曝光从何而来 | movie impressions；RecFlow full flow；KuaiRand random exposure | P12、02。显式低分、未评分、未曝光分别处理 |

**阅读深度。** P01、P03、P06、P08、P09、P12 主要依据摘要或出版页，P12 另核对数据目录。P02、P04、P05、P07、P10、P11 查看片段、方法页或表格，具体位置见 01。未进行全文逐篇复现。预印本后续可能修订，仓库默认分支可能变化。当前检索不能排除存在更接近的实现或未公开工业实践。

## 三、可现场复核的四条证据链

1. **验证查重结论。** 打开 [WebDB 2004 原文](https://rakaposhi.eas.asu.edu/thomas-multi-obj.pdf)，搜索 Greedy Select、residual coverages、Table 1，对照 B4 和 B5。重点看引入响应时间后为什么可能改变选源顺序。
2. **验证计算量推导。** 打开 [MovieLens 32M 说明](https://files.grouplens.org/datasets/movielens/ml-32m-README.html) 的 Summary，手算 200,948 × 87,585。再核对 [Spark ALS.scala](https://github.com/apache/spark/blob/v3.5.7/mllib/src/main/scala/org/apache/spark/ml/recommendation/ALS.scala#L470-L493) 的分块、交叉与矩阵向量乘。核对版本 v3.5.7，读取范围 395–515 行，文件 blob 为 d5a7d58480bba766a06cedd8f721eafb202dbcd4。实际训练因子数须另测。
3. **验证回放局限。** 打开 [Agent-R 表 10](https://arxiv.org/html/2612.01134v1)，查看其缓存回放的说明，再检查 B7 和 X 是否以相同决策产生相同输出。后半项是计划中的实证检查。
4. **验证指标与反例。** 按 03 手算理想折损累计增益，再按 04 两桶算例重算共享启动成本。它们是设计检查，均非真实运行。

## 四、后续留痕规则

每次发生关键判断变化、完成实验或排查异常时留一条简短记录。已有 Git 提交、论文札记或运行清单能说明的内容直接链接。无需逐日填表，无需估算人工时长。

| 日期 / 责任人 | 待验证问题 | 输入版本 | 方法与选择依据 | 证据定位 | 结果及下一步 |
| --- | --- | --- | --- | --- | --- |
| 后续按实际发生填写 | — | — | — | — | — |

当前没有数据下载验收、集群部署、训练、在线流量、压测、用户实验或算法优于基线的证据。将来若结论为负，仍应保留失败配置、原始记录与采用简单方法的原因。
