# 统一推荐引擎进度与主路选择实验

## 目前可用的版本

| 范围 | 现状 | 证据与限制 |
| --- | --- | --- |
| 课程设计主线 | P0 环境、P1 入库与快照、P2 查榜、P3 推荐实验、P4 两轮演示 | [主线说明](../README.md)及[第二轮验收路径](../docs/runs/P4-round2.md)。第二轮可回放 t80 的 6542 名有效观众，默认 C，仍为离线展示。 |
| 策略研究 | A 固定融合、B 学习精排、C 分组补位。动态通道分工和重训敏感性有历史实验 | [分工对照](../docs/runs/P3-roles.md)及[训练扰动](MECHANISM.md)。不同目标下的优选方案不同。 |
| 用户选择 | 保留默认榜，提供可撤销的一位探索 | [探索实验](../discovery/TAILS.md)。t70、t80 相对匹配随机的陌生高分命中率分别增加 0.470、0.474 个百分点，相对 C 的 NDCG@10 分别降低 0.001634、0.001531。两个比较对象不同，不能推断长期兴趣变化。 |
| 本地预览 | 独立分支 discovery/41-local-preview，c963662 | 合成输入验证 1408 页，456 次替换，192 份空榜。尚未与本分支合并，未实测真实浏览器与新模型组合。 |
| 工程验证 | 加载、输入检查、逐人有序榜重放、配对计时、组件实验 | 见 [重放](CHECKED_REPLAY.md)、[配对测量](PAIRED_COST.md)及[选择器实验](SELECTOR_SHAPES.md)。当前分支保持 base 默认，未部署。 |

本轮以 63d4db8 为基准独立验证。未改旧 P4、共享服务或正式测试窗，P5 仍暂缓。未把新实验记作独立审查通过。

## 为什么只加速 W

历史统一引擎 [串行记录](evidence/unified/run.log) 中，全通道加速的线程 CPU 节省为 3.72% 和 4.71%，低于 5% 目标。单通道实验发现，辅助通道先压缩再选前百，在部分稀疏输入上比直接扫描更快。本轮把 w-only 作为可选模式接入 Worker 和配对计时。W 使用原生选择器，D/S/T 保留 compact。缺少库时 Worker 会标明降级，成本对照必须有可用选择器。每次重放按通道核对真实路径和榜单。

旧 best 在分区之后才排除 NaN、正无穷，存在有效项充足却只给 99 项的情况。新 Worker 在选择前对所有模式检查分数，拒绝 NaN 和正无穷，保留负无穷屏蔽语义。直接重放遇错停止，本地 local_reader 按原有评分异常逻辑回退。独立调用旧 best 和底层 Selector 的行为未改。增加的检查开销包含在本轮测量中。

## 三种模式实测

[原始汇总表](evidence/shapes/four.csv) 每行记录一个种子、条件和模式。下表取三个种子各自的平均进程 CPU、墙钟 p95 后分别取中位数，单位为毫秒。每次只计四路选择和路径记录，不含生成分数、融合、模型、组榜、页面或网络。

| 辅助路有效比例 | base CPU / p95 | w-only CPU / p95 | all CPU / p95 |
| --- | ---: | ---: | ---: |
| 1% | 1.567 / 4.112 | 0.456 / 1.542 | 0.520 / 1.907 |
| 20% | 2.128 / 4.358 | 0.966 / 2.428 | 1.203 / 3.023 |
| 100% | 4.587 / 7.291 | 3.420 / 5.718 | 0.751 / 2.270 |

辅助路有效比例 20% 时，三个种子均为 w-only 最快。100% 时三个种子均为 all 最快。1% 时 w-only 赢两次，all 赢一次。样本不支持设定固定切换阈值。先保留 base，等真实两窗重放后再判断是否启用。不要将这张表与历史整次推荐的线程 CPU 直接比较。

W 固定为 10000 个 float32、20% 有效。D/S/T 各用 50000 个 float64，三路取相同有效比例。三个种子 42、73、109。每个条件独立生成 1 组预热和 24 组计时输入，每组穷举三种模式的六个先后排列，并随机化排列次序。3888 次计时调用共 15552 个通道结果，逐项对照有限分数稳定排序并核实执行路径。相同输入在不同排列中重复，不能当作独立用户。仅使用合成分数，Linux 共享 CPU 未绑核。使用真实 NumPy、仓库选择函数和临时编译的 C++ 动态库，以空模块替代未使用的 LightGBM 导入。

## 复跑与停止点

按 CHECKED_REPLAY.md 设置私有路径和单线程环境，在仓库根运行。Mac 的代码、依赖、临时目录与结果均使用外接盘。

```sh
export PYTHONPATH=stability:adaptive:roles:research
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
python stability/check_loader_sources.py
sha256sum -c stability/evidence/replay/inputs.sha256
sha256sum -c stability/evidence/replay/paired.sha256
sha256sum -c stability/evidence/shapes/four.sha256
python -m unittest test_w_only test_loader_guard test_loader_native test_checked_replay test_replay_preflight test_paired_cost
python stability/compare_four.py
```

41 项测试通过。另以空 LightGBM 模块复跑 test_unified 的 12 项单元测试通过。已同步加载器和重放摘要。当前无私有安装运行 w-only 时预检返回 2，两窗各缺 14 项，停止在输入检查。没有新的整机性能或真实用户排序结论。

有兼容安装后先通过原重放，再分别运行以下两项。仅采信退出码 0 且两窗完整、路径与有序榜核对通过的 measured 结果。两条命令各自与 base 配对，跨进程绝对值不作严格配对差。保留先后顺序分组，检查 CPU 节省能否在两窗均达到 5%，并同时观察墙钟 p95、p99 及回退次数。

```sh
python stability/paired_cost.py "$INSTALL" "$SCRATCH" --candidate w-only --pairs 3
python stability/paired_cost.py "$INSTALL" "$SCRATCH" --candidate all --pairs 3
```
