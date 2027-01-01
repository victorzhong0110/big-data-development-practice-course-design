# 基于 Spark MLlib 的电影推荐

**统一推荐引擎**　[使用与验收](docs/convergence/ENGINE.md) · [M4 实测](docs/convergence/MAC.md) · [研究取舍](docs/convergence/DECISIONS.md) · [81 条分支清单](docs/convergence/BRANCHES.md)

运行 `python movielab.py --help`。本集成分支提供存档回放、模型推理、输入检查、逐人对照和配对计时。保留以下 P4 演示和旧服务。

数据科学与大数据技术课程设计 · M4 单机复现 · P4 交互验收版

目标是交付可运行、可解释、能复测的电影推荐系统。Scala 与 Spark 完成文本 ETL、HDFS 存取和 MLlib ALS 训练。系统提供多路召回、排序、多目标重排和交互式展示。以相同数据、机器和工作负载比较成熟方案，记录每种配置适合的条件。

**第二轮体验**　[映单离线版与验收路径](docs/runs/P4-round2.md) · 6,542 名有效观众，默认 C 分组补位，A 固定融合，B 学习精排。使用 [构建入口](studio2/run.sh) 生成可直接打开的 HTML。

**第一轮本机入口**　[映单 · 推荐实验室](http://127.0.0.1:18766/)　·　[启动与验收步骤](docs/runs/P4.md)

先用同一位用户切换 A、B、C，再尝试「新片上架」。历史验证快照和上架目录相互隔离。页面只在运行服务的 Mac 打开。

## 实施顺序

1. 复现原生 ALS 与热门榜，校验数据、推荐和评估链路。
2. 组装 ALS、ItemCF、类型召回，比较融合、排序与重排方法。在同一套模型上分别测试离线出榜、离线候选加在线排序、在线向量检索。
3. 根据实测的质量、刷新速度、尾延迟、训练及维护成本选型。若成熟方案已经满足要求，直接交付。遇到具体瓶颈，再做针对性实验。

**部署与复现环境**　P4 第一轮展示在 Apple M4 MacBook Pro（10 核、24 GiB）运行。新增离线训练在 Linux CPU 环境完成，见[全历史召回与动态融合](docs/runs/P3-channels.md)。已完成 [P0 环境验证](docs/runs/P0.md)、[P1 全量入库与 S1 时间快照](docs/runs/P1.md) 和 [P2 首版双榜与启动说明](docs/runs/P2.md)。后续完成 [P3 三路推荐](docs/runs/P3.md)、[抽样与观众变化对照](docs/runs/P3-study.md) 和 [P4 交互实现](docs/runs/P4.md)，等待实机体验意见。第一轮展示使用约 1% 用户的验证快照，第二轮展示基于全量历史，正式测试集未结算。后续任务见 [开发清单](docs/12-development-tasks.md)。

三个验收节点为 P2 停止 Spark 后仍能查榜、P4 现场修改评分并解释推荐变化、P6 重启演示与回滚。

## 阅读路径

| 文档 | 回答的问题 |
| --- | --- |
| [01 文献综述](docs/01-review.md) | 已有方法适用于哪些条件？ |
| [02 数据集与数据契约](docs/02-data.md) | 能用哪些标签，怎样防止泄漏？ |
| [03 评价体系](docs/03-metrics.md) | 如何分别度量质量、运行、训练、维护与扩展性？ |
| [04 复现实验](docs/04-experiments.md) | 怎样组装、对照、选择和验收？ |
| [05 架构选型](docs/05-architecture.md) | 推荐结果何时生成，哪些组件值得引入？ |
| [06 工作量与证据索引](docs/06-evidence.md) | 如何核查文献、源码、取舍和后续运行记录？ |
| [07 技术选型与数据平台](docs/07-stack.md) | 自建和学校集群各用哪套版本，如何选择数据组件？ |
| [08 推荐算法选型](docs/08-recommendation.md) | 各阶段如何复现、替换和诊断？ |
| [09 在线服务与可视化](docs/09-serving.md) | 哪些服务必需，怎样一致发布、解释与回滚？ |
| [10 容量、成本与验收](docs/10-cost-validation.md) | 如何估算资源、比较负载并作最终选择？ |
| [11 M4 复现计划](docs/11-m4-roadmap.md) | 实机预算、数据升档条件和七阶段里程碑 |
| [12 开发任务](docs/12-development-tasks.md) | 32 张任务卡、前置依赖和验收证据 |
| [13 部署与迁移](docs/13-portability.md) | 本机部署边界与后续多机接管流程 |
| [14 动态召回和排序](docs/14-routing.md) | [全量双窗实验](docs/runs/P3-routing.md)如何区分配额、排序与用户分配的收益？ |
| [15 召回互补性与电影元数据](docs/15-recall.md) | 新通道能否在同一预算内补足 ItemCF？哪些语言和发行字段能用于回放？ |
| [P3 全历史模型对照](docs/runs/P3-channels.md) | [运行入口](research/README.md)与[聚合证据](docs/runs/P3-channels.txt)，比较 ALS、时间权重、EASE、融合与个人路由 |
| [P3 融合与精排消融](docs/runs/P3-controls.md) | 22 种动作、四路候选池、LambdaMART 与目录覆盖的[配对记录](docs/runs/P3-controls.txt) |
| [P3 条件检索与局部补分](docs/runs/P3-adaptive.md) | [论文札记](adaptive/PROTOCOL.md)、[复现入口](adaptive/run.sh)与[质量及成本证据](docs/runs/P3-adaptive.txt)，比较按人扩池、局部打分与单路补尾 |
| [P3 动态分工、补尾与计算成本](docs/runs/P3-roles.md) | [24 种执行计划](roles/README.md)、[独立复测表](docs/runs/P3-roles-metrics.md)和[复现脚本](roles/primary.sh) |
