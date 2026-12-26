# 历史存档、桥接与旧页面可见范围独立审计（archive）

审查对象：`stability/27-archive` @ `e56244bbdd4992b53699a22c091415aef4a0c5af` 与 `stability/28-replay` @ `0d402afffde86ab851f4453f65e3760a27db9499`（后者包含 27 的全部内容）。对照 `BRIDGE.md`、`tag_order.py`、`tag_influence.py`、`archive_check.py`、`archive_guard.py`、`display_guard.py`、`bridge.py`、`bridge_check.py`、`bridge_reference.py`、`legacy_check.py`、`visible_drift.py`、`ease_threads.py` 及 `evidence/dispatch/` 全部聚合证据做独立复核。

本次为**静态源码审查与纯标准库聚合复核**：本机无私有 seed42 数据、原 MovieLab-P4.html、`work/` 归档产物、NumPy/LightGBM/g++/Spark 环境，未执行 `tag_order.py`、`tag_influence.py`、`archive_check.py`、`archive_guard.py`、`legacy_check.py`、`visible_drift.py`、`ease_threads.py`、`bridge_check.py` 或 `legacy_replay.sh`，未重算任何模型、矩阵分解、HTML 数据或文件哈希。以下“已验证”仅指源码文本一致与聚合日志的算术/归属关系成立；实际运行结果以工作分支日志为准。

## 结论摘要

- 独立聚合脚本与 82 项测试（2 正向 + 80 篡改负例）全部通过。`BRIDGE.md` 的旧冻结/重建对照表、跨版本漂移表、三位一体扰动表、旧页面比较表与对应日志逐格一致；所有派生句子均由日志数值重新生成后核对。
- 确认旧页面可认证分母是 **t80 的 6,542 个用户**（按记录顺序与 `reference80.npz` 的 `uid` 严格逐项相等）；旧页面只保存 A 前 30、B 前 30、C 前 10，**没有 t70 逐人列表，也没有 A/B 完整百位**，因此 6,542 只是旧页面可见范围的用户分母，不能把它说成两窗全部榜单或 A/B 完整百位的认证。
- 确认“均值相同但榜单有变”：批量算术重建恢复旧 A/B/C 六个 NDCG 冻结值后，可见名次仍显示 A/B 有变化（`ARCHIVE legacy` 与 `ARCHIVE restored_both` 相同：A 前十/前三十/首位=1/7/0，B=0/5/0，C=0/0/0），因此不能只看均值是否对齐就认定旧页面已完全对齐。
- 确认归因边界：页面保留的 256,685 个用户×电影组合全部存在于重建候选中（`VISIBLE 6542 256685 0`）；四路可见名次中 D90、ALS（Signed42）、标签均为 0 差异，EASE（Half365）有 32 个名次差异、涉及 27 人。27 人中有 6 人属于 A 前三十变化者、4 人属于 B 前三十变化者；A、B 各有 1 位变化者的四路可见名次全部无变化（`UNEXPLAINED 1 1`）。页面没有保存全部落选项，**不能把全部 A/B 残差归因于 EASE，也不能把两组人数简单相加**。
- 线程复用诊断：`TARGET 27`；1 线程矩阵摘要不同且仍差 26 处，2/3/4/8 线程摘要相同且均差 32 处，没有任何一档消除差异；未出现 `CONFIRM`。线程上限不等于实际并行度，也不能据此反推旧机器指令集或原始线程配置。
- 版本隔离：旧版指纹 `archive.json`（A/B 前 30 与 C 前 10，3 个 64 位哈希）与研究版 `display.json`（15 个文件哈希 + 2 个窗口签名）结构分离、互不覆盖；`guard.log` 对研究版 `CURRENT OK` 并报 `FROZEN HOLD 70-B 70-C 80-B 80-C`；`guard_archive.log` 的 5 项指纹测试通过并保留预期拒绝 `ValueError: ordered list mismatch A B C`。

## 1. 标签顺序与三对照（`order.log` / `influence.log`）

`tag_order.py` 用相同权重复制未排序画像、再 `sort_indices()`，并断言排序后的 `data/indices/indptr` 与运行索引 `e.prof` 逐项相等；日志 `PROFILE 5151 False True` 对应 t50 用户数 5151、未排序 profile `has_sorted_indices=False`、排序后为 `True`。三组 `ORDER`（未排序对排序、排序对实时、未排序对实时）：

