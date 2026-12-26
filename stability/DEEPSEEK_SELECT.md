# 独立复核记录 · 全库精确选择器（select-audit）

对象：`stability/23-load` @ `1ff0f2571ca6f2e514e98ee7a45e8facf6a55fcf`（base main `8e1769f4938bded614fca4016bc102e02440d469`）；`stability/SELECT.md`、`stability/select100.cpp`、`stability/selector.py`、`stability/select_load.py`、`stability/select_micro.py`、`stability/verify_select.py`、`stability/time_select.py`、`stability/select_build.sh`、`stability/select_meta.sh`、`stability/test_select100.py` 与 `stability/evidence/select/{verify,time,micro,load,unit,build}.log`。独立分支 `stability/deepseek-select` 基于 `1ff0f25`，只新增 `stability/independent_select.py`、`stability/test_deepseek_select.py` 与本文件；未改已有实验、路由源码、main，无 PR，未碰 t90 与私有数据。

## 复现与范围

- 纯标准库（本机 Python 3.11）：
  - `python3 stability/independent_select.py` 输出聚合摘要并完成全部恒等式/源码守卫；
  - `python3 stability/test_deepseek_select.py` → **59 项通过**（1 项正向聚合 + **58 个篡改负例**，覆盖报告、六个证据日志、构建/单测计数与源码守卫）。
- 静态阅读：`select100.cpp`、`stream.cpp`、`selector.py`、`verify_select.py`、`time_select.py`、`select_micro.py`、`select_load.py`、`timing.py`、`fraction.py`、`exact.py`、`roles/live.py`、`roles/pools.py`、`adaptive/engine.py`、`adaptive/score.cpp`、`select_build.sh`、`select_meta.sh`、`test_select100.py`。
- **未运行**：本机无私有 seed42 快照、`stream.so`/`select100.so` 与 numpy/lightgbm/g++ 编译运行环境，未重跑 `verify_select.py`、`time_select.py`、`select_load.py`、`select_micro.py`、`test_select100.py`；结论全部来自日志聚合恒等式、报告数字复算与源码静态检查。未编译、未加载原生库。

## 已复核的算术、调用次数与口径

