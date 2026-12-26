# 共享准备与全库扫描优化静态分析（回复 workload-status-27）

对象：`adaptive/engine.py`（271 行）、`adaptive/score.cpp`（51 行）、`roles/live.py`（113 行），并参照 `roles/pools.py`、`adaptive/tail.py`、`adaptive/ranking.py` 与 `stability/timing.py` 的调用方式。**只做静态分析，未修改任何路由源码，也未运行真实引擎或私有快照**；所有“可验证”指可以在合成小数据或 M4 上做的等价性测试。

约定：标量/特征逐位相等（`np.array_equal`、`equal_nan=True`）才算“不改变分数与名次”；仅“数学量相等”不够（f32/f64 加法不结合）。下文的“行号”均指 `7b7f587` 上的文件。

## A. 可共享的准备（同一请求 q 内，逐位相同）

### A1. 同一 q 的 ST 局部分数只算一次（`roles/live.py:65-75, 87-103`）

- `Live.act`：`ST/DST` 走 `local(q,key)`；`ALS*/D90_*/Tags*/P*` 都先算 `h = self.local(q)`（默认 key=`ST`，`mask=6`）；`calibrate()`（`live.py:106-120`）与 `stability/timing.py:bench` 的暖循环对同一个 `q` 连续调多个 `act`。同 q 下 `e.local(q, mask=6)` 的 aux（候选 q[5] 上 ALS+tags）+ ranks/z/ctx + lightgbm predict 重复执行。
- 可证明性：`e.local` 只读 q 与引擎数组并把新数组写进 features（`engine.py:226-271`）；`aux(ids=…)` 不跑全库 post 掩码；`rank` 只做 `predict(num_threads=1)` + `lexsort`（`live.py:59-63`）；`protect`/`merge` 返回新数组（`live.py:42-44`、`tail.py:13-18`）不原地改 h。故以“请求对象/q 的 id + key”缓存 `(ids, features, ranks)` 是等价的共享准备。
- 反例/边界：**不能按用户编号 `q[0]=i` 跨窗/跨批缓存**（换窗或索引重建后同一 i 的 `seen/ease/pick/near` 变了）；不能在共享结果上原地写（`protect(h, second)` 若改成原地切片就会污染缓存）；`local('ST')` 与 `local('DST')` 的 mask 分别为 6、7，features 的 near 列与 rank 列不同，**不得共用**。
- 必须的等价性测试：真实 M4 上对 N 个 q × 24 个动作，无缓存 vs 有缓存 `np.array_equal`（ids/features，含 dtype）；调用前后对 `q[0..6]`、`e.near/sim/user/item/tag/post/prof` 做字节或 `array_equal` 校验；断言 `local('ST')` 与 `local('DST')` 不同（防误共用）；空 q[5]（新用户无候选）返回空 ids。

### A2. 同一 q 的全库通道按“通道”缓存（`engine.py:137-176`, `live.py:77-85, 94-102`）

- `expand(q,key)` 用 `MASK[key]` ∈ {1(near),2(ALS),3(near+ALS),7(全)} 调 `e.aux(q, mask)`；`act` 的普通分支算 `extra = compact(e.aux(q, mask=1<<j)[j])`。同一个 q 上，PDS 与 DS、S 与 DS、ALS25 与 ALS40 都会重算同一通道。
- 可证明性：`aux` 的 post 处理按通道 `j` 做（`j==1`：~`valid`→−inf、user 全 0→全 −inf、`z<=0`→−inf、`z[seen]=`−inf；`j∈{0,2}`：`z<=0`→−inf、`z[seen]=`−inf；`engine.py:163-176`），与其它 bit 无关；`scan` 中每个通道的内部累加次序只依赖该通道自身（`score.cpp:12-50`）。post 步骤幂等（重复执行结果不变）。因此可一次 `aux(q, 7)` 缓存三路，或把多个臂请求的 mask 取并集一次计算；缓存键须为 `(id(q), frozenset(mask bits))`。
- 反例：`tag_scores(e, i, ids)`（`pools.py:37-39`）以空 q 调 `aux(ids, mask=4)` 做**查询模式**通道 4，与全库通道 4 在数学上是同一量，但**累加顺序不同**：全库 `for j(用户标签): for p(倒排): t[pi[p]] += values[j]*pv[p]`；查询 `for j(候选物品): for p(物品标签): t[j] += tags[ti[p]]*tv[p]`（`score.cpp:37-48`）。f32 加法不结合 ⇒ 不能用全库 t[ids] 代替 `tag_scores`（需逐位比较，预期存在 1 ulp 差）。
- 必须的等价性测试：合成小数组直接经 ctypes 调 `scan`，对每种 mask 单独调用 vs `mask=7` 后取子集，三路 `array_equal`；对合成 q 跑 `aux` + post 重复两次幂等；用“全库 t vs 查询 t”的 3+ 标签 postings 构造 f32 加序反例并断言两者不逐位相等（记录为拒绝共享）。