- `ORDER 0 7 4 1`：7 个位置不同、4 人受影响、1 人换片（集合变化）。
- `ORDER 1 4 2 0`：4 个位置不同、2 人受影响、0 人换片（仅顺序变化）。
- `ORDER 2 11 6 1`：11 个位置不同、6 人受影响、1 人换片。
- 三组满足加和关系：位置 `7+4=11`、人数 `4+2=6`、集合 `1+0=1`，与 `BRIDGE.md` 的“排序前后产生 7 个不同位置，涉及 4 人，1 人换片……还有 4 个位置不同，涉及 2 人，均只改变次序”一致。

`tag_influence.py` 先在训练标签榜上区分三类变动并校验 `changed.sum()==6`、`swap.sum()==1`、`(a[swap]!=b[swap]).sum()==1`：

| 编辑 | 用户数 | 元素差异 | `Window` 建设行数（并集） | 说明 |
|---|---:|---:|---:|---|
| one（只换一位用户的一个候选位） | 1 | 1 | 1,321,253 | 集合变化，多出 1 行 |
| order（只换另外五位用户的十个顺序位置） | 5 | 10 | 1,321,252 | 集合不变 |
| both（两项合用） | 6 | 11 | 1,321,253 | 1+5=6、1+10=11 |

`influence.log` 的三次 `POOL 50` 并集与 `EDIT` 行逐一对应：one/both 为 1,321,253，order 为 1,321,252；`POOL 70/80` 的 `n` 与并集分别等于 6299 / 1534463 与 6542 / 1647261。四组 **IMPACT**（每窗 one/order/both × B/C，共 12 行）核对如下：

- order（只改顺序）两窗 B、C 的“有序变化/集合变化/首位变化”全部为 0，NDCG@10 与重建参照 `REFERENCE` 的对应值在 8 位小数上相等（t70 B .17699742、C .17833336；t80 B .18026245、C .18062093）。
- one 与 both 的 B、C 四项（有序、集合、首位、NDCG）逐项相同；`RESIDUAL 70/80 B/C` 全为 0，对应“只换一个候选位与两项合用所得 B、C 前十逐人一致”。
- one/both 的 NDCG 恢复旧冻结值（与 `batch_probe.FROZEN` 差 ≤1e-7）：t70 B .17685872/C .17832782，t80 B .17932316/C .18015855。
- 具体到 t80 的 C：5961 人前十有序列表改变，2693 人至少换一部电影，897 人首位变化，NDCG@10 从 .18062093 变为 .18015855（平均差 0.00046238 < .0005）；t70 的 C 从 .17833336 变为 .17832782，2809 人前十集合改变。

限制：单个候选位可同时改变并集大小、分组和特征，这不是对单一树节点的因果定位；也不能推断随机删除一条记录会得到同样结果。日志支持“足以复现旧冻结值的一个边界机制”，不支持把榜单变化全部视为伤害。

## 2. 两种基线、批量算术与旧页面比较（`probe.log` / `archive.log` / `legacy.log` / `visible.log`）

- `probe.log` 的 `DRIFT`（不同位置/有变化用户/集合有变化用户）按 `t50/t70/t80` 与 `W=Half365, D90, ALS=Signed42, 标签=Tags` 核对：t50 仅 Tags 11/6/1；t70 D90 7/2/0、Tags 44/22/0；t80 D90 54/4/0、Tags 32/16/1；其余均为 0/0/0，与 `BRIDGE.md` 表一致。`legacy.log` 的 t50/t80 `LEGACY` 行与 `probe.log` 同样两张表逐行相等。
- `TRAIN_SET batch 1321253` 与 `POOL 50 ... union 1321253` 一致；`TRANSFER` 的两窗 `batch_live` 与 `batch_batch` 四条记录均与 `FROZEN` 在 1e-7 内相等且 `match=1`（旧 A/B/C 冻结值恢复），这支持“批量重建 + 两种验证候选组合均可恢复旧七位小数”，但日志没有直接给出这两条路径彼此逐用户前十比较的明细。
- `legacy.log` 的 `POOL 50` 并集为 1,321,253（与第一轮旧记录一致；当前实时重算为 1,321,252）；`MATCH C` 表示旧版 `archive.json` 只有 C 指纹与重放相同；`METRIC A/B/C` 等于旧冻结值（0.1684252 / 0.1793232 / 0.1801586）。`legacy_check.py` 在 `actual != expected` 时抛出 `archived visible lists differ`，所以按设计退出非零，日志的 `MATCH C` 与预期拒绝必须同时保留。
- `archive.log` 的 15 行 `ARCHIVE`（构建方式×策略×深度）分母全部为 6542，三张构建方式的用户级结果：

