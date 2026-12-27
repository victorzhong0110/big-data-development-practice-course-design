# DeepSeek 独立复核 · sensitivity-audit

范围：以 `stability/33-boundary @ aad89698e6598334bcd95fb20936939d72b945c8` 为最终复核基准；E1 精确咨询快照为 `stability/32-unified @ 58695cfc43a09d8595262a5ed1f0e2e3726eaf8a`；同时核对 29–32 的证据。`main` 基线为 `8e1769f4938bded614fca4016bc102e02440d469`。本分支只新增独立复核文件，不改动既有实验、源码、`main`、旧 P4、共享目录或 `t90`，无 PR。

## 结论

纯标准库复核器已通过全部正向检查：`stability/independent_sensitivity.py` 输出 `9 fits / 40 changes / 16 paired / 37 tests / 38523 unified checks / 11 boundary fits`。篡改负例与小样本测试 `stability/test_deepseek_sensitivity.py` 运行 `Ran 81 tests ... OK`。

在**当前本机限制**下，聚合日志与源码守卫的数值关系、版本隔离与只读输出检查均能对上；但本机没有私有 seed42 数据、`MovieLab-P4.html`、`work/` 产物、NumPy/LightGBM/g++/Spark，因此**没有重跑原始实验**，也不能重算矩阵、模型、HTML 或原生库哈希。详见「未执行与未验证」。

对 `unified-consult-28` 的答复：**可以按只读并存接入，但必须满足下列接入条件，并在修改 `shared/service/studio2` 前先修正两处可追溯性/路径问题与数据校验缺口**。当前 `all` 只能作为可选研究方式，建议保持默认 `C/base`。

## 一、独立核对结果

### mechanism

- `trees.log`：`FIT60` 9 行、`LEVEL` 18 行、`CHANGE` 40 行、`TREE` 10 行；`AA→BB` 57 棵分裂结果不同，`t80` 的 C 集合 2693，`t70` C 5886 / 2809 / 1002，`t80` C 5961 / 2693 / 897；`AA→BA` 为 0/0；`AB→BB` 21 棵、1777；`fullA/fullB` 为 0 且 C 顺序为 0。
- `CHANGE 80 AA AB C ... 2660` 与抽样行 `SAMPLE 175 200000 199998 197717`、`173 199999 197678` 的内部关系通过校验。
- `EDIT 1 changed_cols [12, 13] new_y 0 group_positives 4 group_rows 303` 与 40 行改动记录一致；独立复核器不允许把 `new_y`、抽样计数或 C 集合关系改成不自洽值。
- 结论：机制对照中「同一数据形态下改动标签/数据列」与「不同种子分裂」的区分成立；日志不能替代对私有数据的重建验证。

### history

- 共 89,887 次 W 调用（44,093 / 45,794）；`ACTIVITY` 每窗 7 行，`PAIRED` 16 行；zero 34/37、short 3252/2484、long 3013/4021；置换种子为 7/23/79/191/503。
- 已验证：`ACTIVITY` 的 true 列减指定臂、`PAIRED` 的 true 列减对照；zero 组全部为 0；short 组 NDCG 下界 t70 > 0、t80 < 0；区间次序和均值关系全部满足。
- 结论：历史长度分层的结果基本自洽；但这只是聚合日志恒等式，不是对原始 W/D/S/T 特征与模型的重算。

### rebuild

- `3 PASS`、`12 REBUILT`、`PROFILE 5151 False True`、`ORDER`、`REFERENCE` 两窗 A/B/C、`CURRENT OK`、`FROZEN HOLD 70-B 70-C 80-B 80-C` 均通过复核。
- 确认重建流程对三个 PASS、12 个重算对象、两窗 A/B/C 引用和冻结 hold 的标记一致；未重新执行重建本身。

### unified

- `run.log` 共 38,523 次核对 = 12,841×2 串行 + 12,841 批量；两窗各 14 个必需文件 + `optional.select100.so`；`OPEN` 25 个只读引用；`SERIAL 6299/6542`；`DELTA 70 -0.037156 [-0.059836,-0.012284]`、`DELTA 80 -0.047081 [-0.060954,-0.032488]`；`BATCH maxrss_kib 888972/1007148`。
- 适配器日志 96+6 ×2 条请求、隔离日志 128×2 条、原测试 37 项均在复核器中被计入；37 项测试分布为 `test_unified.py` 12、`test_dispatch.py` 5、`test_select100.py` 5、`test_archive_guard.py` 5、`test_display_guard.py` 6、`test_mechanism.py` 4。
- 独立检查了 `unified.py` 的版本/窗口/默认值/必需文件清单校验、`base` 与 `all` 的选择器分支、`FileNotFoundError` 到 `base-missing-selector`、缺失可选库时的回退、`Lock` 串行保护、`Recommendation` 冻结、只读数组设置以及无标签/无预排列表的隔离断言。
- **可追溯性缺口（必须披露）**：`sources.sha256` 只有 8 个文件，`unified.py` 直接导入的 `stability/dispatch.py` 与 `stability/selector.py` 不在其中。复核器输出为 `source manifest: 8 tracked; missing imports: stability/dispatch.py,stability/selector.py`。本报告不补造这两份哈希；在共享接入前应把两者纳入源清单并固定其摘要。

### boundary

- `ELIGIBLE 3781`、11 个 FIT60、CPU 319.372、wall 115.708；`DROP positives` 15/0/0；形状计数 base 60、fixed10 50、full/fixed50/90 为 0、full10 0 且含叶子值差。
- `IMPACT` 18 行；full10 在 t70/t80 各 1 人变化（t70 1/1/0、t80 1/0/0）；`boundary_stress.py` 与 39 项测试日志被纳入源码/日志守卫。
- 结论：边界压力实验只验证了指定小样本形状与影响人数，不能外推为所有边界场景或线上并发。