- **请求与验证计数**：`PASS 70 6299 10704 6288 1078091`、`PASS 80 6542 10471 6532 1112669`。两窗请求合计 12,841。辅助/主榜计数合计 `10704+6288+10471+6532=33,995`，与报告“共 33,995 次选择”一致。`CHECK` 均为从 1,000 到 6,000 的整千点，无缺漏或越界。
- **主榜计数的口径（需要写明）**：`PASS` 的 primary 计数恰等于 `n - EMPTY 人数`（t70 `6299-11=6288`，t80 `6542-10=6532`）。`PASS` 计的是 verify 模式下**原生堆路径**的调用：`Selector.pick` 在 `n<0` 回退时不计数，而 `request` 在 `ok.any()==False` 时根本不调用 `Selector.primary`；原生返回 0 则会调用并计数。因此计数等于“有效请求数减去空主榜中的回退数”：若 11/10 个空主榜全部来自 `ok.any()==False`，则计数正好是 `n-空榜`；若其中有 NaN/+inf 触发 `n<0` 回退，它们同样返回空且不计数，聚合日志无法区分这两种成因。**报告“主榜分别 6,288/6,532 次”应明确是 verify 原生堆路径的调用计数，不是 6,299/6,542 个请求每人都发生了堆选择**；建议同时记录无点赞历史（空分支）与 NaN/+inf 回退的用户数/编号。回退路径虽不计入 `count`，但其输出仍被 `verify_select.py` 的 `q/ref` 字段比较与 `old/new` 完整输出字节比较覆盖，并未跳过验证；聚合日志同样无法单独数出回退次数。
- **EMPTY 与空榜**：t70 为空 11 人：`B 空→空 6`、`DS 空→空 4`、`DS 空→补齐 100 1`；t80 为空 10 人：`B 空→空 5`、`B 空→补齐 100 1`、`DS 空→空 4`。合计 21 人；`n-new` 与 QUALITY 的“空榜”（top10 首位为 −1）10/9 正好对应 `nnew=0` 的 10/9 人；“主榜为空但辅助补齐百位”共 2 例（各窗各 1 例），与报告一致。EMPTY 只有 0/100 两种返回长度，全部 q5=0。
- **排序模型分数**：1,078,091 / 1,112,669 来自 `nscore += len(x[3])`，是**每个排序调用在旧引擎侧一次预测的条数之和**；每一对 `ranked[:h]` 与 `ranked[h:]` 还逐项核对了 key、ids、特征矩阵与预测数组的 dtype/形状/字节。两窗合计 2,190,760（单侧）。`verify_select.py` 的 `rank` 闭包对 `v.raw.rank` 与 `v.fast.rank` 共用 `v.raw.models[key]` 预测：这验证了排序输入、特征和预测的一致性与完整输出等价，但**不是**并发用的模型句柄隔离测试；句柄隔离由 `select_load.py` 的 per-worker `model_to_string` 克隆与结果核对另行覆盖。
- **两窗时间与质量**：t70 `3.0391832→2.9850292` ms（−1.78%，[−3.58%, +0.49%]），p95 `6.3948203→6.3386835`；t80 `3.6901899→3.5470018`（−3.88%，[−5.13%, −2.61%]），p95 `7.3603075→7.0768376`；QUALITY t70 `.17991727/.277691`、覆盖 1142、空 10；t80 `.18307963/.27695749`、覆盖 1348、空 9。所有表行与报告中的半角小数均与日志逐格一致（审计脚本从原始日志重算，不抄报告）。
- **正式请求数**：`2×12,841 + 3×(512×2) = 25,682 + 3,072 = 28,754`，与报告一致；`time_select.py` 对非子样本只跑 0/3 两模式，对子样本跑 0–4 五模式，故额外 3 个模式 × 512 人 × 两窗。
- **消融与分母**：子样本 CPU（每窗 512 人）单改主 +3.45% / −1.84%，单改辅助 +2.58% / +0.76%，合用 +11.65% / −3.71%；三组两窗 95% 区间均跨零。全部用同一 512 人子样本做配对 bootstrap（`timing.py`：20 轮 × 100 次 = 2,000 次，固定种子 113，按人重采样，比值点估计与 2.5%/97.5% 分位）。`ORIGINAL` t70 −26.89%、t80 −29.69% 由子样本 mode 3/4 的 CPU 均值重算一致；报告同时更换了流式求和与选择器，不能把收益全归给选择器，也不能与上一轮独立计时相加，报告已限制。
- **路由分组**：t70 `ST 1715 + ALS25 877 + DS 1294 + B 2413 = 6299`；t80 `ST 1995 + ALS25 950 + DS 1268 + B 2328 + ALS40 1 = 6542`；两窗合计 12,841。DS 降 3.16%/7.16%，B 降 3.00%/4.28%，区间均在零下；ST 两窗均跨零；**ALS25 两窗区间也跨零**（t70 [−5.58%,+0.44%]，t80 [−5.01%,+0.53%]），报告只强调 DS/B 四区间，建议补写 ALS25，以免读者误以为 ALS 路由已证实。ALS40 仅 1 人，CI 退化（点估计 −19.27%），不作推断；分组是探索性结果，无多重检验校正。
- **单测与构建**：`unit.log` 五块为 exact 4 + work 4 + allocation 2 + update 3 + select100 5 = **18 项全通过**，与各 `test_*.py` 中 `def test_` 数量逐一匹配；`ROUNDING_DIAGNOSTIC 2742` 保留。`build.log`：g++ 14.2.0-19、x86_64、AMD EPYC 9V74 80-Core、Python 3.12.16 / NumPy 2.3.5 / LightGBM 4.6.0；`stream.cpp`/`select100.cpp` 的 SHA-256 与当前树逐字节一致，两个 `.so` 哈希格式完整（静态审计不重算 `.so` 实际文件，因为未编译）。

## 堆、并列与非有限值（静态推导）

