# MovieLab 双前端（U1–U6 / O1–O7）

本目录是本轮 `movielab-ui-39` 的独立前端实现，基线为 `integration/movielab-unified-39 @ 338b3fd1af575ce85a1bdf551201d7e4be9d7c30`，设计说明来自 `design/movielab-ui-39 @ b0b8af944cbb30db6d1cc6b227c4790513050fd1`。旧 P4、`shared/`、`service/`、`studio2/`、`adaptive/`、`stability/`、已有数据切分与 `t90` 均未改动。

## 修订记录（revise-movielab-ui-39-1 · F1–F6；revise-movielab-ui-39-2 · F5–F7；观众身份边界；revise-movielab-ui-39-3 · F8）

- **F1 错误不回落**：`shared/data-source.js` 仅在 `/api/info` 明确返回 `mode=synthetic` 时加载合成夹具；HTTP 非成功、网络错误、坏 JSON、缺失/未知 mode 一律在页面显示不可用，不请求 `synthetic-snapshot.json`。`serve.py` 的 snapshot 校验要求非空 `requests`、唯一 `requestId`、合法来源/版本与 archive 无画像/试换。
- **F2 双端同一次结果**：`contextDefaults` 的显式 `requestId`（及 uid/window/edition/source）优先且必须唯一匹配；矛盾或无匹配会报 `default-mismatch` / `ambiguous-request`，不借用其他请求。live/archive 两端初始只读服务端同一份 `/api/projection`，服务端每个 `(uid, window, edition)` 最多执行一次 ask；页面不会各自 ask 后用相同派生 ID 假装共享。
- **F3 数据加载顺序与本地状态**：用户端先等待请求/目录数据返回，再重建 movieMap 并读取本地状态；目录暂缺的合法 `movieId` 不会从想看、看过、日记或片单中永久删除，界面显示“片名不可用”与如实占位，刷新与切换观众后按 `movielab.user.v1.<uid>` 隔离恢复。
- **F4 不可用上下文清空详情**：来源为 archive 或 `profileAvailable=false` 时画像只显示不可用说明；未知观众在特征/画像中不保留上一位观众的预览行、评分、曲线或偏好条。发生屏蔽（`hiddenCount>0`）且缺少屏蔽前名次证据时不从屏蔽后 B 名次倒推 C 来源（`blockedInfoAvailable` 缺失、null 或 false 均不推断）。观察端历史前进不再把恢复误判为新导航（`popstate` 期间不 pushState），历史往返保持清空状态。
- **F5 图稿布局修正**：O1 首屏适配并留边；O5 改为上方宽散点、下方宽表；O6 主体恢复为以 0 为中心的 NDCG@10 差值分布直方图：横轴为候选 − 基线的差值、纵轴为人数、0 固定为居中单列，两侧按等宽区间计数（左珊瑚、右薄荷），保留三类计数摘要与逐用户差异表，稀疏样本按真实人数绘制、空区间不画假柱；O7 改为共用毫秒刻度的阶段瀑布，阶段按记录顺序耗时用累积偏移，存在阶段起点记录时用实值，缺失或部分记录不足以定位时显示不可用且不编造，总耗时独立保留；O3 月度兴趣改为纵轴 0%–100% 的占比折线，按「当月该类型影片记录数 / 当月全部有效影片记录数」计算，允许多类型分别计入，空月不绘制比例，保留日期筛选与评分记录联动；同时保留已通过的侧栏 7 个线性 SVG 图标与清晰激活态、右栏上下文卡两行压缩、U3 竖图标题置底、U4 取消想看圆形图标按钮。
- **F6 本机素材与重建快照链路**：按 `movieId` 读取显式 manifest 的本地许可图片（card/hero/detail/theme/stills），缺项保留占位，非合成模式绝不使用合成图，服务端只接受位于素材目录内的图片路径。删除 `collect_rebuild_asks.py` 中无效且会触发 `UnboundLocalError` 的 `del result_uid`；新增可移植替身测试实际调用采集器 `main`，覆盖非空 uid、去重、每个观众单次 ask、写出 JSONL 与转换到最小快照。`make_rebuild_snapshot.py` 继续作为纯本地转换并校验最小只读快照，支持 `ml32-mac-rebuild-1` 独立离线进程到双端快照的可执行链路。
- **观众身份边界（evidence-ui39-2-identity）**：快照校验拒绝 `viewer` 与 `contextDefaults.uid` 冲突，也拒绝 `contextDefaults.requestId`（含仅指定 requestId 的情况）指向另一观众的请求；不一致快照在服务启动时被拒绝（退出 2）。用户端与观察端初始绑定同样检查 viewer 与实际绑定请求/默认上下文归属，冲突时用户端显示「观众身份不一致」且不展示推荐、不提供写入入口、不创建/写入本地状态；观察端报告 `viewer-mismatch` 且不绑定任何请求。正常一致的 `RQ-001`/`RQ-002`/`RQ-003` 等上下文、人工切换观众与既有本地状态行为保持不变。
- **F8 初始化前/错误页禁用交互与保存守卫**：用户端仅在成功完成初始化（数据源、观众与快照、请求/目录、本地状态与首次渲染）后才开启交互；`renderError` 后统一关闭交互并清空弹窗/更多菜单。未就绪时忽略顶栏导航、搜索、输入/变更与键盘操作；`saveLocal` 额外校验 ready、快照目录、非 null/undefined 观众、声明观众一致与请求归属后才写入，防止覆盖原有 `movielab.user.v1.<uid>` 或产生 `movielab.user.v1.null` 键。身份不一致错误页与 `/api/info` 503 错误页实际点击顶栏不会跳转、不会写入且无页面异常，正常启动路径与已有交互保持。
- **F7 屏蔽请求缓存隔离**：默认（无 hidden）请求仍按 `(uid, window, edition)` 共享唯一一次 ask 结果并保留在只读投影；非空 hidden 请求从已缓存的默认榜独立过滤，A/B/C 均不补位，`hiddenCount` 记录实际被移除的不同影片数，`blockedInfoAvailable=false`，返回独立的临时视图标识且不写回默认投影、不改变默认上下文与身份，也不返回屏蔽清单（同时裁剪证据中不可见片目的条目）。重复相同屏蔽查询复用稳定结果且不追加 ask；`hidden` 非列表、非正整数、布尔值、越界值或多余字段一律 `invalid-request`；先默认后屏蔽与先屏蔽后默认两种调用顺序都保持默认榜与身份不变。