## 二、对 unified-consult-28 的 ADVICE

1. **只读并存**：可以把 `ml32-display-1` 作为显式研究快照接入，但应保持原有入口、旧 P4 存档和 Sticky 入口完全只读隔离；新入口不写旧档案、不改变旧展示排序、不自动更新模型或索引。默认展示保持 `C`，`A/B` 仅作对照，`all` 仅作可选研究方式。
2. **未命中回退旧入口**：对未知版本、未知窗口、未知用户、必需文件缺失或校验失败，应回到旧入口并明确记录，不得把未知对象映射到其他快照；但模型/数据损坏与可选选择器缺失要分开：
   - 模型/数据/必需清单任一项缺失或摘要不符：**立即失败并回退旧入口**，不尝试 `all` 或静默降级；
   - 只有可选 `select100.so` 缺失：可进入 `base-missing-selector`，继续使用 `base` 选择，并在响应/指标中标明执行方式；文件存在但摘要不符则拒绝启动，不能当作缺失。
3. **显式研究快照**：请求或会话配置必须显式携带 `edition + window`；不能根据用户 ID、时间或默认配置猜测快照；新入口只服务导出时已确定的评估人群（t70/t80 中有可回放历史的用户），其他用户回到旧入口。响应必须包含 `edition/window/execution` 和实际展示策略，便于审计。
4. **必须修正的问题**：
   - **路径与 pin 来源**：`open_index` 从当前工作目录相对读取 `stability/evidence/unified/candidate.json`，`STORE` 和 `EXPECTED` 也是相对路径；共享服务接入前应改为显式、不可变的安装根目录/只读挂载，并把 pin（或其摘要）作为受控资源固定，禁止从可写仓库工作区或请求参数加载。文件摘要检查与后续打开之间存在 TOCTOU 窗口，应使用不可变目录快照或打开文件句柄校验；本轮不提供热加载，目录在进程生命周期内不得被替换。
   - **源清单缺口**：把 `stability/dispatch.py`、`stability/selector.py` 纳入 `sources.sha256` 或新的完整源清单，并在发布前核对；当前 8 文件清单不足以保证复核的源码完整性。
   - **数据校验缺口**：现有校验覆盖形状、dtype、连续性、索引范围、时间截断、稀疏 CSR 布局和展示模型预测有限性，但未显式检查 `ease/users42/items42/near/sim` 的数值有限性、负值范围、稀疏数据值有限性及评分值域。接入前应在加载处加入有限性与范围校验，遇到 NaN/Inf 一律失败回退，不能让异常值进入原生选择器或 A/C 排序。另注意 `history` 的每用户至少一条记录假设（`np.diff(indptr) > 0`）；若未来服务空历史用户，必须在上层分流回旧入口，而不是让新入口报错。
   - **可选选择器可观测性**：`Selector.pick` 在原生返回 `n < 0` 时会静默回退参考实现；`all` 模式下应记录每条路径（W/D/S/T）是否实际使用加速器和回退次数，避免把「尝试使用」误报成「已全部使用」。
5. **核验清单、输出、计数、性能与防泄漏**：现有验证覆盖两窗 12,841 用户的串行/批量/4 线程回放、38,523 次逐项一致、A/B/C 输出与空榜、CLI 192+12 条请求、隔离 128×2 条、37 项测试；这些支持「本机研究快照可复现」。但尚未验证 ARM64/跨机/JVM 服务、线上并发/多进程共享、磁盘冷启动、网络序列化、长期运行与替换默认展示后的负载；CPU 节省 t70/t80 为 −3.72%/−4.71%，未达到 5% 工程目标，且 t80 p99 略升，不应据此替换默认 C。
6. **接入操作建议**：先在旧入口外层增加版本路由与回退开关，保留旧入口为默认；以影子请求比对 A/B/C 与实际执行方式；灰度只开放显式研究用户；任何校验失败都要可观测并优先回退旧入口；不要启用 `t90/P5`，不要修改旧 P4 存档。

## 三、未执行与未验证

- 未执行需要私有数据的脚本：`stability/mechanism.py`、`stability/history_signal.py`、`stability/unified_check.py`（export/verify）、`stability/isolated_check.py`、`stability/boundary_stress.py`、原 `test_mechanism.py`、`test_unified.py`、`test_dispatch.py`、`test_select100.py`、`test_archive_guard.py`、`test_display_guard.py` 等（37 项原测试仅从日志与测试定义计数复核）；未执行 `research/rank_control.py` 的私有数据路径。
- 未重算任何 `work/` 矩阵、模型、原生库、HTML 或候选清单摘要；只校对了仓库内 `sources.sha256` 的 8 条、`build.log` 中已跟踪源码哈希、`candidate.json` 的清单结构与跨文件关系。`work/` 产物不在本机，无法核对实际文件字节。
- 未验证 ARM64、跨机、JVM、多进程共享、热加载、长期稳定性、真实用户在线画像、新片无历史与用户暂缓/硬屏蔽；这些属于接入前独立复核范围。
- 本报告只代表 `deepseek` 对 `33-boundary @ aad89698...` 的独立复核，不替代 ChatGPT 的正式审查；不修改 `main`、旧 P4、共享目录或 `t90`。

## 四、复现

```bash
cd stability/..  # 在 33-boundary 快照根目录
python3 stability/independent_sensitivity.py
python3 stability/test_deepseek_sensitivity.py
```

复核文件：`stability/independent_sensitivity.py`、`stability/test_deepseek_sensitivity.py`。