### A3. `wt` 惰性计算（`engine.py:100-107`）

- `request(i)` 无条件算 `wt = exp2((ts-ts.max())/(90*86400))`，但 `wt` 只在 `channels&1`（near 通道）被 `scan` 使用；`ST`（mask 6）不用 near。
- 等值性：把同一表达式移到 near 通道需要处（cache 进 q 或懒计算）结果逐位相同（exp2 同一 ufunc、同 dtype f64）。反例：若改在 score.cpp 用 float32 重算、或用整数除法截断、或对空 `like` 仍调 `ts.max()`（会抛 `ValueError`），就不再等价；若改变 q 的元组长度/索引，`pools.tag_scores` 的 `q[:4]` 与 `live` 里 `q[4]/q[5]` 都会错位。
- 测试：合成 `Engine`（或直接 monkeypatch numpy 数据）比较 `q[3]` 原值 vs 惰性值 `array_equal`，覆盖 like 为空、时间全相同、跨度 > 20 年（exp2 归一化下溢为 0）、时间戳乱序（`ts` 未排序，`ts.max()` 是最大值）。

### A4. 加载期一次性准备（窗口常量）

- `near` 行长度：`score.cpp:18` 每行以“遇到第一个 -1 停止”为有效长度；`work_probe.py:33` 已断言 `not ((near[:, :-1]<0) & (near[:, 1:]>=0))`（有效前缀 + 尾部 padding）。加载时用“首个 -1 位置”算 `near_len`，scan 用 `p < start + near_len[liked[h]]` 取代每步 `near[p]>=0` 检查，访存集合与累加序不变 → `d` 逐位相同。**反例**：行 `[5,-1,7]` 时 `count_nonzero>=0` 得 2，而 `while` 只走 1 项 → 错；所以必须用“首个 -1”并加断言，不能图省事用 count_nonzero（`work_probe.count_work` 的 degree 只是统计量，不保证这种行不在）。
- `invalid_idx = flatnonzero(~valid)`：把 `z[~valid]=-inf` 改为 `z[invalid_idx]=-inf`，写入下标集合相同（含 NaN 位置：valid 的 NaN 保持 NaN，invalid 的 NaN 被写成 −inf）；须对含 NaN/inf 的合成 z 做 `array_equal(equal_nan=True)`。
- `user_zero = ~self.user.any(1)`、`pp_len=np.diff(prof.indptr)`、`tp_len=np.diff(tag.indptr)` 等纯常量预算；其中 `user_zero` 必须与逐请求 `self.user[i].any()` 在 6542 行上逐位一致（含 +0.0/−0.0/极小非零：`any()` 对 −0.0 为 False、对 denormal 为 True，不要用 `sum()!=0` 近似）。
- 测试：全员比较 `near_len` 与 while 截断位置；`invalid_idx` 赋值 vs 布尔掩码赋值；`user_zero` vs `~user.any(1)`；行 perm 与列 dtype 断言（`engine.py:50-73` 已有 shape/dtype 断言，不重复造）。

### A5. 空通道/空输入短路