- `select100.cpp` 逐行按本地下标升序扫描；`better` 为“分数降序、下标升序”；`std::push_heap/pop_heap` 在该比较器下的堆顶是最差保留项 `heap[0]`（因为 `better(a,b)=true` 表示 a 在堆序上“更小/更优”，最大元即最差）。满 100 后 `v<=heap[0].score` 跳过（同分后来者下标更大，永远输给已保留的更小下标，与稳定排序一致）；替换时 `pop_heap` 弹出堆顶、`m--`、写入新项再 `push_heap`。最后 `std::sort_heap(..., better)` 输出最优到最差，即“分数降序、下标升序”，与 `best(z)` 的 `np.argsort(-z[ids], kind="stable")[:100]` 和 `compact(z)` 的 `ok[best(z[ok])]` 顺序一致。容量固定 100，n=0/1/99/100/101 均按同一路径处理；输出最多 `m≤100`。
- **非有限值**：辅助路径对 NaN、+inf、−inf 一律 `continue`，与原 `compact` 的 `np.isfinite` 过滤一致；主榜遇 NaN 或 +inf 立即 `return -1`，`selector.pick` 回退 `best(z)`；−inf 跳过，与原 `best` 的有限性过滤一致。注意 `best` 本身在混入 NaN 时分区边界可能使候选集变空，但回落正是调用原函数，因此同语义而非“修复”原行为。
- **类型/布局/边界**：`Selector.pick` 仅对 `f4/f8`、1 维、C 连续、对齐、`size<=2147483647` 走原生；否则回退 `best`（主榜）/`compact`（辅助）。原生输出 `int32`，主榜再转 `np.intp`、辅助保持 `int32`，与两个原函数的返回 dtype 一致。`Run` 入口断言 EASE 为 `float32`、`(10000,10000)`、C 连续、对齐；当前实验不启用 `Lean`。
- **计数与绑定**：`if self.verify:` 才 `self.count[int(primary)] += 1` 并 `equal(ids, ref(z))`；`verify_select.py` 明确 `Run(..., True)`。`selector.bind` 检查被覆盖的全局名存在，构造独立 globals 字典的新函数，`fast` 用 `object.__new__` 复制实例字典后绑定方法；不改共享全局 `best`/`compact`。`test_select100.py` 对 0/1/99/100/101/512/10000、全等值、−0/邻接浮点、NaN/±inf、非连续视图、空向量、重复调用逐一与 `best`/`compact` 做字节相等并检查输入数组未被修改；5 个测试方法与报告描述吻合。

## 微测：分母与不可外推

- `SELECT` 行：W 510/512（t70/t80）、D 298/294、S 365/356、T 187/188；均为每窗从全体用户随机抽 512 人后在**实际路由使用向量**上的触发次数（每通道每人至多一次）。S 的 365/356 是 512 人样本内触发的 ALS 向量数，不是整窗 ALS25 路由人数 877/950。W 在 t70 为 510 而非 512，是因为该 512 人中有 2 人没有有效点赞历史，`request` 不调用 `best`，`measure("W")` 未触发；报告“分母随通道变化”与摊销分母 512 都已写明，建议把 W 人数也注明。
- 每向量交替测四对（起始顺序随机，共 4 次/选择器，各取线程 CPU 均值），输出先 `equal(*out)` 再记录，计时不计比较；`ci_ratio` 对触发向量按人配对 2,000 次 bootstrap。S 两窗 −33.3%（[−37.1%,−29.1%]）与 −30.0%（[−34.3%,−25.4%]）是唯一两窗区间均低于零的通道；D t70 反向 +11.3%（区间正）；W t80 点估计 +33.8% 但区间 [−49.5%,+229.5%]；T t70 区间跨零、t80 −17.7% 区间低于零。
- 摊销 `(x-y).sum()/512`：t70 .06196449 ms、t80 .07424677 ms（报告写 .062/.074 ms），只把 ALS 选择动作的节省摊到 512 个抽样请求上，未包含路由/特征/act 的其余成本；微测反复读取同一已就绪向量、无线程/缓存/路由噪声，且样本仅 512 人且每窗独立；报告明确“不能直接折算线上收益”，正确。

## 并发负载：指标与线程边界

