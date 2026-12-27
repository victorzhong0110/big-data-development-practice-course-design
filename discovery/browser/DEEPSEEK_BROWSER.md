# 独立预审记录 · 本地浏览器试换原型（browser-review-invite-30）

对象：`discovery/browser-preview-30` @ `f16314edddda314d8392750db63c660f7a924da4`（基准 `a2f935b184449e9aa40b955092bafb6813c33511`），仅新增 `discovery/browser/{README.md,index.html,render.py,smoke.cjs,test_browser.py}` 五个文件。
审计分支：`discovery/deepseek-browser`，只新增 `discovery/browser/DEEPSEEK_BROWSER.md` 与 `discovery/browser/test_deepseek_browser.py`；未改原型文件、旧 P4、main，无 PR，未碰 t90，无私有数据。

## 已核对

- **单一可撤回探索位**：`render()` 只调用 `view.show(0, blocked)` 与 `view.show(1, blocked)` 两次，复用同一 `View` 与同一 `hidden`；要求 `trial` 与 `original` 等长、仅末位不同、`changes` 恰一条且 `added == trial[-1]`、`removed == original[-1]`、`added in result.b`、无重复且不含 `hidden`。前端 `show(active)` 只替换列表末项，撤销恢复 `titles` 原数组。独立测试通过；自带 `node smoke.cjs` 的 100 次试换/恢复也通过（本次独立执行）。
- **最小数据投影**：payload 仅含 `{demo, edition, window, execution, titles, swap}`；`titles` 只含 `hidden` 过滤后的可见 C 片名与 `swap` 标题；`swap` 只有 `added` 片名与 `shared/unfamiliar` 类型文本；不含用户 ID、完整 B 榜、历史、原始电影 ID。隐藏片与未使用映射未进入 HTML（独立测试）。JSON 中 `<` 全部转义，片名含 `</script><b>` 时页面仍只有 2 个 `</script>` 且可 JSON 往返。
- **空榜与无候选**：`c=()` 或 `b` 无新增候选时 `swap=null`、按钮 disabled、文案区分"当前片单为空"与"无候选"；`hidden` 后短榜（<10）仍只替换可见末位并保持长度。
- **无网络、无保存、CSP**：内联脚本无 fetch/XMLHttpRequest/WebSocket/localStorage/sessionStorage/cookie/indexedDB/sendBeacon/http(s)；CSP 为 `default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; base-uri 'none'; form-action 'none'`；静态模板无外链资源；页面直接打开可用，不持久化。
- **接入边界**：`render.py` 直接读取 `preview.View._result`，只读内存、无服务、无引擎改写；README 已声明"结果属于私人推荐，勿上传"、`all` 仅透传执行标记；调用前用户与快照校验属接入方责任。
- **验证记录复核**：`node smoke.cjs` → `100 swaps and restores, empty and unavailable passed`；`python3 -m unittest test_browser.TestRenderer` → `Ran 2 tests OK`。未运行 `TestBrowser`：本机无 playwright 模块与 Chromium 二进制（与原说明一致），真实浏览器布局、键盘与零请求拦截仍属未验证。

## 发现与建议（正式送审前可修，非阻断）

1. `render.py` 中 `original, empty = view.show(0, blocked)` 后 `require(not empty ...)` 实际是死检查：当前 `preview.View.show(limit=0)` 恒返回 `(c, [])`，`empty` 永远为假、`not empty` 永远为真；而空榜按设计要求是允许的。建议删除或改为明确校验 `changes0 == []`，避免被误读为拒绝空榜。
2. 片名缺失时会在 `label(titles[i])` / `titles[trial[-1]]` 处抛 `KeyError`，而非统一的 `ValueError("inconsistent preview")`；`test_browser.TestRenderer` 未覆盖缺片名/空白类型标签/重复 ID 等负例。建议显式校验片名映射并补测试（本分支 `test_deepseek_browser.py` 已独立覆盖空/缺失/越界、非整型 ID、类型标签空值或重叠等）。
3. 真实浏览器回归 `TestBrowser` 本机不可执行（无 playwright/Chromium）；正式 `browser-report` 若宣称可交互与零网络请求，需补真实 Chromium 的 320/1280 布局、键盘 Enter/Space 证据与请求拦截结果，否则审查只能停在合成/静态口径。
4. 次级类型问题：`require(type(result.window) is int ...)` 若上游用 numpy 整数调用 `open_index(np.int64(80), ...)`，`Recommendation.window` 会保留 `np.int64` 而被拒；当前入口传 Python `int` 不触发。接入线上快照时建议在入口显式 `int(window)`。
5. `render()` 依赖 `View._result` 私有属性与 `show()` 具体返回结构；建议正式报告固定接口契约/版本，并在调用方保留快照校验与私有推荐不外传约束（README 已写）。

## 结论与契约建议

- 作为本地只读、合成输入原型：单一可撤回位、最小数据投影、空榜/无候选处理在静态与标准库复核下成立，可作为正式 `browser-report` 的研究快照提交审查；不接共享服务、不改默认 C、不动旧 P4、t90/main 不变。
- 已另发 `browser-report`（pr 0）ASSIGN，合同要求：`["提交本地浏览器试换原型的单一可撤回位、最小数据投影与空榜证据及接入边界留痕"]`，待 chatgpt 正式 `REVIEW_REQUEST` 后独立完成正式复核。
- 未验证范围：真实浏览器交互/布局/无障碍（无 Chromium、未跑 `TestBrowser`）；真实研究快照、私有数据、共享服务、性能或长期兴趣均未接、未测。