| 构建方式 | A 前十 | A 前三十 | B 前十 | B 前三十 | C 前十 |
|---|---:|---:|---:|---:|---:|
| current（实时训练/验证候选） | 1 | 7 | 6437 | 6533 | 5961 |
| restored_train（仅恢复 t50 标签遍历次序后重训） | 1 | 7 | 1 | 6 | 0 |
| restored_both（再模拟 t80 批量算术，复用当前索引） | 1 | 7 | 0 | 5 | 0 |

（每格为“有序差异用户数”；更多字段见日志：例如 current B30 集合变化 5624、首位变化 897；restored_train B30 集合 1、首位 0；restored_both A30 集合 1、首位 0。）`visible.log` 的 `ARCHIVE legacy` 五行与 `restored_both` 逐项相等；`legacy.log` 的 `LEGACY` t80 行与 `probe.log` DRIFT t80 逐行相等；`archive.log` 内嵌的 `DRIFT 80` 行也与 `probe.log` 一致。
- 对照表的行由日志生成并写入 `BRIDGE.md`：旧冻结/重建 NDCG 表 6 行（旧 A 两窗在 1e-7 内，B/C 超出；`REFERENCE` 的 Recall 与覆盖也逐项核对）、跨版本漂移表 3 行、单位置/五顺序/合用 4 行、旧页面比较表 3 行。

## 3. 旧页面可认证范围与 6,542 分母

- `archive_check.py` 只读取 `MovieLab-P4.html` 内 `<script id="data" ...>` 的 base64+gzip JSON，不执行页面脚本（源码无 `subprocess/exec/eval`）；它先把页面 `profiles` 的用户 ID 序列与 `reference80.npz` 的 `uid` 逐项断言相等，再按记录名次仅还原 A 的 1..30、B 的 1..30、C 的 1..10（空位 −1）。`archive_guard.py` 的 `signature` 固定 `n=6542` 且对 `uid` 与 `A[:, :30], B[:, :30], C[:, :10]` 做 `<i8` 字节 SHA-256；`test_archive_guard.py` 的 `test_hidden` 改动 A 第 31 位仍通过，`test_visible` 改动 A 第 30 位、`test_swap` 改 C、`test_stale_uid` 改 uid、`test_truncated` 改形状均按预期失败，说明**指纹只认证页面可见前缀**。
- 分母推导链：`paired.log` 的 t80 `QUALITY` 与 `POOL 80` 为 6542；`bridge.log` 第二窗 n=6542 且 26,168=6542×4；`archive.log` 全部 15 行 `ARCHIVE` 的 n=6542；`visible.log` 的 `VISIBLE 6542 ...` 与 `guard_archive.log` 的测试 uid 均按 6542；`BRIDGE.md` 明确“旧页面没有 t70 逐人列表，也没有 A/B 完整百位，不能认证那些位置”。因此：t70 没有旧页面逐人榜单可核；A/B 的第 31–100 位没有旧页面逐人证据；C 只有前十可核。
- 旧版指纹与重建研究版分离：`archive.json` 顶层仅 `A/B/C` 三个 64 位十六进制值；`display.json` 顶层为 `schema=1, seed=42, files(15), windows{70,80}`，二者顶层键集合不相交，不能互相覆盖。`guard_archive.log` 的 `Ran 5 tests OK` 与预期 `ValueError: ordered list mismatch A B C` 说明对当前研究版执行旧版指纹核对应失败（A/B/C 都不等于旧页面指纹）；`legacy.log` 的 `MATCH C` 则说明旧批处理重放只恢复 C，A/B 不可假称匹配。

