# 四臂选择实验独立审计（dispatch）

审查对象：`stability/24-dispatch` @ `343b73622c01bf7e252295707e7300467b61d08c` 与 `stability/26-paired` @ `583c6f957f55059f5f67bdf35df663de8a34dff9`。对照 `DISPATCH-PLAN.md`、`DISPATCH.md`、`stability/evidence/dispatch/` 全部聚合证据与对应源码做独立复核；另用 `stability/evidence/select/time.log` 交叉核对两窗 QUALITY 与路由人数。

本次为**静态源码审查与纯标准库聚合复核**：没有私有 seed42 数据、NumPy、LightGBM、g++ 或 `work/` 产物，未执行 `dispatch_run.sh`、`dispatch_bench.py`、`bridge_check.py` 或任何工作分支脚本，也没有重新编译 `.so` 或重算模型分数。所有“已验证”只指源码文本/哈希一致与日志聚合恒等式成立；运行结果本身以工作分支留存的日志为准。

## 结论摘要

- 独立聚合脚本与 55 项测试（2 正向 + 53 篡改负例）全部通过，复核结果与 `DISPATCH.md` 表格、百分数、区间、人数、样本计数和决策句一致。
- 支持报告结论：**全通道（all）两窗对 base 的线程 CPU 配对区间上界均低于零，p95 点估计未恶化，作为下一步集成候选、保留原选择器对照和回退**；不把仅 ALS（als）或动态（dynamic）设为默认。
- 发现两处**口径表述**需要在下一份文档中限定（不改变已有数值结论，但会影响读者对“全库 S”和“仅 S”的理解）：
  1. `withS` 由 `routes != "ST"` 定义，实际表示“动作会调用全库 S 辅助选择”的请求（S 是 Signed ALS 辅助向量）；`prepare`/`request` 虽被每个请求调用，但 `exact.request` 只在 `ok.any()` 成立（至少一个 r>=4 且已映射到词表的已看条目）时才计算 `z = reduce(e.ease, ix, w)` 并由 `best`/`select.primary` 选 top100，否则 `primary`/`signal` 为空。因此不是所有 12,841 个请求都执行 W 选择，也不能把 W 称作“S 主向量”——**W 是 EASE 全库主向量**（`e.ease` 10,000×10,000）；报告“ST 只做局部补分，不触发全库 S 选择”只对辅助 S 通道成立。
  2. `use_heap` 只被 `Dispatch.pick` 调用（辅助向量）；主向量 W 只有 `all` 通过 `prepare=run.prepare`（绑定 `best=select.primary`）改用堆，`als`/`dynamic`/`base` 的主向量仍用 `engine.best`。因此“仅 ALS 只有 S 使用堆”不包括主向量 W，`dynamic` 的 16384/64/8 规则也不作用于主向量；`dispatch.py` 注释“Only `all` ever switches this channel”与实现一致，但计划文字容易让人误以为 als/dynamic 也覆盖主向量。
- 另有版本证据与分母方面的确认：旧 `FROZEN` 与新重建 `REFERENCE` 的差恰为 `70-B, 70-C, 80-B, 80-C`；`display.json` 的 15 个文件哈希与 2 个窗口签名结构完整，但快照不含 `work/`，无法在本审查中重新计算 `work/` 文件哈希；`build.log` 中 `.so` 哈希同样只能确认记录格式，不能重算。

## 1. 四臂执行边界与条件性回退

源码核对（`stability/dispatch.py`、`dispatch_bench.py`、`selector.py`、`exact.py`、`adaptive/engine.py`）：