## 入口与启动

前端由只读本地服务 `frontend/serve.py` 提供；不要用 `file://` 直接打开页面（ES module 与相对 API 需要本地 HTTP 服务）。服务不记录请求日志，不把观众、请求号或榜单写进 URL。

```bash
# 1) 合成示例（默认；不连接真实模型）
python3 frontend/serve.py --port 8000

# 2) 本机最小只读快照（JSON，字段见下）；可选 --assets 提供许可素材
python3 frontend/serve.py --engine snapshot --snapshot-file <本机快照.json> \
  [--assets <含 assets.json 的素材目录>] [--asset-manifest <显式 manifest.json>]

# 3) 本机实时计算：每次询问只调用一次 movie_engine.session 的 ask(uid, hidden, preview=False)
python3 frontend/serve.py --engine live --installation <安装目录> --scratch <可写临时目录> \
  --catalogue <含 movies.csv 的目录> --window 80 --mode base --uid <观众 uid>

# 4) 显式存档（p4_archive.parse 读取单个可信 HTML；固定 t80 / cached；每榜最多 10 项，无完整画像或试换）
python3 frontend/serve.py --engine archive --archive <MovieLab-P4.html> --uid <默认观众 uid>
```

- 用户端入口：`http://127.0.0.1:8000/user/`
- 算法观察端入口：`http://127.0.0.1:8000/observer/`
- `--engine live` 需要本机已核验的安装目录与可写 scratch 目录；`--mode` 默认 `base`，仅接受 `base`/`all`/`w-only`；窗口仅 `70`/`80`。live 当前只使用 `ml32-display-1`；`ml32-mac-rebuild-1` 只能走独立离线进程后由 snapshot 模式读取，不能载入常驻服务。
- `--engine snapshot` 需要一个只含公开可展示字段的最小 JSON 快照（顶层至少含非空 `requests`，以及 `movies`、`users`、`contextDefaults` 等；`requestId` 必须唯一，archive 请求必须 `profileAvailable=false`。仓库内 `frontend/fixtures/synthetic-snapshot.json` 是合成示例，不得提交真实用户明细）。
- `--uid` 仅用于 live/archive 模式的默认观众；archive 需以 `--archive` 指向单个 MovieLab-P4.html 并指定默认观众（未知观众不提供画像或推荐）。错误时返回不可用，不会自动回退到合成数据。
- 接口：`GET /api/info`、`GET /api/snapshot`（仅 snapshot 模式）、`GET /api/projection`（live/archive 共享只读投影）、`POST /api/ask`（仅 live/archive 模式）、`GET /api/asset/<movieId>/<slot>`（仅显式许可素材）。`/api/ask` 在一次 `session` 调用的结果中同时取得 `a/b/c/source/edition/window/execution/routes`，没有通过三次请求拼接。