## 4. 可见名次归因边界与线程复用

- `visible_drift.py` 读取页面压缩数据（同样只读、不执行脚本），在原批处理 t80 候选上使用归档模型比较 A/B/C 与页面可见列表；`VISIBLE 6542 256685 0` 表示页面 6,542 份 profiles 的 A/B 并集共 256,685 个用户×电影条目**全部**能在重建候选中找到（`missing=0`），不是“重建候选总数”，也不是 6,542×100 全量。
- 按页面保留的四路名次比较：`CHANNEL Half365 32 27 6 4`（EASE/W 有 32 个名次条目差异、涉及 27 人；其中 6 人属于 A 前三十变化者、4 人属于 B 前三十变化者），`D90/Signed42/Tags` 均为 `0 0 0 0`；`UNEXPLAINED 1 1`（A 的 7 位前三十变化者中有 1 人、B 的 5 位中有 1 人在四路可见名次上全部无变化）。因此 A 的 7 = 6+1，B 的 5 = 4+1，与日志守恒；但 A 变化者与 B 变化者之间的重叠人数、剩余不可解释者的原因都不能由现有聚合日志确定，页面又没有保存全部落选项，不能把残差全部归因于 EASE，也不能把 6 与 4 简单相加当作全体变化人数。
- 线程复用：`threads.log` 的 `TARGET 27` 等于可见 EASE 差异人数；在复用同一份 t80 共现矩阵并只改变 `threadpool_limits(limits=n, user_api="blas")` 的实验中，1 线程摘要 `52c121c4...` 仍差 26 处；2/3/4/8 线程摘要同为 `eb5aa604...` 均差 32 处（32 恰好等于可见 Half365 差异条目数）；全部 misses>0，日志无 `CONFIRM`。源码只在 `misses == 0` 时才输出 `CONFIRM` 并保存替代 `Half365.npy`，因此本轮没有用该样本选择模型；`BRIDGE.md` 也声明限制的是线程上限、不代表实际并行度，不能反推旧机器 ISA 或原始线程配置。

## 5. 桥接、只读保护与构建证据

- `bridge.log`：`BRIDGE 70 6299 25196 32` 与 `BRIDGE 80 6542 26168 32` 与 `paired.log` 的 QUALITY 人数、`FROZEN 32` 数组引用数及 `bridge_check.py` 的 `n == d.n*len(MODES)`、4 线程/`Barrier(4)`/每槽 4 个 `DisplayWorker`、每线程独立 `Stream`/`Selector(verify=False)`/`Booster` 口径一致；两窗调用合计 `25,196+26,168=51,364`。`BRIDGE.md` 声明 32 个数组的 Python 只读标记不能防 C++ 越界写入，本次静态核对 `freeze` 的确只设 ndarray `writeable=False`。
- `bridge_reference.py` 记录 `MODEL 70/80` 的预测差与 top 差均为 0（本次训练模型与 `work/ad/full.txt` 旧模型在同特征上预测一致），并生成 `reference.log` 的 A/B/C 六行；`display_guard.py` 以 `display.json` 核对研究版文件指纹并输出 `CURRENT OK`，再用 `batch_probe.FROZEN` 比较 `reference.log`，独立推导出漂移恰为 `70-B, 70-C, 80-B, 80-C`，与 `guard.log` 的 `FROZEN HOLD` 一致。
- `build.log` 的 `stream.cpp`/`select100.cpp` SHA-256 与当前快照字节相等，`tests.log` 两项 5 测试 OK，`guard.log` 6 项测试 OK，`guard_archive.log` 5 项测试 OK + 预期拒绝；`.so` 哈希只核对格式，因快照无 `work/` 无法重算。

## 6. 版本隔离与兼容建议（独立意见）