- `MODES = ("base", "all", "als", "dynamic")`；`Dispatch.__init__` 对非 `MODES` 抛 `ValueError`，并检查 `e.ease.shape == (10000, 10000)`（W 固定 10000 项）。
- `base`：`use_heap` 返回 `False`；`prepare=request`（原 `best` 主向量）；所有辅助 `pick` 走 `compact(z)`。
- `all`：`use_heap` 返回 `True`；`prepare=run.prepare`，即 `bind(request, best=self.select.primary)`，主向量与辅助 `pick` 均走原生堆选择（`select.aux`）。
- `als`：`use_heap(mode, channel, z)` 返回 `channel == "S"`；`prepare=request`（主向量仍走原 `best`，**不走堆**）；仅 `Dispatch.pick` 在通道 S 上走 `select.aux`，覆盖 ALS 补尾（`act` 的 `pick(1, aux(q, mask=2)[1])`）、DS 与 B 展开中的 S 通道。
- `dynamic`：`len(z) < 16384` 返回 `False`；否则 `sample = z[:: len(z) // 64][:64]` 等距探测 64 点，`np.count_nonzero(np.isfinite(sample)) >= 8` 才走堆。该规则只经 `Dispatch.pick` 应用于辅助向量；主向量 W 长度 10000 固定走 `request` 的 `best`，不经过 `use_heap`。
- 行动边界：`act` 对 `ST` 返回 `self.local(q)`，对 `DS`/`B` 返回 `self.expand(q, a)`，对 `ALS5/15/25/40` 取 `source(a)` 的 `k` 后 `merge(local(q), pick(1, aux(q,mask=2)[1]), k)`，其他动作抛 `ValueError(a)`；`serve` 的顺序是 `prepare → router(q[4], uid[i]) → act → d.ids[...]`。
- `prepare`（`request`）被每个请求调用，但 `exact.request` 只在 `ok.any()` 成立（`col = e.inv[like]` 至少一项 `>= 0`，`like = seen[r >= 4]`）时才执行 `z = reduce(e.ease, ix, w)`（W=EASE 全库主向量，`Stream` 原生路径，table 宽 10000）并由 `best(z)` 选 top100（`all` 的 `run.prepare` 把 `best` 绑定为 `select.primary`）；`ok.any()` 为假时直接返回空 `primary`/`signal`，不执行 W 选择。`ST` 的 `Live.local(q)` 调 `e.local(q, mask=6 if key=="ST" else 7)`，对 `q[5]` 这一局部候选列表做 `mask=6` 的 `aux` 与排序，不再调用 `Dispatch.pick`；因此 `ST` 相对 `als`/`base` 不经过辅助 S 选择，但进入 `prepare` 且若 `ok.any()` 仍会选 W（`all` 在 ST 上还改用主向量堆）。
- 条件性回退：`Selector.pick` 在 `z.dtype` 非 `f4/f8`、非 1D、非 C 连续、未对齐、`z.size > 2147483647`，或原生 `top32/top64` 返回 `n < 0` 时，回退到 Python 参考实现（`best` 或 `compact`）；`exact.Stream` 在 `table.shape[1] != 10000` 时回退到 `np.einsum`，形状不合法抛错。`Dispatch.pick` 在 `audit=True` 时每次检查 `equal(ids, compact(z))` 并累计通道切换次数；`dispatch_bench` 的 `audit = Dispatch(v, "dynamic", True)` 用于每窗 512 子样本的逐项复核，正常四臂计时使用 `verify=False` 的共享 `Selector`。

## 2. 拉丁方、配对与不确定性

- `orders = np.array([[0,1,3,2],[1,2,0,3],[2,3,1,0],[3,0,2,1]])` 是四阶平衡拉丁方：每行/每列均为 0..3 的排列，行内相邻有向对共 12 个且恰好覆盖全部 12 个 `a != b` 的有序对；每 4 位用户由 `block = rng.permutation(4)[orders]` 重标号，`for k in block[j % 4]` 按该顺序执行四臂。
- 预热：`sample = rng.choice(d.n, 512, replace=False)`，`for i in sample[:32]: check(i)` 预热 32 人，随后 `audit.counts.clear()` 不计入样本切换统计；`for j, i in enumerate(rng.permutation(d.n))` 全窗随机用户顺序（RNG seed 920）。
- 计时：`time.thread_time_ns()` 记 CPU（主指标），`time.perf_counter_ns()` 记墙钟；`OBS` 为组内均值 CPU、均值墙钟、墙钟 p95，单位毫秒；`PAIR` 使用 `stats[:, ids, 0]`（CPU）并按分子/分母调用 `ci_ratio(x[k], x[l])`，即 `x.mean()/y.mean()-1`。`PAIR` 的 6 个比较为 `all/base, als/base, dynamic/base, als/all, dynamic/all, dynamic/als`，以日志左列分子、右列分母核对：所有 84 行的 `rel` 与 `OBS[num].cpu / OBS[den].cpu - 1` 的差均在 7 位小数舍入容差 `2e-6` 内，且 `lo <= rel <= hi` 全部成立。
- 不确定性与跳过：`timing.ci_ratio` 固定 `np.random.default_rng(113)`，20 轮 × 100 次重采样 = 2,000 次，`x[ix].mean(1)/y[ix].mean(1)-1`，`np.quantile(v,[0.025,0.975])`；不含重训、跨机、重复压测和多重比较校正（报告已声明）。`if len(ids) < 30: continue`：t80 的 `ALS40` 仅 1 人，无 PAIR 行，只有 OBS 行；两窗其余 7 个组各有 6 个 PAIR，共 `7×6×2 = 84` 行。配对 bootstrap 是在同窗逐人配对差异上重采样用户，不跨窗合并。