## 本机许可素材（F6）

非合成模式下页面只通过 `movieId` 映射显式 manifest 中的本地素材，不会生成、外发或提交真实影片图片。示例 `<assets>/assets.json`：

```json
{
  "M001": {
    "card": "M001/card.jpg",
    "hero": "M001/hero.jpg",
    "detail": "M001/detail.jpg",
    "theme": "M001/theme.jpg",
    "stills": ["M001/still0.jpg", "M001/still1.jpg", "M001/still2.jpg"]
  }
}
```

- 路径相对 `--assets` 目录；绝对路径、逃出目录、未知槽位或非图片后缀会被服务端拒绝并退出 2。manifests 中登记但本机缺失的文件不会报错，页面按槽位显示如实占位；未登记的影片同理，不会借用其他影片的图。
- 缺失 `hero` 等槽位时保留原有比例并显示占位文字；非合成模式任何位置都不渲染 `data-art="synthetic"` 素材。

## ml32-mac-rebuild-1 离线单次计算到双端最小只读快照（F6）

以下步骤在**已核验的 M4 外盘工作副本**执行（环境、依赖、`HOME`/`TMPDIR`/缓存与原始数据均按 `docs/convergence/MAC.md` 指向外盘；当前 Linux 沙箱没有这些私有输入，未实际运行真实 M4 计算）。**若当前工作区已经完成构建并看到 `MATCHED ml32-mac-rebuild-1 <sha256>`，不要重复执行构建或比较脚本，保留当时的 `$SHA` 与已核验产物，直接从第 2 步采集开始。** 不得混用 `ml32-display-1`，不得把候选载入 `serve.py` 常驻进程，也不为拿三榜对同一观众重复请求。

1. 仅在尚未构建或需要重新核验的工作区按 MAC.md 构建并确认候选匹配（必须看到 `MATCHED ml32-mac-rebuild-1 <sha256>`；已有 MATCHED 工作区跳过本步）：

```sh
export PYTHONDONTWRITEBYTECODE=1
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
export PYTHONPATH="$PWD/research:$PWD/adaptive:$PWD/roles:$PWD/stability:$PWD/discovery:$PYTHONPATH"
bash discovery/rebuild_mac.sh
python3 discovery/mac_candidate.py compare "$SHA"
python3 discovery/check_mac_quality.py
python3 discovery/check_mac_browser.py "$SHA"
```

2. 在独立新解释器中，对每个观众只调用一次 `ask(uid, hidden, preview=False)` 导出 JSONL。`collect_rebuild_asks.py` 复用已核验候选的摘要/布局检查与 `projector`，不修改受保护文件、不常驻、不生成模型；每行包含 `uid/source=rebuild/edition=ml32-mac-rebuild-1/window/execution/routes/a/b/c`：

```sh
# uids.txt 每行一个正整数 uid（可含 # 注释）
python3 frontend/tools/collect_rebuild_asks.py --digest "$SHA" --window 80 \
  --uids-file "$SCRATCH/uids.txt" --out "$SCRATCH/asks-80.jsonl"
python3 frontend/tools/collect_rebuild_asks.py --digest "$SHA" --window 70 \
  --uids-file "$SCRATCH/uids.txt" --out "$SCRATCH/asks-70.jsonl"
```

