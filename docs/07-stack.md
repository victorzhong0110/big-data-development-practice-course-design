# 07 端到端技术选型与数据平台

[项目首页](../README.md) · [算法](08-recommendation.md) · [服务与展示](09-serving.md) · [容量与验收](10-cost-validation.md)

调研日期 2026-12-22。以下为有条件的工程推荐。已核对官方文档、发布标签和部分实现；没有在目标机器上构建、压测或训练。学校集群版本、可用内存、刷新周期和并发尚未确定。选择依据按课程约束、可运行性、推荐效果、全周期成本排序。

## 1. 先决定整套系统

| 路线 | 建议组合 | 适用条件与收益 | 主要代价与退出条件 |
| --- | --- | --- | --- |
| A 离线出榜 | HDFS → Spark 批量召回、排序和 MMR → 本地只读榜单 → JVM 查询 | 第一条复现路径。固定榜单访问多，读取便宜、容易展示与回滚 | 冷用户也占用生成资源；新反馈需等刷新。若现场要求即时换序，保留 A 为兜底 |
| B 离线候选、在线重排 | 复用 A 的因子、邻居与榜单；发布候选及特征 → Scala 服务在线打分和 MMR → 同一前端 | **课程交付首选候选**。允许解释逐阶段变化，增加的构件少，能在课堂上修改偏好 | 候选外影片进不来。若改变偏好后候选覆盖长期不足，再测 C |
| C 在线检索 | 批量训练 → 版本化因子和邻居表 → 服务内精确内积或 HNSW → 同一排序器 | 需要即时扩候选、访问用户远少于全量时值得测试；候选不必全面预计算 | 查询向量需及时更新，尾延迟、内存和索引更新更复杂；若精确检索够快，不加 ANN |

优先在相同输入上跑通 A，再做 B 的同榜对照，C 做最小检索原型。不要把三套重复的数据平台一起部署。即使选 B，也要把保留 A 的写出、存储和回退成本计入 B。若演示只需固定查询且 A 已达标，可选 A。

## 2. 版本组合与构建边界

| 环境 | Spark / Scala / JDK | HDFS 与部署 | 选择理由和风险 |
| --- | --- | --- | --- |
| 自建、能控制所有组件 | Spark 4.3.0、Scala 2.13.18、JDK 17 | Hadoop 3.5.0，单节点 HDFS 起步；多机用 Spark Standalone | 上游 POM 和 Hadoop 服务端 JDK 要求能对齐。需验证学校验收环境、第三方连接器和可用发行包 |
| 学校已有 3.5 系列 | 以集群精确版本为准。可控示例为 Spark 3.5.10、Scala 2.12.18、JDK 11 | 默认构建的客户端依赖 Hadoop 3.3.4，沿用校方 HDFS、YARN 和配置 | 适合现有教学镜像，改动小。接口服务若用 Javalin 7 须单独运行 JDK 17 |
| 指定其他发行版 | 以实际 spark-submit、Scala 二进制后缀与驱动、执行器环境为准 | 先用集群自带客户端做读写测试 | 不把 Maven 默认值当作校方安装值；无法匹配则在校方版本重编译批处理 |

