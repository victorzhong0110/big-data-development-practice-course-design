# 统一引擎的本地只读入口

研究基准 a2f935b。来源为 DeepSeek 的 advice-unified-28。旧快照的 38,523 次逐项相同只适用于原版本。这次改变了加载和执行记录，必须重新验证。

## 使用范围

新调用方用 unified.local_reader，在同一个上下文内完成批量请求。安装根目录和临时目录由操作者配置，必须使用可信绝对路径。所有者 Mac 上两者均须位于外接盘。旧入口由调用方传入，返回值原样透传。record 接受不含用户标识的事件名称。调用方负责保证该回调可用。当前没有把它接到已有 P4、共享服务、CLI 或浏览器。早期 open_index 仍保留研究脚本的相对路径行为。

```python
with local_reader(80, "ml32-display-1", installation=root, scratch=private_dir,
                  legacy=old_reader, record=record_event) as read:
    result = read(uid)
```

- 本机固定源码目录中的 candidate.json 按内置摘要验证后读取。每次打开只复制所选窗口的白名单文件到独立临时目录，按实际复制字节核对摘要。加载时再次核对必需文件。安装目录之后的变动不会更改这份副本。可选选择器不存在允许降级，存在但损坏会放弃该研究快照。临时副本要求足够磁盘空间，正常退出清理。异常断电、同权限进程主动改写、跨平台动态库及部署依赖隔离不在本轮验证范围。
- 检查历史非空、评分 0.5 至 5 的半星刻度、浮点有限性、邻居范围与尾部填充。允许 EASE、ALS 有符号权重。负一为候选邻居填充值。真实快照是否满足全部新增约束仍待重放。
- 默认 C 与 base。执行方式 all 下，逐次记录 W、D、S、T 的 native、layout-fallback、native-fallback 或 skipped。没有 W 锚点时不会误记为加速成功。Worker.route_counts 汇总已完成请求，routes 对单次响应给出实际路径。可选库缺失记为 base-missing-selector。
- 未知窗口或版本、加载异常、快照用户不存在、计算异常，会记录原因并让独立旧入口处理。错误请求直接拒绝。旧入口异常继续上抛。退出后不能复用读取函数，调用方应先结束所有请求再退出上下文。

## 证据与停止条件

仓库根目录运行 `sha256sum -c stability/evidence/loader/sources.sha256`。19 项包括原清单覆盖的文件、新增的 dispatch.py 与 selector.py、其他直接依赖和固定候选清单。仅核对所列文件，不覆盖完整递归依赖。历史 unified 清单属于 58695cf 的研究结果，应在历史版本核验。

在 stability 目录运行 `python -m unittest -v test_loader_guard`。见 [16 项合成测试](evidence/loader/tests.log)。文件测试真实复制小文件，核对替换与清理。请求测试以替身代替评分、第三方模型及原生函数，验证路由记录、计数、失败回退与异常传播。没有编译或加载真实原生库。

当前环境没有 LightGBM 和私有快照。停止在隔离分支，等待独立复核。接入前需重放两窗、比较逐人 A/B/C 和可选路径计数，测量复制与二次校验的冷启动墙钟、峰值磁盘和内存，以及逐人 CPU 和延迟分位数。未触及正式测试窗。
