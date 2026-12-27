# 统一推荐引擎 · 第一版离线集成

[目标](../docs/discovery/README.md) · [验收脚本](unified_check.py) · [引擎](unified.py) · [本地适配器](recommend.py) · [固定清单](evidence/unified/candidate.json) · [实测日志](evidence/unified/run.log)

## 集成边界

当前版本名为 `ml32-display-1`。只提供 t70、t80 两个研究快照中具备可回放历史的用户。默认展示 C，A 和 B 供对照。旧 P4 继续使用其存档数据，不能用这个版本打开历史兼容模式。Sticky 仍使用原研究入口，未接入此处的展示策略。发布、正式测试、多机负载和新用户在线画像不在本轮认证内。

```mermaid
flowchart TD
    Train["Scala Spark MLlib 有符号 ALS"] --> Pack["导出索引和历史"]
    Other["EASE、ItemCF、时点标签"] --> Pack
    Pack --> Pin["校验版本和文件指纹"]
    Pin --> Read["读取只读索引"]
    Read --> Union["一个请求计算四路并集"]
    Union --> A["A 加权倒数名次"]
    Union --> B["B LambdaMART"]
    A --> C["C 保留前缀并去重补位"]
    B --> C
    A --> Output["本地响应"]
    B --> Output
    C --> Output
```

- 召回由 W 的 365 天 EASE、D 的 90 天 ItemCF、S 的有符号 Spark ALS 和 T 的时点标签组成。每路最多 100 项。已评过滤后，电影 ID 去重，统一生成 14 列排序特征。W 的索引覆盖一万部，缺少可用历史时直接返回空主路。上轮 withS 只统计调用 S 全库辅助选择的请求，不能拿它计量 W。
- [共享组榜函数](bridge.py) 保留 A 的权重 4/1/1/1，倒数中加 10，缺席项贡献 0。B 使用同版 t50 模型。分数相同取较小电影 ID。C 按历史 1–20、21–50、51+ 保留 B 的 10、6、7 位，用 A 去重补到 10。短榜不伪造结果。A/B 对外各最多 100，C 最多 10。
- [主路选择接口](exact.py) 接受显式选择函数。新入口不动态修改函数的全局环境。base 使用原选择，all 尝试对真正执行的 W/D/S/T 都使用堆。每一请求同时生成三张榜，切换展示策略不改变候选或训练模型。单次调用返回不可变元组，批量接口按输入顺序逐一返回。
- 构建阶段沿用已有评测人群，其资格用到下窗是否有正例。导出后，运行时仅持有这一人群的截止前历史、索引、字典和模型。不会把评测标签或预先排好的列表传给模型。这个限定仍有样本选择偏差，不能冒充全站可调用服务。

## 复现与使用

在私有工作区按 [重建说明](MECHANISM.md) 生成 work。清单只含文件摘要和版本，不含可用于恢复推荐的私有数据。候选清单由导出脚本单独写到 work，验证器从仓库读取已登记的同版清单。以下命令从仓库根目录执行。

```bash
export PYTHONPATH="research:adaptive:roles:stability${PYTHONPATH:+:$PYTHONPATH}"
export OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 OMP_NUM_THREADS=1
export SELECT_DIR=work/dispatch
python3 stability/unified_check.py export
cmp work/dispatch/candidate.json stability/evidence/unified/candidate.json
python3 -m unittest test_unified test_dispatch test_select100 test_archive_guard test_display_guard test_mechanism
python3 stability/isolated_check.py
python3 stability/unified_check.py verify
python3 stability/check_adapter.py
python3 stability/recommend.py --edition ml32-display-1 --window 80 --mode base
```

最后一条从标准输入逐行读 JSON。每行传整数 uid，可加 policy，允许 A、B、C。输出版本、窗口、实际执行模式、展示策略和电影 ID 序列。错误请求返回一条错误，不回显用户 ID。私有输出不要写入仓库。Python 批量调用示例如下。

```python
from unified import Worker, open_index

index = open_index(80, "ml32-display-1")
worker = Worker(index)
for result in worker.batch(index.d.uid[:3]):
    current = result.movies()
    controls = result.movies("A"), result.movies("B")
```