## 3. 独立聚合复核结果（与日志/报告逐项对应）

两窗基础量（`paired.log` 与 `select/time.log` 的 QUALITY 行逐字一致）：

| 窗口 | 请求 | NDCG@10 | Recall@100 | 前十覆盖 | 空榜 | 路由人数（ST/ALS25/DS/B[/ALS40]） |
|---|---:|---:|---:|---:|---:|---|
| t70 | 6299 | .17991727 | .27769100 | 1142 | 10 | 1715 / 877 / 1294 / 2413 |
| t80 | 6542 | .18307963 | .27695749 | 1348 | 9 | 1995 / 950 / 1268 / 2328 / 1 |

路由人数与 `select/time.log` 的 `ARM` 行逐组一致，且求和分别等于 6299 / 6542；`withS = n - ST = 4584 / 4547`，也等于 `ALS25 + DS + B (+ ALS40)`。`CHECK` 行每窗恰为 1000..6000；`FROZEN` 两窗均 32；`SAMPLE` 10 行（t70 D 0/1=273/31, S 1=375, T 1=204；t80 D 0/1=261/12, S 0/1=1/343, T 0/1=1/179），对应报告 “31/304 和 12/273、375/375 和 343/344、204/204 和 179/180”。

四臂 CPU 与报告表格（数值由 `OBS`/`PAIR` 直接重算）：

| 窗口 | 原方式 CPU (ms) | 全通道 CPU / 相对 base [95%] | 仅 ALS CPU / 相对 base [95%] | 动态 CPU / 相对 base [95%] |
|---|---:|---|---|---|
| t70 | 2.6169782 | 2.5461194 / −2.71% [−3.99%, −1.47%] | 2.5964462 / −0.78% [−2.43%, +1.11%] | 2.5959629 / −0.80% [−2.39%, +0.81%] |
| t80 | 2.7019289 | 2.6285951 / −2.71% [−3.51%, −1.91%] | 2.6843582 / −0.65% [−1.66%, +0.45%] | 2.6762015 / −0.95% [−1.90%, +0.02%] |

- 全通道两窗对 base 的 95% 区间上界均小于零；每请求省 `2.6169782-2.5461194=0.0708588 → 0.071 ms`、`2.7019289-2.6285951=0.0733338 → 0.073 ms`；p95（墙钟）4.945/5.089 相对 5.190/5.134 未恶化超过 5%。
- 直接以全通道为分母：仅 ALS 多用 1.98% [0.32%, 3.90%] / 2.12% [1.09%, 3.19%]，动态多用 1.96% [0.42%, 3.51%] / 1.81% [0.89%, 2.79%]；动态相对仅 ALS 两窗区间均跨零；512 人子样本全通道相对原方式 −4.82% / −2.90%，另两种策略两窗区间均跨零。
- 正式请求 `12,841 × 4 = 51,364`（6299+6542=12,841）；每窗预热 32 人；bootstrap 2,000 次；报告中的这些句子均由日志推导后核对存在于 `DISPATCH.md`。

## 4. W/S 命名、withS 口径与仅 ALS（修订后的限定）

