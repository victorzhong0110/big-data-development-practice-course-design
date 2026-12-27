# E1 × D2 · 让观众自己选择和撤销

[实验结果](TAILS.md) · [入口](preview.py) · [全窗验收](check_preview.py) · [日志](evidence/preview.log) · [单元测试](test_preview.py)

## 为什么保留原榜

一个探索位通过开发窗比较，但有些人会失去全部前十命中。把选项留给本人。默认返回 C，可以临时试一个或两个位置，换掉的电影和加入的电影同时可查。解释只列出新片与历史高分片有哪些相同类型、哪些类型过去未得到过高分。即使用户对某类型看过很多部低分片，仍可能被记为历史高分未见。不给影片或用户做价值评判。

一次 request 计算一遍研究版 A、B、C。显示变化时重用同一份结果和截止前历史，无重训、无新召回。一次 View 中调整名额不受另一个请求的排名变化影响。show 返回有序 ID 元组和本次差异，传入 hidden 的临时屏蔽在选片前对 B、C 同时生效。屏蔽后允许短榜。撤销通过对同一个 View 再次调用 show() 完成，如需保留屏蔽需再次传入 hidden。不会持久保存偏好或回传训练。hidden 仅控制显示与解释里的片目，历史画像未删除。当前是本地 Python 接口，不适合直接作为权限边界或向客户端泄露整份 View。

```python
from pathlib import Path
import os
from preview import Session


def compare(uid):
    engine = Session(80, "ml32-display-1", Path(os.environ["ML32"]))
    view = engine.request(uid)
    initial, _ = view.show()
    trial, explanations = view.show(1)
    hidden = [row["added"] for row in explanations]
    alternate, _ = view.show(1, hidden)
    assert view.show()[0] == initial
    return initial, trial, explanations, alternate
```

复用长期 Session 避免重复打开模型。仅已登记窗口与用户可用。目录用 prepare.py 的 movies.csv 指纹，错误文件拒绝加载。引擎继续使用已固定清单，只有可选选择器确实缺失时走基础实现。旧 P4 页面保持原样，未接 Web、JVM、服务或线上日志。

## 全窗执行

在 [D2 的私有工作路径](TAILS.md) 生成两窗参考输出。若尚未导出，先运行一次 `python3 stability/unified_check.py export`。保留相同 PYTHONPATH 和单线程环境。

```bash
cmp work/dispatch/candidate.json stability/evidence/unified/candidate.json
python3 -m unittest test_preview
python3 discovery/check_preview.py
```

验证器读取独立批处理参考输出，用 Python 集合从历史重新判定，不调用探索选片函数求期望。封锁运行时 common.Data 构造器，逐人核对 A、B、C 顺序，排除已评，验证 1/2 位的前缀、替换电影、理由、屏蔽和撤销。空榜保留。屏蔽全窗测试覆盖发生替换的用户，其余边界见单测。

| 窗 | 总请求 | 真正替换一部 | 能替换两部 | 打开秒 | 请求和一位展示 CPU 均值 ms | 墙钟 p50 / p95 / p99 ms |
|---|---:|---:|---:|---:|---:|---|
| t70 | 6299 | 3274 | 2571 | 1.629 | 5.125 | 4.459 / 9.140 / 14.478 |
| t80 | 6542 | 3225 | 2461 | 2.412 | 5.488 | 4.943 / 9.722 / 14.038 |

同进程 Linux 单实例串行单轮，无丢弃冷请求。OPEN 包含加载参考榜、核对文件和打开模型，缓存未清空。MS 依次为线程 CPU 均值和墙钟 p50 / p95 / p99。已有 View 上额外执行 show(1) 含画像、过滤、选片、差异和解释，CPU .303 / .248 ms，墙钟 p95 .611 / .544 ms。combined 直接计时，未把两段分位数相加。不含验证、网络、界面、持久化，不用于判断加速达标。
