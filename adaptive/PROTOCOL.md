# 条件检索 · 研究依据与实施约定

2026-12-25。沿用 P3 的 MovieLens 32M 全时序历史、t50 学习排序、t60 学习决策、t70 / t80 开发验证。保留 t90 正式测试，P4 默认 C 不变。本轮对照是四路精排 B，识别召回路径差异，避免引入 C 的补位影响。

## 阅读记录和迁移限制

| 材料 | 能迁移的做法 | 本项目的限制 |
|---|---|---|
| [Huang 等，WWW 2025](https://arxiv.org/abs/2410.16080) · [代码](https://github.com/jessicahuang0163/multi-channel-fusion) | 把渠道权重和个性化分配作为可优化对象，比较固定基线与按人分配 | 候选名额变化不自动节省检索计算。必须在召回前决定是否执行 |
| [DCAF](https://arxiv.org/abs/2006.09684) | 以请求价值和预算做背包分配，比较单位资源边际收益 | 淘宝广告的业务收益、负载及节省比例不能迁移。这里用逐人排序增益，报告真实 CPU |
| [GreenFlow](https://arxiv.org/abs/2312.16176) | 阶段选择模型和候选深度，质量与资源限制一起考虑 | 只度量本机 CPU、时间与工作集，不换算碳排或电费 |
| [RL-MPCA](https://arxiv.org/abs/2401.01369) | 多级决策依赖前一步结果，后续阶段的成本也须计入 | 静态评分数据没有在线状态转移与反馈，不复刻强化学习的线上结论 |
| [Dynamic Trade-Off Prediction](https://arxiv.org/abs/1610.02502) | 按查询决定候选深度及检索质量，级联控制效果损失 | 搜索请求特征换成评分历史、主路分布与可见分歧；候选深度与开关分开 |
| [Selective Query Processing](https://arxiv.org/abs/2305.18311) | 先限定可执行配置集合，再考虑风险分流 | 与整条榜单打完分后再择优分开，后者只用于离线标签 |
| [RLT4Reranking，SIGIR 2024 代码](https://github.com/ChuanMeng/RLT4Reranking) | 在检索后、重排前截断，必须与固定深度比较 | 本项目无 LLM 成本，决策开销可能超过便宜的内积 |
| [Vespa 分阶段排序](https://docs.vespa.ai/en/ranking/phased-ranking.html) · [样例](https://github.com/vespa-engine/sample-apps/tree/master/rag-blueprint) | 第一阶段约束候选，后续只在有限集合重排，可按查询控制重排量 | 分布式分片、网络传输与这里的内存索引不同 |
| [implicit 接口](https://github.com/benfred/implicit/blob/main/implicit/recommender_base.py) | 区分给定物品集合和历史排除，采用批量向量计算 | 用 Spark MLlib 因子，局部点积并不等于全局名次 |
| [Krichene 和 Rendle](https://arxiv.org/abs/1912.02263) · [抽样可靠性](https://arxiv.org/abs/2211.15743) | 小样本下的排序和全库指标可能不一致，尤其在极端分位 | 抽样仅用作输入特征，结算仍然用所有未来正例。检查名次近似误差与最终收益 |

## 判据

1. 对比 W 主路、只对 W 评分、全库取名次但限制 W、完整四路并集。W 为万片 365 天 EASE，D/S/T 为 90 天 ItemCF、有符号 ALS、时点前标签。局部方案独立重训，不能暗用全局名次。
2. 对比原始分、局部名次、标准化、参考物品分位数。排名误差和 NDCG 分开。新分支必须保留失败结果。
3. 在 t60 上学习按请求增益。决策仅可用执行时已有信号。验证静态、同配比随机、仅历史、主路质量、额外探测的必要性。扩池成本包括被浪费的探测和重算。两窗分开报告 NDCG@10、Recall@100、分组、空榜与覆盖。
4. 在 Linux 固定线程下测热索引真实调用，区分建库、训练、单请求和批回放。把延迟与 CPU 同时报出，不把候选数当作速度。不对测试窗调参，不把开发窗称为盲测。沿用 .005 作为 NDCG 绝对损失的工程参考，并检查配对差的下界；Recall 另列，不用综合分掩盖代价。