**核查记录。** 对照 [4.3.0 说明](https://spark.apache.org/docs/4.3.0/) 与 [源码 POM](https://github.com/apache/spark/blob/v4.3.0/pom.xml#L80-L320)、[3.5.10 说明](https://spark.apache.org/docs/3.5.10/) 与 [源码 POM](https://github.com/apache/spark/blob/v3.5.10/pom.xml#L80-L320)。3.5 系列存在两种 Scala 构建，必须核对实际 JAR 的 _2.12 或 _2.13。POM 的 Java 编译目标不能代替部署要求。另查 [Hadoop JDK 表](https://cwiki.apache.org/confluence/display/HADOOP/Hadoop+Java+Versions)，3.5 服务端要求 JDK 17。集群客户端版本和远端服务版本须分别登记。

- **首选 sbt 分模块构建。** shared 放数值打分、排序、协议类型，batch 依赖 Spark，service 仅引用 shared 和服务驱动。共享层只用两端可用的 Scala 和 JDK API。跨 Scala 主线按 [sbt 交叉构建](https://www.scala-sbt.org/1.x/docs/Cross-Build.html) 分别产出，或仅共享参数文件和核对样例。禁止在一个 JVM 混入两种 Scala 标准库。
- **备选 Maven。** 教学环境有固定 Maven 父工程或离线镜像时更容易交付，代价是单独维护 Scala 编译插件、测试和打包规则。只维护一种构建入口。依 [Spark 提交指南](https://spark.apache.org/docs/4.3.0/submitting-applications.html) 将集群提供的 Spark、Hadoop 依赖标为 provided。服务端独立锁 Jetty、JSON 和日志依赖。
- **发布前最小验证。** 记录实际依赖树、驱动和执行器 JVM、CPU 架构及 BLAS 线程。读写 HDFS 小文件，跑一次跨分区聚合，拟合并重新加载微型 ALS，逐条核对共享打分。跨大版本切换时先做新环境重训与双读验证，参见 [ML 模型持久化](https://spark.apache.org/docs/4.3.0/ml-pipeline.html)。不承诺跨版本直接加载。

## 3. 数据工程的逐环节取舍

| 环节 | 推荐及适用条件 | 备选及适用条件 | 成本、风险与判据 |
| --- | --- | --- | --- |
| 接入 | 固定版 MovieLens 文本批量导入 HDFS 原始区，保存清单和校验。适合重放 | 若有连续反馈，先用追加事件表；多生产者需回放时再用 Kafka | 批量方案更新较慢。消息系统增加常驻服务、保留策略和重放去重，静态 CSV 不受益 |
| ETL | Scala Spark SQL / DataFrame，显式 schema，表达式过滤和关联 | 复杂逐用户迭代可用 Dataset 分组或分区迭代；已有可视化 ETL 平台可承担抽取 | SQL 便于审查计划，分组代码灵活但热门键易耗尽内存。对照坏行、键数、溢写和运行时长 |
| 存储 | HDFS 原文只读，清洗与特征用 Parquet + Snappy，快照清单指定文件 | 存储或网络紧张时实测 Zstd；学校已有 Hive ORC 链路时比较 ORC | 列式文件降低选列扫描，增加转换成本；高压缩可能增加 CPU。多写者并发更新才评估 Iceberg 及其目录服务和版本依赖 |
| 分区与倾斜 | 快照与粗时间分区，计算时按用户或物品重分布，检查 AQE | 对确认的热点键分段聚合或加盐，极小维表可广播 | 分区多导致小文件，广播按执行器占内存。先看任务时间和字节分位数；AQE 无法消除所有分组算法的热点 |
| 复用 | 多次使用的紧凑特征表才持久化，阶段结束释放 | 单次扫描直接重算；跨任务复用写 Parquet 快照 | 用第二次读取节省量扣除首次缓存、回收与溢写成本。实验区分冷暖缓存 |
| 计算资源 | 开发用本地 Spark 加真实单节点 HDFS，独立多机用 Standalone | 学校已有 YARN 时优先服从队列；现成 Kubernetes 平台才考虑容器化执行器 | 本地启动轻但不能得出多机结论。共享队列需单列等待时间。容器增加镜像与网络诊断 |
| 反馈更新 | 事件追加、即时更新会话、定期批量重建 | 事件速率与新鲜度要求确实需要时，引入 Structured Streaming 微批 | 需要检查点、迟到策略和幂等写入。流式更新统计量不会自动增量训练 ALS |
| 数据质量 | [02](02-data.md) 的硬约束加 Spark 聚合清单 | 多表规则重复且版本兼容时再评估 Deequ 等规则库 | 自有规则易审查，维护需测试；外部包减少重复，但需验证 Spark 和 Scala 后缀 |

### 物理设计与复现边界

原始区保留源文件和校验；清洗区保留可追溯事件；特征快照包含截止时间和字典版本；模型区保存因子、邻居和排序参数；发布区保存只读榜单、候选与清单。所有派生物沿快照 ID 追溯。HDFS 是离线事实来源，服务使用发布副本。避免在请求中读取大量小 Parquet 文件。

如果使用单机容器，NameNode 通了仍需验证执行器和客户端能访问 DataNode 返回的主机地址，容器内部的 localhost 不能作为跨容器地址。开发用副本数 1 仅测试流程，不模拟容灾。多机实验记录副本数、节点、磁盘、网络和资源分配。

**查阅入口**：[HDFS 单节点](https://hadoop.apache.org/docs/r3.5.0/hadoop-project-dist/hadoop-common/SingleCluster.html) · [集群管理器](https://spark.apache.org/docs/4.3.0/cluster-overview.html) · [Parquet](https://spark.apache.org/docs/4.3.0/sql-data-sources-parquet.html) · [SQL 调优](https://spark.apache.org/docs/4.3.0/sql-performance-tuning.html) · [微批处理](https://spark.apache.org/docs/3.5.10/structured-streaming-programming-guide.html)