- `score.cpp` 通道 1：`nu==0`（like 为空）时仍会 `slots[query[j]]=j` 再归零；跳过整段并保持 slots 不变式，`d` 仍全 0 → 等价。通道 2：`user[i]` 全 0 → `s` 全 0，随后 `aux` 会把该列全置 −inf（`engine.py:169-170`）；可跳过点积但对输出仍写全 −inf。通道 4：`nt==0`（profile 空）→ 查询模式 t 全 0；全库不循环；可跳过，但**已用 tags 的清零不可省**（`score.cpp:44`），否则下次调用残留。
- 反例：若因为 `user_zero` 就跳过整个 `aux` 使返回数组长度不是 n（返回空），`full()`/`local()` 以全局列索引 `itemx[ids]`、`ranks` 会错位/越界；输出数组必须保持长度 n 与三列布局。
- 测试：构造 user 零向量/空 profile/like 空；对每通道比较短路 vs 不短路输出 `array_equal`；连续调用序列（query→full→query，不同 n 的两个 Engine 交替）后检查 thread_local `slots/tags` 恢复（可临时导出调试读取或再跑一次对照）。

## B. 全库扫描优化候选（需要逐位比较与 tie 测试）

### B1. 通道 2（ALS 全库 n×16 点积）循环交换/分块（`score.cpp:28-36`）

- 现状：per j 内 k=0..15 累加 f32，`s[j]=sum`。候选：把 `factors` 预转置为 (16,n)，`for k: for j: s[j] += user[k]*f[k][j]`，或对 j 分块做 cache 友好遍历。只要每个 j 的 k 顺序仍是 0..15 并且**禁用** `-ffast-math`/浮点收缩（FMA 与 mul+add 可差 1 ulp），`s` 逐位相同。
- 反例：用 BLAS `sgemv`/SGEMM、让编译器将乘加融合、或循环交换后重排加法，都会改变同一 j 的舍入 ⇒ 分数可差 ulp ⇒ `best()` 在并列/近并列处换人（见 B3）。`score.cpp` 当前函数签名要求 `const float* factors` 连续；转置需在 `Engine.__init__` 预备并保持原数组不动（旧指针被 `self.pointers` 等持有引用，不要原地改）。
- 测试：合成 user/factors（让两个 item 点积只差 1 ulp，及全等并列），新旧 `s` 逐位 `array_equal`；随机 1e4 组 k=16 向量，逐位相同；编译器 flags 固定（无 `-ffast-math`、`-ffp-contract=off`）并在测试里断言。

### B2. 只算“可见候选”列（eligible-only scan）（`engine.py:137-176`, `score.cpp:12-50`）

- 全库后处理把 `seen`、`~valid`、`z<=0` 置 −inf，所以理论上通道 1、2 可只对 `eligible=~seen & valid` 计算、其余直接 −inf，仍返回长度 n 的三列数组（`full/full-restrict` 不改）。通道 1、2 中每个 item 的累加只依赖自身列（loops 外层 h/j、p 顺序固定，跳过其它列不改变其加法顺序）⇒ 逐位相同。
- 反例 1：通道 4 不能改成“query=eligible”来省：两种模式的累加顺序不同（A2），f32 末位可能不同 → 可能换名次。
- 反例 2：通道 1 若把 `query=NULL` 改成 `query=eligible`，`score.cpp` 的 `slots` 映射只服务 eligible；数值对 eligible 可能相同，但 `aux` 返回形状变短，`full()` 的 `ranks`/`itemx[ids]` 与 `local()` 的行对齐全变 → 不是等价优化。只能保持“长度 n + 掩码 −inf”的形状，或做专门的列重映射 + 全链路测试。
- 反例 3：`if not self.user[i].any(): z[:] = -inf`（`engine.py:169-170`）是整列覆盖；eligible-only 若只写 eligible 列，会出现“user 全 0 但部分列不是 −inf”的差异（尤其当 z 未被全零初始化时）。
- 测试：合成 n≤64 的 Engine（near 有 −1 padding、valid 有空、seen 含重复与空、user 有全 0 行），比较 eligible-only 与旧 `aux(q, mask)` 输出逐位（含 −inf 位型与 NaN）；再比较 `full(q)` 返回 ids、features 逐位；用“先 query 模式后全库”的调用序验证 `slots/tags` 不串。

### B3. `best(z,k=100)` 的并列与 NaN 语义必须原样保留（`engine.py:21-32`）

