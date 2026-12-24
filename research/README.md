# P3 独立离线复现实验

用于[召回互补性研究](../docs/15-recall.md)。保留课程主工程的 Scala、HDFS、Spark 路径。这里直接从 CSV 构造本地快照，Scala 调用 Spark MLlib 训练两种隐式 ALS，Python 做离线回放，C++ 实现 BPR 内循环。独立目录不连展示服务。不要把数据、逐人预测、因子或数据库提交到 Git。

## 从空工作目录启动

在独立检出根目录执行。Linux x86_64，OpenJDK 21，Spark 4.3.0（含 scala-compiler 与 MLlib 的发行包），g++ 支持 C++17，Python 3.12.16。为原始输入和运算留足空间，建议可用磁盘 15 GiB 以上。最大临时矩阵单独需要 4.47 GiB，另有稀疏矩阵、索引、JVM 和页缓存。默认串行运行各阶段。不要用 python -O 关闭校验。

从 GroupLens 获取并解压 [ml-32m](https://grouplens.org/datasets/movielens/32m/) 和可选的 [ml-latest](https://grouplens.org/datasets/movielens/latest/)，遵守各自 README。后者会更新，若校验失败请跳过该副实验或另立版本。将路径替换为本地数据及 Spark 路径。

```bash
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install numpy==2.3.5 scipy==1.17.0 pandas==2.2.3 pyarrow==25.0.1 scikit-learn==1.8.0
export SPARK_HOME=/path/to/spark
export ML32=/path/to/ml-32m
export ML_LATEST=/path/to/ml-latest
set -o pipefail
bash research/run.sh 2>&1 | tee replay.log
```

入口按分步实测命令整理，尚未在另一台机器整套复跑。已有 work/ 时拒绝覆盖。只复跑评估可直接执行下列命令。Spark 的第二、三种子日志在 work/ 下。

```bash
python3 research/test_ease.py
python3 research/compare.py work/70 work/80
python3 research/catalog.py work/70 work/80
python3 research/fusion.py work 42 17 73
PLUS_EASE=1 python3 research/fusion.py work 42 17 73
```

## 核对顺序

1. prepare.py 锁定四份 CSV 的 SHA-256、时间窗计数和用户内电影唯一性。sensitivity.py 对另一版评分独立建索引。标签保留未来窗口内全部高分，包括当时没有历史的电影。
2. temporal.py 的 I 必须与既有 M4 两窗指标相差小于 1e-7。audit.py 仅使用截止前可见标签。common.py 检查去重和历史排除，输出文件存原始 movieId，用 -1 补空位。
3. spark.sh 内置小矩阵检查，latent.py 核对因子 ID 映射、BPR 训练样本数并分批全目录打分。跨机器的浮点归约及 C++ 随机数分布可能略有差异。
4. ease.py 在按训练评分数量选出的同一万部电影上重训两路。full_ease.py 只剔除二元全零列，分块构造 Gram，检查 LAPACK 内存地址、返回码和抽样逆矩阵残差。catalog.py 用原分母比较两个目录。
5. fusion.py 仅在 60 窗选固定动作并拟合路由。compare.py 输出同用户配对区间和去重预算分解。所有结果均为开发验证。不要依据这些脚本提前结算正式测试集。
6. decay.py 重算一万片解，以三档查询权重做对照。仅在 t60 选择，t70/t80 的无衰减榜与 ease.py 比较前 10、100、200 名的位置差异，要求总错位率低于千分之一且两个指标绝对偏差均小于 0.0001。lists.py 从已保存的前十榜补算覆盖、类型距离、历史分层和一次固定打乱的配对差。无对应文件的可选策略会跳过，检查汇总中应包含 EASE、Half365 和两套路由。

## 第二轮 · 时间加权 EASE、路由与精排对照

在上述 run.sh 完成的工作区内执行，保留 ML32、SPARK_HOME 与虚拟环境变量。对照约定见 [protocol.md](protocol.md)。两份新入口均以仓库根目录为当前目录。

```bash
python3 -m pip install lightgbm==4.6.0
set -o pipefail
bash research/controls.sh 2>&1 | tee work/controls.log
```

- early.sh 使用旧版 Spark 日志中的 t50 秒级边界，单独创建 work/early/50，若已存在就退出。应为 15,998,843 条历史、112,387 人、13,229 部电影、5,151 名有效用户及 247,810 个未来高分。早期快照已存在时可以直接从 controls.sh 的 action_cache.py 行开始分步执行。
- action_cache.py 生成每人每动作的榜单和指标。原 17 组前十、NDCG 和 Recall 必须与上一轮输出一致。policies.py 仅输入历史特征，执行 22 动作和 3 动作森林及分配对照。
- rank_control.py 在 t50 训练三套 LightGBM LambdaRank 模型，t60 选择榜单，t70、t80 回放。test_control.py 覆盖同分、无候选、只有补充通道候选和前十集合保护。
- contribution.py 在固定 W 权重下枚举另外三路的全部子集并验证边际贡献可加。tail_replay.py 的两个长尾策略分别用平均损失和分组损失区间筛选。后两项为追加探索。控制实验脚本分步实测，未在另一台机器从源文件串行重跑整套流程。

### 精排与展示策略的追加检查

- paired_rank.py 重新拟合已选的 crossUnion，与对应种子的 W4DST 做逐人配对。再测试保留前三、按历史流行度轻量调整后七名的效果。
- prefix_tradeoff.py 对照固定长度与按历史评分数分组的展示榜。PREFIX_LOCK 依次记录全局、1–20、21–50、51+ 的精排前缀长度。分组策略另与一次固定打乱和保持相同比例的随机期望比较。
- 用下面的命令从本地运行日志提取汇总。发布前还要检查内容，原始数据、逐人预测、训练因子和绝对路径不进仓库。

```bash
python3 research/control_evidence.py work/controls.log > work/controls-summary.txt
```