- 固定 t80、512 人、4 轮；每轮重新置换请求顺序，轮换宽度 1/4 与版本先后（rep0/3 先 mode0，rep1/2 先 mode1；奇偶轮反转宽度顺序）。每个 `(rep,width,mode)` 的 512 条计时请求共 16×512 = **8,192 次**，全部在计时外 `equal(ids, expected[i])` 与预计算参考逐字节比较；另有每槽 5 条预热（每 trial `5×width`，共 200 条）也做输出相等检查，预热在 barrier 前、计时从 barrier 后开始。吞吐用所有工作槽 `min(start)…max(end)` 的墙钟跨度算，延迟含构造请求/路由/执行/映射（计时在 `one()` 外，含 `records.append` 前的 `perf_counter_ns`），输出核对不计时。
- 四轮各自统计量取中位数、未合池：单线程吞吐 326.57→325.13（−0.44%，3/4 胜），p50 2.875→2.766，p95 5.842→6.022，p99 8.005→7.786；四线程 667.04→758.16（+13.66%，4/4 胜），p50 5.866→5.090，p95 10.193→8.640（−15.24%），p99 12.383→10.260。首轮四线程基线特别慢（443.37 请求/秒，其余三轮 mode0 为 657.90–688.48），余三轮配对提升 11.67%–15.71%（报告 11.7%–15.7%），审计复算一致。仅进程内闭环回放，无网络/外部到达队列/跨进程，四轮且无区间估计，不能估计服务容量或承诺线上延迟；报告已限定，正确。
- **同槽切换与共享边界**：
  - 共享的只有只读对象：`Engine`（`ease`/`pick`/`near`/`sim`/`user`/`item`/`tag`/`post`/`prof` 等只读数组与指针）、`Stream`（每次调用新建 `out=np.zeros(width,"f4")`，C 内核无静态可变状态）、`Selector`（`fns` 只读函数指针；每次 `out=np.empty(100,"i4")`；`verify=False` 时不改 `count`）、`Fraction`（`pick_user` 只读 `allow/part/rate/r`）。`adaptive/score.cpp` 的 `slots`/`tags` 为 `static thread_local`，并在每次 `scan` 结束把 `query` 对应槽置回 −1、把 `profile` 标签置回 0；`assign` 仅在长度变化时发生，否则依赖上次清空。
  - 每工作槽独立模型句柄：构造 `handles` 时对每个槽用 `lgb.Booster(model_str=m.model_to_string())` 克隆全部 `v.raw.models`，再 `copy.copy(v.raw)`/`copy.copy(v.fast)` 并把两版本的 `models` 都指向该槽的克隆字典；`engine = handles[h][mode]` 按槽取对象。同槽内 raw/fast 共享该槽模型句柄，但一个槽只由一条工作线程按顺序执行，跨 trial 在 `f.result()` 等待全部结束后才进入下一次试验，因此同一句柄不会同时被两个线程使用。跨槽则各自持有独立 LightGBM 句柄。
  - 计时前 `expected` 由 `v.raw`（原始模型句柄）计算，加载逻辑与输出核对在计时外；每个槽先做 5 条预热再 `Barrier(width)` 同步起跑，`timeout=60`。
- **仍需留意的隐藏共享风险**：① `v.raw`/`v.fast` 与 4 个工作槽复制出的 `Live` 实例仍共同引用同一个 `Engine` 对象和同一个 `Stream`/`Selector` 对象；本次代码只读所以安全，但 `Engine` 上没有“只读”约束或断言，未来若在 `Engine.aux`/缓存里加入任何写状态，4 线程会静默踩踏。建议每槽独立 `Engine`（或显式冻结）并加并发一致性测试。② `Selector.verify=True` 时 `self.count` 是非原子读改写，不能在多线程下开启；本次 load 默认 `verify=False`（load.log 只用 `v.raw` 的未验证 selector 路径），这个限制应写进未来并发测试入口。③ `score.cpp` 依赖“线程内串行 + 每次结束复位”的 thread_local 约定；若某线程在 `scan` 早期抛异常/被取消，`slots/tags` 的复位可能不执行（当前 C++ 无异常路径，但 Python 层 ctypes 调用本身不会中断 C 循环，风险低）；注释仍写“One process uses one thread”，与本轮多线程实测矛盾，应更新注释。④ LightGBM 内部 OpenMP/BLAS 仅在 `select_build.sh` 导出单线程环境变量，未在进程内显式验证；若复用到别的运行方式需再检查。⑤ 首轮四线程mode0数据被记为异常低值，中位数仍包含它；虽然余三轮结果方向一致，但 4 轮样本不足以作分布假设，建议增加轮数并报告配对差/区间。