- 现状：`edge=partition(z,-k)[-k]` → `ids=flatnonzero((z>=edge)&isfinite(z))` → `ids[argsort(-z[ids], stable)[:k]]`。阈值并列时取“下标最小的若干”，候选集合可 >k。改成 `argpartition`、`np.sort` 或 `heap` 不保序都会变名次。
- 反例：z 为 1000 个 1.0 → 现状返回 0..99；`argpartition(-z,k)[:k]` 返回任意下标 → top-100/曝光变。另一个：z 中 NaN ≥ k 时 partition 把 NaN 当最大 ⇒ edge=NaN ⇒ `z>=NaN` 全 False → 返回空；`compact(z)` 先 `isfinite` 过滤后 `best(z[ok])` 会返回有限项 ⇒ **`compact(z)` 与 `best(z)` 仅在无 NaN 时等价**（`pools.py:26-28`），不能无条件合并。
- 测试：z 全等、阈值处大量并列、含 ±inf、NaN（≥k 与 <k）、全负、长度 <k/空/1；`best(z)` 与基准实现逐位相同；`compact(z)` vs `best(z)` 的 NaN 用例记录为已知差异；`k` 边界 1/len(z)/大于 len(z)。

### B4. `full()/union()` 的排序与 rank（`engine.py:178-190`, `pools.py:31-36`）

- `union(pools)`：`ids=unique(concat(pools))`（升序），`ranks=searchsorted(ids,p)+arange(1,len(p)+1)`；`full(restrict=False)` 同一逻辑（先算 `ok` 再 `flatnonzero(ok)`）。可省 `ok` 成员检查的前提是每个 p 在 union 内且 pool 自身唯一（`best()` 保证）。**反例**：pool 含重复（`p=[3,3,5]`）时 `flatnonzero(ok)` 与 `arange(len(p))` 不同、ranks 会被后出现的占用；`restrict=True` 用 `sort(pools[0])` 不做 unique，若传入重复 ids 会 rank 错位（现有调用 q[5] 来自 best，唯一，但改法要 `assert`）。
- 反例：把 `np.unique` 换成 hash/保持拼接序去重会改变 ids 的列顺序 → `common`/`itemx[ids]`/`features` 的列顺序变 → 模型特征错位，不是等价优化。
- 测试：合成 pools 覆盖空、单元素、全等、交叉重复、乱序、长度 1..n，参考实现 vs 新实现 `ids/ranks` 的 `array_equal`；`full(restrict=True/False)` 输出的 ids、14/17 列 features 逐位；`shared` 的 `itemx[ids]` 与 `ranks` 对齐。

### B5. `local()` 的特征构造（`engine.py:226-271`）

- `for j: order=lexsort((ids, -x[:,j])); r[order,j]=1..n; if j!=1: r[x[:,j]<=0,j]=101`。tie-break 是 `ids` 升序（ids=q[5] 的全局 id，不保证有序）；改成 `argsort(-x)` 会在并列时换 rank；`<=0` 改 `<0` 会动 rank 101 的边界；j==1（ALS 列）**不**设 101 是既定语义（可能留给模型看到低分），不要统一化。
- `z=(x-x.mean(0))/(x.std(0)+1e-8)`：np.mean/std 默认 ddof=0 且 f32 累加；改成 ddof=1、`np.sqrt(var+1e-8)`、或用 float64 累加再转 f32 均可能改变 z（列方差极小/全等时尤甚）。
- `estimates`（num≠0 分支）：`above = len(ref) - searchsorted(sort(ref[:,j]), x[:,j], side="right")` —— `side="right"` 表示“ref 中严格大于 x 的数量”；改 `side="left"` 在 ref 有等于 x 的元素时差 1 → log1p 特征变。`allids=unique(r_[ids, refs]); raw=column_stack(aux(q, allids))[rev]` 与“分别 aux(q,ids)、aux(q,refs) 再拼”仅在 **ids 与 refs 不相交且各自唯一** 时等价（当前 refs 排除 seen、ids 是未见候选，所以成立）；若 ids 含重复或 refs 与 ids 相交，`unique` 的合并/重排会变行对齐 → 必须加 assert 与反例测试。
- 测试：构造 x 列全等/含 0/负数、ids 乱序且重复（反例分支）、len(ids)=0/1/10、ref 与 x 相等（side 测试）、num=0/128/1024、num>len(ref)；ranks/z/estimates 与基准 `array_equal`。

### B6. `Live.rank` 与模型输入（`live.py:59-63`）