## 版本与恢复

1. 启动时校验版本、时点、种子、默认策略及 14 个必需文件的完整映射。包括研究版显示指纹文件、排序器、两个原生库、片库与历史、两路因子及稀疏索引等。版本或任一必需物不符即停止，保留旧展示入口。跨平台原生库摘要可能改变，另做候选版本及回放，禁止自动更新预期值。
2. 选用 all 时会单独校验可选选择库。若文件缺失，明确标出 base-missing-selector。文件存在但摘要不符时拒绝启动。恢复原选择可显式指定 base，此时不加载该可选库。未知版本、未知策略、未知用户均不会被映射到其他快照。
3. 每个工作实例独立加载 Booster，单实例互斥，共享内存映射和稀疏对象。25 个数组引用设只读，其中部分是指向相同存储的引用。Python 写保护无法阻止原生越界写。假定已验证的本地目录在进程生命周期内不被并发替换，未提供在线热加载、隔离进程或发布权限。

## 本次实测

对两窗各以固定种子随机排列用户，每种方式预热 32 个请求，再逐人交替先后。比较用户从查找、完整四路计算、排序至不可变响应的线程 CPU 和墙钟，用 2,000 次用户配对重抽计算均值之比的 95% 区间。计时不含启动、校验输出、JSON 序列化和网络。每人每方式一次，区间不覆盖机器时段间变化。

| 窗口 | 方式 | 人数 | CPU 均值 ms | 墙钟 p50 / p95 / p99 ms | 相对 CPU |
|---|---|---:|---:|---|---|
| t70 | base | 6299 | 5.28847 | 4.537 / 9.698 / 15.118 | 基准 |
| t70 | all | 6299 | 5.09197 | 4.355 / 9.348 / 14.857 | −3.72% [−5.98%, −1.23%] |
| t80 | base | 6542 | 6.23215 | 5.501 / 11.246 / 17.879 | 基准 |
| t80 | all | 6542 | 5.93873 | 5.148 / 10.780 / 18.078 | −4.71% [−6.10%, −3.25%] |

- 12,841 次请求 × 两个执行内核 = 25,682 次计时核对。四线程另做一遍混合内核批量回放，共 12,841 次。合计 38,523 次，逐项核对同版本批处理 A100/B100/C10，包括所有可用位置及空榜。批量计数不作吞吐量推断。旧存档认证范围仍仅为 [BRIDGE](BRIDGE.md) 所述的 t80 可见列表。
- 两次打开索引并构建两个 worker 耗时 0.963 / 1.630 秒。必需文件合计 720,170,007 / 837,837,231 字节，包含共享文件，不能直接相加。Linux 验证进程累计峰值 RSS 888,972 / 1,007,148 KiB，后者包含前一窗口进程高水位。未清理系统页缓存，不能宣称磁盘冷启时间。
- [隔离检查](evidence/unified/isolated.log) 在禁用旧 Data 初始化且模拟可选库缺失时逐窗核对前 128 个 C。模拟的是加载器返回缺失，不删除实际二进制。[命令行检查](evidence/unified/adapter.log) 用两个独立进程核对 192 条政策请求及 12 条无效或未知用户输入。两项均单独计数。[37 项自动检查](evidence/unified/tests.log) 含本轮及既有回归用例，[源文件摘要](evidence/unified/sources.sha256) 可离线复核。
- all 的 CPU 区间上界均低于零，p95 点估计略低。t80 p99 略有上升。保留为可选方式，尚未达到单凭 CPU 节省就替换默认所需的 5% 工程目标。本轮同时构造三张展示榜，先前 Sticky 按人选择动作，二者负载不同。不能与上一轮节省百分比连加。

## 停点

同版离线入口与回退可用。跨平台重新编译、在线负载、共享服务接入、原展示替换仍待独立审查。不得把生成新清单当作历史兼容认证。下一轮先核查新片无历史、用户暂缓和硬屏蔽等约束，再单独考察探索位。