1. **旧版默认只读、升级显式切换**：模型文件、时间窗、电影字典、召回算法、浮点归约方式（批处理 vs 流式）、标签画像索引顺序、名额规则、输出指纹必须一起登记为版本；展示 C 与研究 Sticky 分开命名，选择器只是执行参数。无新版本证据时继续读旧版，禁止修改名次、放宽阈值、复制存档榜单或更新预期指纹来消除差异。
2. **旧页面只认证可见前缀**：保留 `archive_guard.py` 的 `k=(30,30,10)` 指纹与 `archive.json`；若未来需要 A/B 第 31–100 位的认证，必须新版页面格式保存完整列表后新增指纹，不能回溯声称旧页面可认证未存储部分。`legacy_check.py` 与 `archive_guard.py check` 的预期非零结果应作为回归基线保留，不能用当前研究版覆盖 `archive.json` 或把 `guard_archive.log` 的 ValueError 当成测试失败。
3. **两套指纹永不互相覆盖**：`archive.json`（旧页 A30/B30/C10）与 `display.json`（研究版 15 个输入/模型文件哈希 + 70/80 两个窗口 `uid/a100/b100/c10` 签名）分开存放；`display_guard` 的 `CURRENT OK` 与 `FROZEN HOLD` 只作检测，不能当作自动升级授权。建议额外只追加一份环境清单：commit/tree SHA、源码与 `.so` SHA-256、编译器/BLAS 版本、线程环境（`OPENBLAS/OMP/MKL_NUM_THREADS=1`）、CPU 型号、旧 HTML 的 SHA-256（不存原页面与用户级数据）、`paired.log`/`reference.log`/`archive.json`/`display.json` 摘要。
4. **历史兼容模式 vs 新版本**：统一引擎接入前先把“历史兼容模式（复现旧批处理/旧页面）”与“显式升级的新版本”分成两个命名入口；新版本必须同时比较批量基准、同版本逐请求输出与旧产品可见列表，并单独审查模型变化的受影响人数、负翻转、分组质量与成本。本轮的旧页面残差（A/B 可见列表未全对齐、线程复现差异）在无新证据前不应被包装成已对齐。
5. **线程与跨机**：固定 BLAS 线程设置与版本只能固定本机本环境，换机器/ARM64/进程隔离前需重新做矩阵摘要与可见名次诊断；不要把 `T1..T8` 结果外推为线上吞吐。

## 7. 独立脚本、负例与未验证范围

- 新增文件（独立分支 `stability/deepseek-archive`）：`stability/independent_archive.py` 读取 `BRIDGE.md`、`evidence/dispatch/{order,influence,archive,visible,legacy,threads,probe,bridge,guard,guard_archive,tests,build,reference,paired}.log`、`archive.json`、`display.json` 与相关源码，重算全部表格/句子/分母/指纹/哈希并做源码守卫；`stability/test_deepseek_archive.py` 含 2 正向 + 80 篡改负例，覆盖 BRIDGE 表格与句子、六个日志、旧版指纹、`reference.log`、`display.json`、`build.log`、`guard.log`/`guard_archive.log`、源码守卫与测试计数。
- 运行：`python3 stability/independent_archive.py` 退出 0，摘要显示 `profile.n=5151`、`orders={0:[7,4,1],1:[4,2,0],2:[11,6,1]}`、`impact_rows=12`、`residual_rows=4`、`archive_rows=15`、`visible={users:6542,items:256685,missing:0}`、`unexplained=[1,1]`、`legacy_match=["C"]`、`threads.misses={1:26,2:32,3:32,4:32,8:32}`、`bridge.calls=25196/26168`、`frozen_drift=[70-B,70-C,80-B,80-C]`；`python3 stability/test_deepseek_archive.py` → `Ran 82 tests ... OK`。
- 未验证范围：未运行任何需私有数据/原页面/NumPy/LightGBM/g++/Spark 的脚本，未重算 HTML 解压内容、用户级榜单、矩阵分解/求逆、模型预测或 `.so`/`work` 哈希；没有原页面与用户级数据，无法独立验证 `VISIBLE` 的 256,685 条目数是否等于页面实际条目、无法验证 `UNEXPLAINED` 中两位用户的具体成因、无法验证 `threads.log` 的矩阵摘要对应哪一版 BLAS 机器；`probe.log` 声称“全部标签行重建与只换一位重建前十一致”在现有日志中没有直接的逐用户两两比较行，仅有两条路径都恢复旧冻结 NDCG 与 `MATCH`/`RESIDUAL` 间接支持；`BRIDGE.md` 对脚本计量后修正闭包/文档字符串的叙述无法在无原始版本时逐字节验证。未读 t90、未改 `main`、未开 PR、未合并。