- `np.lexsort((ids, -pred))[:100]`：pred 并列按 ids 升序取前 100；`len(ids)==0` 直接返回 ids。lightgbm `predict(num_threads=1)` 不是形式化保证但当前固定；候选优化只能是“同 x 同模型同一预测”，不得改列顺序、dtype（f32→f64）或模型文件。测试：同 x 两次 predict `array_equal`；100+ 并列 ids 的下标顺序；空 ids；`cols[key]` 顺序（`ranking.columns`）与训练时一致（`pools.py:run` 的 `features` 列布局）。

## C. 不是“等价优化”的候选（只能单独立项实验）

- **C1 跨臂/跨版本复用 `Engine.request(i)`**：`timing.bench` 每次 `one()` 都 `q=live.e.request(i)`（`timing.py:35-43`），主测要求“逐版本重新执行整个请求”；把 `request` 移出计时或按 i 缓存会改变测量协议（报告已声明主测口径），必须单独报告并重测，不能算等价优化。
- **C2 用全库通道 4 的 t 替代 `tag_scores`**：A2 的累加顺序反例；需专门位等价比对，未过之前不能共享。
- **C3 近似 top-k / 提前剪枝**：非等价（会掉候选/换名次），只能作为质量-成本实验。
- **C4 把 `unique(concat)` 换成 hash 无序去重**：列顺序变 → 特征变，非等价。
- **C5 f32→f64 累加、BLAS/FMA**：数值末位变，需单独的名次敏感度测试与报告。

## D. 必须通过的等价性测试清单（建议落成独立测试，合成数据即可，不依赖私有快照）

1. `test_aux_mask_channel_cache`：合成小数组经 ctypes 调 `scan`，mask ∈ {1,2,4,3,7} 单独 vs 合并且逐位 `array_equal(equal_nan=True)`；ids=NULL 与 query 两种模式；`q[1]=seen` 为空/非空。
2. `test_aux_post_idempotent_and_order`：post 掩码重复幂等；含 NaN/inf 的 z 上 `~valid`、`z<=0`、`z[seen]` 的赋值顺序等价；`invalid_idx` 写 vs 布尔掩码写。
3. `test_tag_order_reject`：3+ 标签 postings 的 f32 加序反例，断言“全库 t ≠ 查询 t”（或记录差异），阻止 C2。
4. `test_best_ties_nan`：全等/阈值并列/±inf/NaN≥k/NaN<k/空/len<k；`best` 与参考逐位；`compact` vs `best` 的 NaN 差异。
5. `test_als_order_bitwise`（若做 B1）：user/factors 合成近并列点积，旧/新 s 逐位；固定无 fast-math/无 FMA；1e4 随机组。
6. `test_eligible_only`（若做 B2）：n≤64 合成 Engine，全库 `aux`/`full` 与 eligible-only 逐位；含 user 零向量、空 seen、重复 seen。
7. `test_slots_tags_clean`：query/full 交替与不同 n 的两个 Engine 交替，确认 thread_local 无残留。
8. `test_lazy_wt`：惰性 `wt` 与原 `q[3]` 逐位；空 like、相同时间戳、20 年跨度。
9. `test_local_features`：lexsort tie、x<=0→101（j≠1）、j==1 不设 101、ddof=0 与 +1e-8 位置、side=right、ids/refs 不相交前提。
10. `test_union_full_dups`：pools 重复/空/乱序/单元素；`full(restrict)` 的 ids/features 与参考一致。
11. `test_live_memo`（需 M4 + 私有快照 + lightgbm）：同 q 全部 24 动作有/无缓存 `array_equal`；输入数组字节不变；`local('ST')` 与 `local('DST')` 不得共用；`Lexsort` tie 与空 ids。
12. `test_fuzz_equivalence`：固定种子合成 n∈[32,128]、m∈[0,n]、channels∈1..7、ids∈{None, query}，≥1e4 组对旧/新实现 `array_equal`，任何一字节差异即失败；任何优化先过此测试后再进入配对计时。

## E. 不能从公开材料验证

- 本机无私有 seed42 快照、无 `adaptive/score.so` 与 lightgbm 模型，上述均为静态分析 + 合成测试清单；未运行真实引擎对比、未测收益、未改路由源码。
- 真实子集规模（每用户 like 数、near 有效长度分布、profile 长度、seen 长度）只影响收益大小，不影响等价性论证；是否值得做需在 M4 上按同请求交错配对计时，并单列共享准备的收益。
