# 两窗有序榜重放

预检通过只能说明文件匹配。为检查加载器修订后每位用户的 A、B、C 榜单和默认展示是否仍然一致，本入口复用 b4e05a0 的预检与 checked_index。它直接调用 Worker，不调用旧入口，以免把回退结果算成新引擎的成功请求。这里只测开发窗，不读取标签，不能推断推荐质量变化。

## 在私有安装上运行

在研究分支仓库根目录，用已有 Python 3.11+ 环境和兼容的 NumPy、SciPy、scikit-learn、LightGBM、原生库。INSTALL 指向包含 work 和 stability 的可信安装根，SCRATCH 指向已有私有临时目录。Mac 上代码、安装、依赖、缓存和临时目录均放在 /Volumes/Aurora。先确认有足够空间复制单窗快照。

```sh
(
  set -eu
  : "${INSTALL:?安装根绝对路径}" "${SCRATCH:?临时目录绝对路径}"
  export PYTHONDONTWRITEBYTECODE=1 TMPDIR="$SCRATCH"
  export PYTHONPATH=stability:adaptive:roles:research
  export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
  python stability/check_loader_sources.py
  shasum -a 256 -c stability/evidence/replay/inputs.sha256
  python stability/checked_replay.py "$INSTALL" "$SCRATCH"
)
```

加载器校验保持 18 个模块、28 个摘要。单独的 inputs.sha256 覆盖预检、重放及其测试。任一校验失败即停。退出码应和末条命令的 JSON 同时核对，进程异常或输出不完整时不采信。程序只输出聚合结果和固定诊断，模型依赖的原生日志可能另有输出，保留在本地。

| 退出码 | JSON 状态 | 含义 |
| --- | --- | --- |
| 0 | matched | 两窗两种执行方式的三榜逐项相同，仍需检查各通道真实路径 |
| 1 | base-only | 至少一窗缺选择器，仅对可用模式完成核对 |
| 2 | mismatch | 有序榜不一致，按窗、模式和榜单列出受影响请求数 |
| 2 | blocked | 输入、导入、加载、响应或清理未通过，无完整结论 |

先检查两窗，再从同一份内存字节复核参考榜摘要并读取。索引加载时再核对临时副本。核对用户全集及顺序、默认 C、版本、执行方式与 W/D/S/T 路径计数。按种子 130 打乱用户，逐人交替先后运行 base 和 all。每次组榜一次，对比时保留参考行中所有正 ID 的原顺序。all 允许逐路回退，不能用模式名代替实际 native 次数。

index_open_s 包含临时复制和索引校验，不含预检、参考读取及 Worker 构造。预检可能预热文件缓存。thread_cpu_mean_ms 为调用线程 CPU 均值，wall_p95_ms 为串行请求墙钟 p95，含首次请求，不含榜单核对。没有测量进程总 CPU、峰值磁盘、内存或多机并发。单轮数据不用于判断加速是否达标。

## 本轮证据

在 stability 下运行 `python -m unittest test_checked_replay test_replay_preflight test_loader_guard test_loader_native`，Python 3.12.16 共 32 项通过。新增 6 项使用合成输入、替换摘要、索引和 Worker，实际调用预检、临时文件复制、摘要核对、逐项比较、路径汇总和清理。6299 与 6542 行各执行两种模式，共 25682 次模拟请求。覆盖缺选择器、第二窗缺件、单榜反序、用户顺序不符、计数错误、评分异常及预检后替换参考文件。

无私有安装时，使用工作副本作为安装目录实测退出 2，每窗 14 项缺失。当前环境缺少 LightGBM 和私有快照，未执行真实评分或性能测量。停在隔离分支等待独立复核。
