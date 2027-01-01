# MovieLab 双前端（U1–U6 / O1–O7）

本目录是本轮 `movielab-ui-39` 的独立前端实现，基线为 `integration/movielab-unified-39 @ 338b3fd1af575ce85a1bdf551201d7e4be9d7c30`，设计说明来自 `design/movielab-ui-39 @ b0b8af944cbb30db6d1cc6b227c4790513050fd1`。旧 P4、`shared/`、`service/`、`studio2/`、`adaptive/`、`stability/`、已有数据切分与 `t90` 均未改动。

## 入口与启动

前端由只读本地服务 `frontend/serve.py` 提供；不要用 `file://` 直接打开页面（ES module 与相对 API 需要本地 HTTP 服务）。服务不记录请求日志，不把观众、请求号或榜单写进 URL。

```bash
# 1) 合成示例（默认；不连接真实模型）
python3 frontend/serve.py --port 8000

# 2) 本机最小只读快照（JSON，字段见下）
python3 frontend/serve.py --engine snapshot --snapshot-file <本机快照.json>

# 3) 本机实时计算：每次询问只调用一次 movie_engine.session 的 ask(uid, hidden, preview=False)
python3 frontend/serve.py --engine live --installation <安装目录> --scratch <可写临时目录> \
  --catalogue <含 movies.csv 的目录> --window 80 --mode base --uid <观众 uid>

# 4) 显式存档（固定 t80 / cached；每榜最多 10 项，无完整画像或试换）
python3 frontend/serve.py --engine archive --archive <显式存档目录>
```

- 用户端入口：`http://127.0.0.1:8000/user/`
- 算法观察端入口：`http://127.0.0.1:8000/observer/`
- `--engine live` 需要本机已核验的安装目录与可写 scratch 目录；`--mode` 默认 `base`，仅接受 `base`/`all`/`w-only`；窗口仅 `70`/`80`。
- `--engine snapshot` 需要一个只含公开可展示字段的最小 JSON 快照（顶层至少含 `requests`，以及 `movies`、`users`、`themes`、`explore`、`features`、`featureLineage`、`strategies`、`experimentRecords`、`versions`、`monitoring`、`contextDefaults` 等；仓库内 `frontend/fixtures/synthetic-snapshot.json` 是合成示例，不得提交真实用户明细）。
- `--uid` 仅用于 live/archive 模式的默认观众；未知观众不提供画像或推荐。错误时返回不可用，不会自动回退到合成数据。
- 接口：`GET /api/info`、`GET /api/snapshot`（仅 snapshot 模式）、`POST /api/ask`（仅 live/archive 模式）。`/api/ask` 在一次 `session` 调用中同时取得 `a/b/c/source/edition/window/execution/routes`，没有通过三次请求拼接。

## 数据适配与界面约定

- 共享模块位于 `frontend/shared/`：`contract.js` 校验记录（archive 限 t80/cached/每榜≤10/无画像与试换；live/rebuild 的 A/B≤100、C≤10；C 必须来自 A∪B）；`policy.js` 复刻 `stability/display_policy.py` 的 20/21、50/51 分界及「先保留 B 的 10/6/7 名再 A 去重补足」；`store.js` 是七区共享状态（同一次请求的四项上下文、过期异步 token 忽略、历史回溯、局部画像日期与全局开发窗分离、对比版本与当前版本分离）。
- 用户端默认 C，展示合成占位图仅用于合成示例；非合成模式不生成图片，缺图/缺时长/缺剧照保留比例并显示占位与如实文字。本地想看、看过、观影日记与我的片单保存在 `localStorage` 的 `movielab.user.v1.<uid>` 下，按观众隔离，不接线上账户、不反馈给模型、不改变推荐次序。
- 观察端 A/B/C 使用同一份绑定结果；`routes` 只作为选择器执行路径展示，不解释为影片名次、候选池大小或阶段耗时。无匹配（含未知用户）时保留筛选并清空不相容详情。
- 本轮按 U1–U6 图稿实现六个页面与操作；图稿未提供「一位试换」入口，因此未新增控件。archive 契约仍禁止试换；若后续接入既定条件成立的试换，应可撤销且不改原 C。
- 所有合成数据与合成测试均在界面中标注「合成示例」「非真实模型输出」；真实本机结果、已有研究汇总与合成示例分别以数据来源标签区分。

## 合成测试与复现

```bash
# 生成可公开的合成快照（22 部影片、7 位观众含未知用户、11 条请求与策略/版本/监控数据）
python3 frontend/tests/make_fixture.py

# 语法检查
node --check frontend/user/user-app.js
node --check frontend/observer/observer-app.js
for f in frontend/shared/*.js; do node --check "$f"; done
python3 -m py_compile frontend/serve.py

# 页面冒烟（Chromium/Playwright；需要本机已安装 playwright 与 chromium）
python3 frontend/tests/_smoke.py

# 端到端合成走查（177 项检查：六页、七区、状态机、边界、历史、过期异步、无外发请求、无控制台错误）
python3 frontend/tests/browser_test.py
```

`browser_test.py` 与 `_smoke.py` 会把本地截图写入环境变量 `MOVIELAB_EVIDENCE_DIR` 指定的目录；未设置时写到系统临时目录下的 `movielab-evidence/`（仓库外）。截图与原件不提交到公开仓库。测试使用 1585×992 视口；界面按钮与状态由真实 Chromium 操作验证。

当前已在本机（Linux 沙箱，Playwright Chromium，synthetic 模式）实际通过：

- `make_fixture.py` 自检通过；
- `_smoke.py`：两端页面加载无 console/pageerror；
- `browser_test.py`：`SUMMARY passed=177 failed=0`；
- `node --check`（全部新增 JS）与 `py_compile`（`serve.py`）通过；
- 浏览器测试确认无外部请求、无控制台/页面错误，且各历史/筛选/过期响应分支通过。

## 未覆盖与限制（如实记录）

1. **未能读取 Mac 外盘与 13 张原图**：本会话运行在 Linux 云沙箱，`/Volumes/Aurora` 不存在；无法逐张打开 `approved-13/png/` 做同尺寸像素级视觉比对或 SHA-256 校验。页面按 `REFERENCES.md` 的布局、位置与比例实现，并由 1585×992 合成截图与布局断言验证；原图视觉差异需要用户或 ChatGPT 在外盘本机复核。
2. **未验证真实模型/真实数据联调**：本机没有私有 seed42/ML32 数据、`work/` 产物、LightGBM/真实模型和真实安装目录。`--engine live` 与 `--engine archive` 的适配代码已写入并做语法检查，但没有真实引擎调用、真实 A/B/C、真实评分、真实返回 HTML 或真实性能验证；`serve.py` 的 live/archive 启动路径需要在具备本机安装与数据的环境复跑。
3. **未提交真实图稿、真实影片素材、真实用户/请求明细、模型、真实返回 HTML 或真实数据截图**到公开仓库；所有浏览器截图与原件只留在本地/外盘。
4. **一位试换**：本轮图稿与 PLAN 复核路径未要求新增界面，未实现 UI 入口；仅保留 archive 禁止试换的契约校验。如需验收此能力，需在具备完整历史和片目的本机环境单独核对「仅原条件成立时启用、可撤销、不改原 C」。
5. **真实素材/图的视觉表现**：合成示例使用抽象 SVG 占位图，不代表真实电影图的焦点、裁切或色调；在真实数据接入后需按图稿检查图片焦点与缺图占位。