- 命名口径：**W 是 EASE 全库主向量**（`e.ease` 10,000×10,000，`reduce(e.ease, ix, w)` 得到；`dispatch.py` 构造时断言 `e.ease.shape == (10000, 10000)` 并注明 `Only "all" ever switches this channel`）；**S 是 Signed ALS 辅助向量**（`use_heap(..., channel="S")` 对应 `Dispatch.pick` 的 `"DST"[1]` 通道与 `e.aux(q, mask=2)`）。旧稿误把 W 写成“S 主向量”并称所有请求都做 W 选择，在此更正。
- 执行条件（反例依据）：`exact.request` 先取 `col = e.inv[like]`（`like = seen[r >= 4]`）、`ok = col >= 0`，然后 `if ok.any():` 才计算 `z = reduce(e.ease, ix, w)`、`top = best(z)`、`primary = e.pick[top]`；否则进入 `else` 返回空 `primary`/`signal`（`np.empty(0, "i4")` / `np.empty(0, "f4")`）。`selector.py` 直接从 `exact` 导入 `request`，`dispatch.py` 的 `base/als/dynamic` 用 `request`、`all` 用绑定 `best=select.primary` 的 `run.prepare`，二者都经同一 `if ok.any():` 守卫。因此“所有 12,841 个请求都进入 prepare”成立，但**不是所有 12,841 个请求都执行 W 选择**：空历史或无词表内 r>=4 条目的请求不执行 `reduce(e.ease, ...)` 也不调用 `best`。聚合日志无法给出 `ok.any()` 为假的精确人数（`select` 日志 PASS 主榜 6,288/6,532 只计核验模式的原生调用，回退不计），本审计以源码守卫＋篡改负例锁定该行为。
- `withS = np.flatnonzero(routes != "ST")`，其中 `routes[i]` 是该用户实际路由到的动作（`ACTIONS[...]`）。两窗结果 4584/4547 与 `n - ST 人数`、`ALS25+DS+B(+ALS40)` 以及 `select/time.log` 的 `ARM` 行一致。它只表示动作会调用辅助 S（Signed ALS）选择；非 ST 动作在 `act/expand` 里通过 `Dispatch.pick` 调用 `e.aux(q, mask)` 得到 S 辅助向量（ALS 补尾、DS、B、ALS40）。`ST` 的 `local(q)` 对 `q[5]` 这一主向量候选做 `e.local(q, mask=6)` 的局部补分，不调用 `Dispatch.pick`。因此报告“ST 只做局部补分，不触发全库 S 选择”只对辅助 S 通道成立。
- 主路 W 的切换边界：仅 `all` 通过 `prepare=run.prepare`（`bind(request, best=select.primary)`）把主向量 W 的选择从 `engine.best` 换为原生堆；`als`/`dynamic`/`base` 的 `prepare=request`，主向量 W 保持 `engine.best`，`dynamic` 的 16384/64/8 规则只经 `Dispatch.pick` 作用于辅助向量，不作用于 W（W 长度固定 10000，也小于 16384）。`all` 在 ST 上也使用主向量堆，因此不能把 `all` 的收益只归因于 ST 辅助路径；`als` 相对 `base` 只改变辅助 S 选择，不改变主向量 W 的 `best` 选择。这些更正不改变 withS 人数、区间与“第二窗区间跨零”的数值结论。
- 新增反例（见 §7）：`independent_dispatch.check_sources` 锁定 `exact.py` 的 `if ok.any():` 位于 `reduce(e.ease...)` 与 `best(z)` 之前且 `reduce` 只出现一次、`else` 空分支存在、`selector.py` 从 `exact` 导入 `request`、`dispatch.py` 的 W 形状与 only-all 注释、`adaptive/engine.py` 同款守卫；同时要求本文件含“W 是 EASE 全库主向量”“S 是 Signed ALS”“不是所有 12,841 个请求都执行 W 选择”并禁止旧错句。对应 8 个篡改负例（守卫改回 `if True:`、提前无条件 `reduce`、删空分支、改 selector 导入、改 dispatch 注释、改 engine 守卫、把文档 W 改回 S 主向量、在文档注入旧句子）均必须被 `ValueError` 捕获。

## 5. 只读保护、共享对象与桥接并发

