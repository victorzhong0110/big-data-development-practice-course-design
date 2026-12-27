# 同一份推荐结果上的本地试换

[加载器](../stability/LOADER.md) · [试换页面](browser/README.md) · [联调入口](local_preview.py) · [实测记录](evidence/local_preview.log)

本分支在加载器 238f0df 上原样引入 f7168a4 的 discovery/browser 五个文件。此前的 Session 调用相对路径入口，并且默认开启 all。新入口直接绑定 checked_index 和 Worker，默认 base。原 Session、P4 与共享服务均未修改。

## 使用约定

从仓库根目录设置 PYTHONPATH=discovery:stability:roles:adaptive:research。调用方提供可信安装根、私有临时目录、含 movies.csv 的目录，三者均使用绝对路径。所有者 Mac 仅用外接盘。下例假设宿主已提供回退和事件回调。

```python
from local_preview import local_preview

with local_preview(70, "ml32-display-1", installation=root, scratch=temp_dir,
                   catalogue=movie_dir, legacy=old_page, record=record_event) as page:
    html = page(uid, hidden=hidden_ids)
```

- 片名与类型取自同一份已校验的目录字节。每次请求只调用一次 recommend，再由该用户截止前的高分历史和本次 B、C 榜生成页面。页面初始为 C，点击只试换末位，撤销恢复原榜。屏蔽同时过滤 B 和 C，允许短榜，不修改画像。再次调用需要重新传入屏蔽项。
- 只接受正 32 位有符号范围内的 Python int 标识。版本、窗口或模式错误、依赖缺失、加载失败、未知用户和投影异常会转交 old_page(uid, blocked)。blocked 是不可变集合。回退实现必须尊重屏蔽，无法做到时应返回不可用提示。旧入口异常直接传给宿主。record_event 需可靠，仅接收事件分类。结束上下文前须完成全部调用，退出后原函数拒绝使用。
- 页面包含可见片名、可选候选、类型理由和版本标记。禁止把生成的私人页面上传或放入共享缓存。示例由宿主在内存中展示，没有启动服务器、持久化反馈或改动训练数据。

## 验证与限制

运行以下命令，需要 Python、NumPy、pandas、SciPy、Node.js 和 g++。

```sh
PYTHONPATH=discovery:stability python -m unittest -v test_local_preview
(cd discovery/browser && python -m unittest test_browser.TestRenderer && node smoke.cjs)
(cd stability && python -m unittest test_loader_guard && python -m unittest test_loader_native && python check_loader_sources.py)
```

8 项联调测试使用合成输入。两个窗口、两种执行标记、原榜长度 0 至 10、两种高分历史和 16 组屏蔽组合生成 1,408 份页面。逐份核对六字段、榜单与按钮状态。456 份可试换，全部验证末位变化、原因与撤销。192 份为空榜。每份恰好一次组榜调用。前端脚本通过 Node 的最小 DOM 替身执行。

实际使用 Worker.recommend 的用户查找和响应组装、Catalogue、View、探索策略与渲染器。索引、模型、评分、组榜和选择器在组合测试中使用替身。原生选择器另有独立测试。456 和 192 是构造样例计数，不估计真实用户的可换率或收益。没有实测 Chromium 布局、键盘或网络，没有加载私有快照或 LightGBM。真实回放和性能复测仍是接入前置工作。本轮停在本地接口，未改正式测试窗。