## 未验证与限制

本机未运行任何私有数据脚本、未编译/加载 `stream.so`/`select100.so`、未重跑五项需运行环境的脚本；`verify.log` 的等价性只覆盖实际选中的 Sticky 动作/t70/t80 请求，未覆盖未选中的动作组合；聚合日志不能逐请求重建 aux/primary 计数，也不能定位空请求/空榜的具体用户；`build.log` 只能证明记录的源文件哈希与当前源一致，不能证明 `.so` 由该源在当前机器真实编译，也不能证明报告所说“沿用上轮 stream.so、仅编译 select100.so”的分步命令；`verify_select.py` 的 rank 闭包共用 `v.raw.models`，不独立验证模型句柄隔离。所有结论以既有日志和静态源码为限。

## 给下一轮的可复现建议

1. **先做 ALS 单路与全通道的直接配对**（回应 select-status-27）：在同一次 `time_select.py` 运行、同一批请求/用户、同一随机化与预热下，增加“只对 ALS 辅助向量启用堆（其它通道保持原 `compact`）”模式，并与仅主榜、仅辅助、双堆、原始引擎同场比较；避免把微测的 −33%/−30% 与不同轮次/不同子样本的差值拼起来。全窗优先，若只能用 512 人子样本，预先固定样本量并同时报告 ALS25 路由子组的区间（目前 ALS25 两窗区间跨零，不能宣称路由收益已证实）。
2. **排除最大干扰**：微测的 S 降幅只在 ALS 触发向量上、以单线程 thread CPU 计时，且样本内触发 365/356 人；它与整窗 ALS25 路由的 877/950 人、含路由/特征/act 的总 CPU 之间隔着多个环节。先排除“重复读同一向量/缓存”的微测偏差，再排除路由/特征/act 的固定成本；用同一批 512 人做“全通道 vs 仅 ALS”的配对差及 2,000 次按人 bootstrap，不把单项点估计相加。另需注意 t70 子样本合用 +11.65% 而全窗 −1.78% 的窗口噪声，正式结论应同时给出全窗与子样本两套区间。
3. **并发线程边界加固**：在 `select_load.py` 里给共享对象加只读约束或每槽独立 `Engine`/`Stream` 副本；为 `score.cpp` 的 thread_local 复位与同槽 raw/fast 交替增加自动测试（可用较小合成数据）；在大样本下确认 4 线程输出与单线程参考一致，并加长预热（或显式丢弃首轮）后重跑；不要开启 `Selector.verify=True` 的多线程计数。报告每轮原始吞吐/延迟与配对差，至少给出轮间区间或更多轮次。
4. **证据留痕**：`build.log` 记录实际编译命令（是否重编 stream）、g++/OpenMP/BLAS 标志与 `.so` 哈希；报告明确 PASS 的主榜/辅助为 verify 模式下原生路径调用计数（11/10 个无点赞历史请求未调用主榜；回退不计入 count），W 的 510/512 口径，微测分母的 512 与触发数关系，以及 ALS25 两组区间；把微测“每请求摊销”与全窗实测的差异写成可检验的待办，而不是直接换算线上收益。
5. 若后续只保留收益最稳的部分：当前证据支持“仅对 ALS 辅助通道做单路验证/微测再决定”，不支持直接全通道替换；正式服务化前补充跨平台（x86/ARM）、不同到达率、跨进程波动与更长采样。

## 附：独立脚本入口

```bash
# 在 23-load 快照或本分支根目录
python3 stability/independent_select.py
python3 stability/test_deepseek_select.py   # 59 项通过（含 58 个篡改负例）
```