- `freeze(e)` 遍历 `(e, e.d, e.d.seen, e.tag, e.prof, e.post)` 的 `vars` 中 ndarray，逐个设 `x.flags.writeable = False` 并收集引用；`dispatch_bench` 在开始冻结、结束断言 `all(not x.flags.writeable for x in arrays)`，`paired.log` 两窗 `FROZEN 32` 与最终断言一致。`FROZEN` 是“数组引用条目数”，并非唯一数组个数；“不能保证原生代码无法写内存”已在报告声明；`test_dispatch.py` 的只读测试验证 Python 下标写会抛 `ValueError`，未验证原生指针或重新打开 `writeable` 的路径。
- `Dispatch` 四臂共享 `run.raw.e/models/cols`、`run.s`（`Stream`，无可变调用状态）与 `run.select`（`Selector(verify=False)`；`verify=True` 的 `count` 列表不是原子计数器，且会增加核验开销）；`dispatch_bench` 顺序执行，不并发调用共享引擎。`freeze` 不冻结每次 `aux` 返回的新数组，但计时路径不共享它们。
- 桥接部分（`bridge.py`/`bridge_check.py`，日志证据位于 `28-replay` 的 `bridge.log`/`guard_archive.log`）：`DisplayWorker` 每实例独立 `Dispatch`、`Stream(root)`、`Selector(root, verify=False)` 与 `lgb.Booster`，仅共享只读评分索引；`bridge_check` 用 4 线程、`Barrier(4)`、每槽 4 个 worker 轮换，逐项 `equal(x, y[i, y[i]>0])`，结束要求 `n == d.n*len(MODES)` 且数组仍不可写。28-replay 的 `bridge.log` 为 `BRIDGE 70 6299 25196 32` / `BRIDGE 80 6542 26168 32`（合计 51,364 次调用），与 26-paired 静态口径一致；本审查未执行该脚本。

## 6. 质量、逐项等价与版本证据

- 四臂同用户逐项等价：`equal(z, ref)` 比较 `shape/dtype/bytes`，对每用户四臂的有序输出逐字节相同；`assert b == a` 比较动作；`np.testing.assert_array_equal(results[i, :10], arms["top"][i, ACTIONS.index(a)])` 与本轮批量前十比对；每窗 512 子样本再用原 `Live`（`v.raw.act`）和动态审计引擎独立重算（`check(i)`，同时 `equal(z, ref)`、`assert a == b`，并核对动态辅助选择 `equal(ids, compact(z))`）。`QUALITY` 行与 `select/time.log` 逐字一致，路由人数与 `ARM` 一致，支持“输入/动作/输出未变、差异只在选择实现”的结论。
- `reference.log`：`POOL 50 42 5151 514000 1321252 ...`、`POOL 70 ... union 1534463`、`POOL 80 ... union 1647261`；`MODEL 70/80` 的 `pred_diff=0, top_diff=0`；`REFERENCE` A/B/C 分数齐全。`batch_probe.FROZEN` 旧冻结值经独立推导，与 `REFERENCE` 差值超过 `1e-7` 的恰为 `70-B, 70-C, 80-B, 80-C`，与 `guard.log` 的 `FROZEN HOLD 70-B 70-C 80-B 80-C` 一致；`CURRENT OK` 与 `display_guard` 的 6 项测试一致。
- `display.json`：`schema=1`、`seed=42`，15 个文件条目（`roles/prices.txt`、`work/ad/full.txt`、`work/dispatch/cross.txt` 与 50/70/80 各 4 个 `.npy`）和 `windows` 的 70/80 两个 64 位十六进制签名；结构校验通过。快照没有 `work/`，所以“哈希与当前产物一致”的实际重算属于未验证范围。
- `build.log`：g++ 14.2.0-19、x86_64、AMD EPYC 9V74 80-Core、Python 3.12.16 / NumPy 2.3.5 / LightGBM 4.6.0；两条 `g++ -shared -fPIC -O3 -std=c++17 -ffp-contract=off -fno-fast-math` 命令；`stability/stream.cpp`、`select100.cpp` 的 SHA-256 与当前快照字节一致；`work/dispatch/*.so` 仅验证哈希格式，无法重算。`tests.log` 两项各 `Ran 5 tests OK`；`guard.log` `Ran 6 tests OK`；与 `test_select100.py`/`test_dispatch.py`/`test_display_guard.py` 的测试方法计数一致。
- **版本证据固定建议（供集成前落盘）**：把以下内容作为一次集成快照的只追加清单保存，而不是覆盖旧文件：① 分支与 commit/tree SHA（24/26/27/28 的完整值）；② `stability/*.py`、`stream.cpp`、`select100.cpp` 的 SHA-256；③ `build.log` 的完整编译器版本/命令/架构/CPU 与 `.so` 哈希；④ `evidence/dispatch/display.json` 的 15 文件哈希与 2 窗口签名；⑤ `reference.log` 的 `POOL/MODEL/REFERENCE` 行；⑥ 本审计的 `independent_dispatch.py` 与测试输出。任何旧 P4 数据目录只能通过 `display_guard check` 对照的 `display.json` 认领，不能用旧 `batch_probe.FROZEN` 或旧 `work/` 产物替换当前候选；`frozen_status` 目前是“报告 HOLD”而非硬失败，应保留其输出并在新清单中显式写明 `70-B/70-C/80-B/80-C` 是旧批处理冻结值与重建参考的差异，不是新错误的豁免。