3. 将 JSONL 转成双端共用的最小只读快照（纯标准库离线转换，输出经 `serve.validate_snapshot_data` 校验；拒绝混入 `ml32-display-1`、重复/非法片名或超出契约的榜单；`profileAvailable=false`，不编造画像）：

```sh
python3 frontend/tools/make_rebuild_snapshot.py \
  --ask-output "$SCRATCH/asks-80.jsonl" \
  --catalogue "$ML32" --viewer "$VIEWER" \
  --out "$SCRATCH/rebuild-snapshot-80.json"
```

4. 启动双端只读界面并核对同一份快照上下文（`source=rebuild`、`edition=ml32-mac-rebuild-1`；用户端默认 C 与观察端 A/B/C 来自同一条记录）：

```sh
python3 frontend/serve.py --engine snapshot \
  --snapshot-file "$SCRATCH/rebuild-snapshot-80.json" \
  --assets "$LICENSED_ASSETS_DIR"
```

5. 合成契约验证（不依赖私有输入）：`frontend/tests/revise_test.py` 中的 `f6-collector` 用例用可移植替身模块实际调用采集器 `main`，覆盖非空 uid、去重、单次 ask、JSONL 写出与转换最小快照；`f6-rebuild` 用例验证工具接受合法 rebuild JSONL、生成可被 `serve.py` 启动并双端读取的最小快照、观察端画像不伪造、并拒绝混入 `ml32-display-1`；`f6-live`、`f6-assets` 用例验证单次 ask 共享投影、素材按 `movieId` 接入、缺项占位与路径逃逸拒绝；`f7` 用例验证屏蔽请求两种调用顺序、重复查询、无效输入与默认榜不变；`identity` 用例验证冲突快照的服务端拒绝、仅 requestId 属于他人、以及绕过服务端时双端绑定拒绝且用户端不展示不写入。

**该链路的已知边界**：`collect_rebuild_asks.py` 的真实执行需要 M4 外盘已核验的 `work/` 候选、`ML32` 目录与私有依赖，本沙箱只用可移植替身验证了实际 `main` 流程、语法检查与接口约定，不能声称已跑通真实 `ml32-mac-rebuild-1` 计算；`make_rebuild_snapshot.py` 与双端读取已用公开合成输入实测。

## 数据适配与界面约定

- 共享模块位于 `frontend/shared/`：`contract.js` 校验记录（archive 限 t80/cached/每榜≤10/无画像与试换；live/rebuild 的 A/B≤100、C≤10；C 必须来自 A∪B）；`policy.js` 复刻 `stability/display_policy.py` 的 20/21、50/51 分界及「先保留 B 的 10/6/7 名再由 A 去重补足」；`store.js` 是七区共享状态（同一次请求的四项上下文、过期异步 token 忽略、历史回溯、局部画像日期与全局开发窗分离、对比版本与当前版本分离）。
- 用户端默认 C，展示合成占位图仅用于合成示例；非合成模式只读许可素材或显示占位。本地想看、看过、观影日记与我的片单保存在 `localStorage` 的 `movielab.user.v1.<uid>` 下，按观众隔离，不接线上账户、不反馈给模型、不改变推荐次序。
- 观察端 A/B/C 使用同一份绑定结果；`routes` 只作为选择器执行路径展示，不解释为影片名次、候选池大小或阶段耗时。无匹配（含未知用户）时保留筛选并清空不相容详情；来源为 archive 或标记 `profileAvailable=false` 时不展示画像。
- 本轮按 U1–U6 图稿实现六个页面与操作；图稿未提供「一位试换」入口，因此未新增控件。archive 契约仍禁止试换；若后续接入既定条件成立的试换，应可撤销且不改原 C。
- 所有合成数据与合成测试均在界面中标注「合成示例」「非真实模型输出」；真实本机结果、已有研究汇总与合成示例分别以数据来源标签区分。

## 合成测试与复现

