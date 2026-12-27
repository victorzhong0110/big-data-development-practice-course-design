# 可控探索和新片的离线验收

2026-12-27 · [目标](../docs/discovery/README.md) · [评价体系](../docs/discovery/EVALUATION.md) · [计划](../docs/discovery/ROADMAP.md) · [引擎版本](../stability/UNIFIED.md)

**当前决定**　保留默认 C、A/B 对照。研究快照允许观众主动试换一部或两部并撤销。数据不足以测长远价值。旧页面和正式测试窗保持原状。

| 研究过程 | 来源与做法 | 本轮停点 |
|---|---|---|
| [事前约定](PLAN.md) | 新片入库、给观众选择。先固定人群、对照、判据 | 只用开发窗，额外诊断分列 |
| [零反馈与早期反馈](COLD.md) | 纯类型与截止前人数，分别模拟不同可见信息 | 只做候选入口，尚无可靠的前十个性化优势 |
| [平局反例](TIES.md) | 少数片共享大量曝光。改变顺序、打乱画像、求解析期望 | 首日全局偏好是有竞争力的对照，未设切换日期 |
| [探索与拆解](TAILS.md) | 一个位置加匹配随机、动态和名额扫描，穷举同桶期望 | 主比较过线，自动替换仍会造成实际损失 |
| [统一引擎试用接口](PREVIEW.md) | 同一响应保留 C、说明、屏蔽和撤销 | 两窗本地逐人核对。未接入共享服务 |
| [重训风险](DRIFT.md) | 排序贡献高，复放单候选变化，交叉旧 C 与新 B | 同一版绑定整份响应。暂不迁移模型 |

## 复核分两层

只看汇总时，从仓库根目录运行 `python3 discovery/test_evidence.py`。只需标准库。核对日期行数、平局基准、主比较阈值、换片和命中计数、全窗试用、贡献分解及重训人数守恒。无法仅靠汇总还原逐人自助区间。

完整重建需要私有 MovieLens 32M 与 Scala Spark 环境。按 [TAILS](TAILS.md) 重建至指纹核对，执行 [PREVIEW](PREVIEW.md) 的清单导出。之后各章命令可复用同一 work。使用已编译的两个本地库，额外设置下列变量。

```bash
export EXACT_ROOT=work/dispatch SELECT_DIR=work/dispatch
python3 -m unittest discover -s discovery
python3 -m unittest discover -s stability
python3 -m unittest discover -s .rap/tools
python3 stability/display_guard.py check
cmp work/dispatch/candidate.json stability/evidence/unified/candidate.json
ruff check discovery
ruff format --check discovery
```

本轮 28 项探索测试、180 项稳定性回归、15 项仓库流程测试通过。初跑时 EXACT_ROOT 缺失导致动态库查找失败，补齐上述环境后重跑。另补齐可信主分支的协议测试文件，避免把零项发现算作成功。Ruff 0.17.8 检查通过。新片插入另测了类型格式错误不能占用 ID。研究版指纹和导出清单逐一匹配，历史版 B/C 兼容仍挂起。训练与请求成本分列在各章，不重复累加共同重建开销。

未做独立验收的部分保持在累计研究分支。后续需复核标签稀疏与无历史回退、目录授权和元数据版本、真实反馈、跨平台及多机兼容。既有标签路已参与 B 排序，本轮对陌生性的独立定义仍只用类型。没有进行新标签策略、真实观众价值、长期留存或因果效果实验。