## 7. 独立检查脚本与负例

- 新增文件（位于独立分支 `stability/deepseek-dispatch`）：
  - `stability/independent_dispatch.py`：纯标准库聚合审计，读取 `DISPATCH.md`、`DISPATCH-PLAN.md`、`evidence/dispatch/{paired,reference,guard,tests,build}.log`、`display.json`、`evidence/select/time.log` 与源码，重算四臂/PAIR/样本/质量/版本/哈希并校验报告句子。
  - `stability/test_deepseek_dispatch.py`：2 个正向测试 + 61 个篡改负例，覆盖报告数字与句子、`paired.log` OBS/PAIR/SAMPLE/QUALITY/CHECK/FROZEN、`select/time.log` 交叉核对、`reference.log`、`display.json`、`build.log`、`guard.log`、W/S 命名与 `ok.any()` 源码守卫及 8 个对应篡改负例、测试计数。
- 运行方式：`python3 stability/independent_dispatch.py`（当前快照 exit 0，输出包含 `windows=[70,80]`、`obs_rows=60`、`pair_rows=84`、`formal_requests=51364`、`frozen_drift=["70-B","70-C","80-B","80-C"]`、`display_files=15`）；`python3 stability/test_deepseek_dispatch.py` → `Ran 63 tests ... OK`。
- 负例对每条守卫都要求 `ValueError` 且错误消息匹配；篡改只有被对应检查捕获才算通过（例如改动一个 OBS CPU 会触发 PAIR 算术错误，改动 `FROZEN 80 32→31` 触发 `FROZEN count 80`，改动 `select/time.log` 路由人数触发 `select ARM count`）。

## 8. 未验证范围

- 未运行 `dispatch_run.sh`、`dispatch_bench.py`、`bridge_check.py`，未重新编译 `.so`，未重算 `work/` 文件哈希；无法独立确认实际运行耗时、两台/多线程行为、`.so` 二进制与源码编译一致性、模型预测与候选数组的实际字节（仅能核对日志声明与源码控制流）。
- 未读取私有 seed42 数据或 t90；未修改 `main`、未开 PR、未合并；所有复核基于上述两个快照与 `28-replay` 的日志/文档静态内容。

## 9. 引擎接入意见

按 `DISPATCH-PLAN.md` 的接入候选标准，`all` 两窗 CPU 区间上界均低于零且 p95 未恶化，建议按“下一步集成候选、保留原选择器作对照和回退”推进，但不把它表述为超过 5% 的发布收益，也不把 `als`/`dynamic` 设为默认。集成前先使用修订后的口径文字（`withS` 仅指辅助 S 路径；W 是 EASE 全库主向量、`exact.request` 仅在 `ok.any()` 后才计算并选择 W，不是所有 12,841 个请求都执行 W 选择；`als`/`dynamic` 不覆盖主向量 W，主向量仅 `all` 切换），并固定上述版本证据清单，避免旧 P4 数据或旧冻结分数被误当新结果替换。