```bash
# 生成可公开的合成快照（22 部影片、7 位观众含未知用户、11 条请求与策略/版本/监控数据）
python3 frontend/tests/make_fixture.py

# 语法检查
for f in $(find frontend -name '*.js'); do node --check "$f"; done
python3 -m py_compile frontend/serve.py frontend/tests/*.py frontend/tools/*.py

# 页面冒烟（Chromium/Playwright；需要本机已安装 playwright 与 chromium）
python3 frontend/tests/_smoke.py

# 端到端合成走查（194 项检查：六页、七区、状态机、边界、历史、过期异步、图标/图表几何、F1–F7 回归）
python3 frontend/tests/browser_test.py

# 独立修订回归（112 项：F1 错误不回落、F2 显式上下文与单次 ask、F3 本地状态与 live 详情、F4 清空详情与屏蔽证据、
# F5 直方图/阶段瀑布/空月占比、F6 采集器替身与素材/离线重建快照工具、F7 屏蔽请求两种调用顺序与缓存隔离、
# 观众身份冲突的服务端校验与双端绑定拒绝、F8 错误页交互禁用与原键保护；含 fake live 服务与真实 Chromium）
python3 frontend/tests/revise_test.py
```

`browser_test.py`、`_smoke.py` 与 `revise_test.py` 会把本地截图/证据写入环境变量 `MOVIELAB_EVIDENCE_DIR` 指定的目录；未设置时写到系统临时目录下的 `movielab-evidence/`（仓库外）。截图与原件不提交到公开仓库。测试使用 1585×992 视口；界面按钮与状态由真实 Chromium 操作验证。

当前已在本机（Linux 沙箱，Playwright Chromium，synthetic 模式与合成快照/fake live 替身）实际通过：

- `make_fixture.py` 自检通过；
- `_smoke.py`：两端页面加载无 console/pageerror；
- `browser_test.py`：`SUMMARY passed=194 failed=0`；
- `revise_test.py`：`SUMMARY passed=112 failed=0`；
- `node --check`（全部 JS）、`py_compile`（`serve.py` 与工具/测试脚本）通过；
- 浏览器测试确认无外部请求、无控制台/页面错误，且各历史/筛选/过期响应/错误不回落分支通过。

## 未覆盖与限制（如实记录）

1. **未能读取 Mac 外盘与 13 张原图**：本会话运行在 Linux 云沙箱，`/Volumes/Aurora` 不存在；无法逐张打开 `approved-13/png/` 做同尺寸像素级视觉比对或 SHA-256 校验。页面按 `REFERENCES.md` 的布局、位置与比例实现，并由 1585×992 合成截图与布局断言验证；原图视觉差异需要用户或 ChatGPT 在外盘本机复核。
2. **未验证真实模型/真实数据联调**：本机没有私有 seed42/ML32 数据、`work/` 产物、LightGBM/真实模型和真实安装目录。`--engine live` 与 `--engine archive` 的适配代码已写入并通过 fake live 替身/合成存档契约测试，但没有真实引擎调用、真实 A/B/C、真实评分、真实返回 HTML 或真实性能验证；`serve.py` 的 live/archive 启动路径与 `collect_rebuild_asks.py` 的真实执行需要在具备本机安装、数据与已核验 `ml32-mac-rebuild-1` 的环境复跑。真实 M4 重建结果与真实页面仍需 ChatGPT/用户负责核对。
3. **未提交真实图稿、真实影片素材、真实用户/请求明细、模型、真实返回 HTML 或真实数据截图**到公开仓库；所有浏览器截图与原件只留在本地/外盘。素材通道仅用公开合成 PNG 验证了 manifest、接口、缺项占位与路径拒绝，未验证真实许可素材的焦点、裁切与色调。
4. **一位试换**：本轮图稿与 PLAN 复核路径未要求新增界面，未实现 UI 入口；仅保留 archive 禁止试换的契约校验。如需验收此能力，需在具备完整历史和片目的本机环境单独核对「仅原条件成立时启用、可撤销、不改原 C」。
5. **真实素材/图的视觉表现**：合成示例使用抽象 SVG 占位图；`ml32-mac-rebuild-1` 最小快照只含目录元信息与有序榜，不含画像、探索片目、特征或监控聚合（相关页面如实显示不可用/空状态，不编造）。
