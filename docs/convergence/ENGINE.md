# MovieLab 统一入口

[采用决定](DECISIONS.md) · [完整分支快照](BRANCHES.md) · [命令行](../../movielab.py) · [会话接口](../../discovery/movie_engine.py)

## 从 P4 存档开始

在仓库根目录运行。archive 只用 Python 3.11+ 标准库，输入为可信的第二轮 MovieLab-P4.html。读取 gzip 数据段，不运行 HTML 中的脚本。存档必须是原版的 6542 名观众，文件及解压内容上限分别为 32 和 64 MiB。程序先按保存的 A/B 名次重建 C，任一不一致即拒绝整个存档。

```sh
python movielab.py --help
python movielab.py archive "$P4" --check
python movielab.py archive "$P4"
```

最后一条命令从标准输入每行接收一个 JSON 对象，按 Ctrl-D 结束。使用存档内有效的数字 uid，以下仅为格式示例。

```json
{"uid":123}
{"uid":123,"policy":"B","hidden":[10,20]}
```

每次默认返回 C。archive 输出 source 为 archive，执行标记 cached，A/B/C 各最多十项，空榜保留。hidden 在选定榜单上移除，不从第十一名补位，重复请求须重新传。旧 P4 页面另有投票和补位模拟，行为保持独立。存档没有完整高分历史，禁止请求试换。原存档须保留 MovieLens 32M 许可及 GroupLens 引用，逐人数据和返回结果仅在本机使用。

## 实时计算与重放

沿用既有研究环境。需要 Python、NumPy、SciPy、pandas、scikit-learn、LightGBM，以及与固定摘要和平台匹配的已构建安装。私有安装结构见[加载器](../../stability/LOADER.md)，目录参数均指向本地路径。Mac 的安装、代码、依赖、缓存、临时文件和输出仅放在 /Volumes/Aurora。以下命令分别运行，完整计时前要求预检与重放均返回 0。不要为通过预检而改写固定摘要。

```sh
export PYTHONDONTWRITEBYTECODE=1 TMPDIR="$SCRATCH"
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
python stability/check_loader_sources.py
python movielab.py preflight "$INSTALL"
python movielab.py replay "$INSTALL" "$SCRATCH"
python movielab.py bench "$INSTALL" "$SCRATCH" --candidate w-only --pairs 3
python movielab.py bench "$INSTALL" "$SCRATCH" --candidate all --pairs 3
python movielab.py live "$INSTALL" "$SCRATCH" --window 80 --catalogue "$ML32"
```

live 仅允许窗口 70、80，使用 ml32-display-1。默认 base，可显式指定 --mode w-only 或 all。目录 ML32 内应有已校验的 movies.csv，只取榜单时可省略 --catalogue。输入协议与存档相同，A/B 最多 100 项，C 最多 10 项。传入 `{"uid":123,"preview":true}` 可同时取得 C 的私人 HTML，预览仅限 C，直接使用同一次组榜的结果。页面只接收可见片名、一个可选替换、理由与版本信息。绝不将返回的 HTML 或模型数据放入公共仓库。

- 请求错误按行返回固定错误码。无用户时返回 unavailable-user，启动失败输出 blocked 并退出 2。不会自动跨来源回退。宿主若需原有回退语义可用 [local_preview](../../discovery/local_preview.py)，旧入口同样须尊重屏蔽。
- 预检、重放退出 1 表示缺少可选选择器而只能验证基础模式。退出 2 表示阻断或榜单不符。计时仅采信退出 0 且返回 measured 的完整两窗报告。详见[比较规则](../../stability/PAIRED_COST.md)。
- Python 调用时将仓库根、discovery、stability、adaptive、roles、research 加入 PYTHONPATH，使用 `from movie_engine import session`。在 `with session(window=80, installation=root, scratch=tmp, catalogue=ml32) as ask:` 内运行 `result = ask(uid, hidden=(), preview=True)`，再从同一对象读取 a、b、c、html 和 routes。退出后不得复用 ask。

## 可复现验证

需要 Node.js、g++ 和上述 Python 科学计算包。离线测试不需要真实模型。参数 P4 可省略，省略时不做真实存档核对。

```sh
python discovery/check_convergence.py "$P4"
```

本轮 90 项 Python 测试通过，另有 Node 脚本验证 100 轮撤销和 3 份合成页面。1408 份组合页面中 456 份可换、192 份空榜，使用模拟索引和评分。原生联调实际编译 stream.cpp 与 select100.cpp，经过 Worker、选择器、并集、A/B/C、类型策略和 HTML，三种模式返回一致；索引、辅助分数和模型预测为合成输入。测试未验证实际浏览器布局。

P4 存档独立检查读取 256685 个可见用户影片组合。6542 人分别请求 A、B、默认 C、屏蔽首项，共 26168 次。A/B 与存档前十名次相符，C 与存档逐项一致，保留 9 份空榜。此结果不代表重新评分成功。当前工作环境没有完整私有安装和 LightGBM，不能据此报告真实重放一致率或整机收益。
