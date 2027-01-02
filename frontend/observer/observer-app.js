import { createDataSource } from '../shared/data-source.js';
import { createObserverStore } from '../shared/store.js';
import { WORKSPACES, SOURCE_LABEL } from '../shared/constants.js';
import { routeEntries, validateRecord } from '../shared/contract.js';
import { prefixSize, composeC, policyText, cSourceForMovie } from '../shared/policy.js';
import { esc, fmtMs, fmtScore, fmtPct, isNum, monthLabel } from '../shared/format.js';

const els = {
  app: document.getElementById('app'),
  main: document.getElementById('main'),
  rightbar: document.getElementById('rightbar'),
  statusbar: document.getElementById('statusbar'),
  crumbs: document.getElementById('crumbWorkspace'),
  userSelect: document.getElementById('userSelect'),
  editionSelect: document.getElementById('editionSelect'),
  contextChips: document.getElementById('contextChips'),
  btnBack: document.getElementById('btnBack'),
  btnForward: document.getElementById('btnForward'),
  toast: document.getElementById('toast'),
};

let source = null;
let snapshot = null;
let store = null;
let movieMap = new Map();
let userMap = new Map();
let lastPushedIndex = 0;
let toastTimer = null;
const uiState = { liveUid: '', liveError: '', liveBusy: false };
const canvasView = { x: 0, y: 0, scale: 1 };
let canvasFitted = false;
let dragState = null;

const COLORS = ['#7fb8ff', '#7ee2b8', '#ffb86b', '#ff8fb1', '#c9a6ff', '#f2d16b', '#8fd3ff', '#ff9f7a'];

const CANVAS_NODES = [
  { id: 'movielens', label: 'MovieLens', layer: '离线构建', x: 56, y: 62, target: 'features', desc: '离线构建层的只读数据入口（合成示例节点）。' },
  { id: 'spark', label: 'Spark ETL', layer: '离线构建', x: 264, y: 62, target: 'features', desc: '离线清洗与时间截断（合成示例节点）。' },
  { id: 'features', label: '特征工程', layer: '离线构建', x: 472, y: 62, target: 'features', desc: '生成用户、类型与召回打分特征（合成示例节点）。' },
  { id: 'model', label: '模型与索引', layer: '离线构建', x: 680, y: 62, target: 'versions', desc: '冻结模型与只读索引；进入模型版本对比。' },
  { id: 'profile', label: '画像', layer: '单次推荐', x: 56, y: 330, target: 'profile', desc: '当前请求观众的画像；进入用户画像工作台。' },
  { id: 'ease', label: 'EASE', layer: '单次推荐', x: 252, y: 236, target: 'features', featureId: 'f_ease_score', desc: 'EASE 召回通道（只读选择器执行路径）。' },
  { id: 'itemcf', label: 'ItemCF', layer: '单次推荐', x: 252, y: 310, target: 'features', featureId: 'f_itemcf_score', desc: 'ItemCF 召回通道。' },
  { id: 'als', label: 'ALS', layer: '单次推荐', x: 252, y: 384, target: 'features', featureId: 'f_als_score', desc: 'ALS 召回通道。' },
  { id: 'tags', label: 'Tags', layer: '单次推荐', x: 252, y: 458, target: 'features', featureId: 'f_tag_sim', desc: '标签召回通道。' },
  { id: 'pool', label: '候选池', layer: '单次推荐', x: 458, y: 346, target: 'rankings', desc: '一次请求的去重候选池；进入推荐链路并选中对应电影。' },
  { id: 'A', label: 'A 固定融合', layer: '单次推荐', x: 652, y: 286, target: 'rankings', policy: 'A', desc: 'A 榜：4:1:1:1 名次融合。' },
  { id: 'B', label: 'B 学习精排', layer: '单次推荐', x: 652, y: 414, target: 'rankings', policy: 'B', desc: 'B 榜：在候选并集上的学习精排。' },
  { id: 'C', label: 'C 分组补位', layer: '单次推荐', x: 856, y: 350, target: 'rankings', policy: 'C', desc: 'C 榜：按历史长度保留 B 前缀并从 A 去重补足。' },
];

const CANVAS_EDGES = [
  ['movielens', 'spark', false],
  ['spark', 'features', false],
  ['features', 'model', false],
  ['profile', 'ease', false],
  ['profile', 'itemcf', false],
  ['profile', 'als', false],
  ['profile', 'tags', false],
  ['ease', 'pool', false],
  ['itemcf', 'pool', false],
  ['als', 'pool', false],
  ['tags', 'pool', false],
  ['pool', 'A', false],
  ['pool', 'B', false],
  ['A', 'C', false],
  ['B', 'C', false],
  ['features', 'profile', true],
  ['model', 'pool', true],
  ['features', 'ease', true],
];

function $(sel, root = document) { return root.querySelector(sel); }
function $$(sel, root = document) { return [...root.querySelectorAll(sel)]; }

function rebuildMaps() {
  movieMap = new Map((snapshot.movies || []).map((m) => [String(m.movieId), m]));
  userMap = new Map((snapshot.users || []).map((u) => [String(u.uid), u]));
}

function movieById(id) {
  const key = String(id);
  return movieMap.get(key) || {
    movieId: key, title: `片名不可用（#${key}）`, year: null, genres: [], durationMin: null,
    synopsis: '', cast: [], stills: [], art: null,
  };
}

function movieTitle(id) { return movieById(id).title; }
function userById(uid) { return uid == null ? null : userMap.get(String(uid)); }

function showToast(msg) {
  if (!els.toast) return;
  els.toast.textContent = msg;
  els.toast.classList.add('is-show');
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => els.toast.classList.remove('is-show'), 2200);
}

function noMatchText(s) {
  switch (s.noMatchReason) {
    case 'unknown-user': return '不可用：未知用户（不提供伪个性化结果）';
    case 'loading': return '正在绑定匹配结果…';
    case 'request-failed': return '请求失败（不自动切换数据源）';
    case 'invalid-response': return '返回记录不符合契约（不自动切换数据源）';
    case 'ambiguous-request': return '同一观众、窗口与版本存在多条请求，无法唯一绑定；已保留筛选并清空不相容详情。';
    case 'default-mismatch': return '初始上下文的请求标识与观众/窗口/版本不一致，无法唯一绑定；不会串用其他请求。';
    case 'viewer-mismatch': return '初始上下文的观众与请求所属观众不一致，已拒绝展示或写入；不会串用其他观众的数据。';
    case 'no-request': return '当前筛选没有匹配请求；已保留筛选并清空不相容详情。';
    default: return '当前没有匹配结果。';
  }
}

function workspaceLabel(id) {
  return WORKSPACES.find((w) => w.id === id)?.label || id;
}

function dataSourceLabel() {
  if (!snapshot) return '';
  if (snapshot.synthetic) return '合成示例（非真实模型输出）';
  if (source?.mode === 'archive') return '显式存档（只读，cached）';
  if (source?.mode === 'live') return '本机实时计算（只读）';
  return snapshot.label || '本机只读快照';
}

/* ---------- global chrome ---------- */
function renderTopbar() {
  const s = store.getState();
  const c = s.context;
  els.crumbs.textContent = workspaceLabel(s.workspace);
  document.querySelectorAll('.side-btn').forEach((btn) => {
    const on = btn.dataset.workspace === s.workspace;
    btn.classList.toggle('is-active', on);
    if (on) btn.setAttribute('aria-current', 'page'); else btn.removeAttribute('aria-current');
  });
  // user select: all snapshot users, plus current filter uid if missing
  const users = (snapshot.users || []).map((u) => ({ uid: String(u.uid), name: u.name || `观众 ${u.uid}`, unknown: Boolean(u.unknown) }));
  if (s.filter.uid && !users.some((u) => u.uid === String(s.filter.uid))) {
    users.push({ uid: String(s.filter.uid), name: `观众 ${s.filter.uid}`, unknown: false });
  }
  if (!users.length) users.push({ uid: '', name: '未装入观众', unknown: false });
  const userOpts = users.map((u) => `<option value="${esc(u.uid)}"${String(s.filter.uid ?? '') === u.uid ? ' selected' : ''}>${esc(u.name)}（${esc(u.uid || '—')}）${u.unknown ? ' · 未知' : ''}</option>`).join('');
  els.userSelect.innerHTML = userOpts;
  if (String(s.filter.uid ?? '') !== '' || users.every((u) => u.uid !== '')) {
    els.userSelect.value = String(s.filter.uid ?? '');
  }
  els.userSelect.disabled = users.length === 1 && users[0].uid === '';
  // window buttons
  $$('.window-seg button').forEach((btn) => {
    btn.classList.toggle('is-active', Number(btn.dataset.window) === s.filter.window);
  });
  // edition select
  const editions = [...new Set([...(snapshot.editions || []), s.filter.edition].filter(Boolean))];
  if (!editions.length) editions.push('ml32-display-1');
  els.editionSelect.innerHTML = editions.map((ed) => `<option value="${esc(ed)}"${ed === s.filter.edition ? ' selected' : ''}>${esc(ed)}</option>`).join('');
  els.editionSelect.value = s.filter.edition || editions[0];
  // history
  const hist = store.getHistory();
  els.btnBack.disabled = !hist.canBack;
  els.btnForward.disabled = !hist.canForward;
  // chips
  const pending = Boolean(s.loading);
  els.contextChips.innerHTML = `<span class="chip${pending ? ' is-pending' : ''}" data-chip="request">请求 <b>${esc(c.requestId || (pending ? '载入中…' : '—'))}</b></span><span class="chip${pending ? ' is-pending' : ''}" data-chip="source">来源 <b>${esc(c.source || (pending ? '载入中…' : '—'))}</b></span>`;
  els.app.dataset.workspace = s.workspace;
  els.app.dataset.synthetic = String(Boolean(snapshot.synthetic));
  els.app.dataset.sourceMode = source?.mode || '';
  els.app.dataset.contextUid = c.uid ?? '';
  els.app.dataset.contextRequest = c.requestId ?? '';
  els.app.dataset.contextWindow = c.window ?? '';
  els.app.dataset.contextEdition = c.edition ?? '';
  els.app.dataset.contextSource = c.source ?? '';
}

function renderStatusbar() {
  const s = store.getState();
  const warnings = source?.warnings?.length ? ` · 记录警告 ${source.warnings.length}` : '';
  const label = dataSourceLabel();
  const origin = s.bound?.requestIdOrigin === 'local' ? ' · 请求号：本地稳定标识' : '';
  els.statusbar.innerHTML = `<div class="status-group" data-status-label><span>本地 · 只读 · 数据来源：${esc(label)}${esc(warnings)}</span></div>
    <div class="status-group"><span>请求 ${esc(s.context.requestId || '—')}${esc(origin)}</span><span>执行 ${esc(s.context.execution || '—')}</span><span>窗口 ${s.context.window != null ? 't' + esc(s.context.window) : '—'}</span><span>版本 ${esc(s.context.edition || '—')}</span></div>`;
}

function contextCardHtml() {
  const s = store.getState();
  const c = s.context;
  const originTag = s.bound?.requestIdOrigin === 'local' ? ' <span class="tag" title="引擎未提供请求号，由本机装入快照时分配稳定标识">本地标识</span>' : '';
  const note = s.noMatchReason
    ? `<div class="rb-note">${esc(noMatchText(s))}</div>`
    : (s.loading ? '<div class="rb-note">正在绑定匹配结果；旧详情已清空。</div>' : '');
  return `<div class="ctx-card${s.noMatchReason ? ' is-no-match' : ''}" data-context-card data-right-uid="${esc(c.uid ?? '')}" data-right-request="${esc(c.requestId ?? '')}" data-right-window="${esc(c.window ?? '')}" data-right-edition="${esc(c.edition ?? '')}" data-right-source="${esc(c.source ?? '')}">
    <div class="ctx-head"><span class="rb-title">当前上下文</span><span class="ctx-tag">只读</span></div>
    <div class="ctx-line"><span class="ctx-k">观众</span><b data-ctx="uid">${esc(c.uid ?? '—')}</b><span class="ctx-k">窗口</span><span data-ctx="window">${c.window != null ? 't' + esc(c.window) : '—'}</span><span class="ctx-k">版本</span><span data-ctx="edition">${esc(c.edition ?? '—')}</span></div>
    <div class="ctx-line"><span class="ctx-k">请求</span><span class="mono" data-ctx="requestId">${esc(c.requestId ?? '—')}</span>${originTag}<span class="ctx-k">来源</span><span data-ctx="source">${esc(c.source ?? '—')}${c.execution ? ' · ' + esc(c.execution) : ''}</span></div>
    ${note}
  </div>`;
}

/* ---------- render root ---------- */
function render() {
  if (!store) return;
  const s = store.getState();
  renderTopbar();
  if (!els.main) return;
  if (s.workspace === 'overview') renderOverview(s);
  else if (s.workspace === 'features') renderFeatures(s);
  else if (s.workspace === 'profile') renderProfile(s);
  else if (s.workspace === 'rankings') renderRankings(s);
  else if (s.workspace === 'lab') renderLab(s);
  else if (s.workspace === 'versions') renderVersions(s);
  else if (s.workspace === 'monitoring') renderMonitoring(s);
  renderRightbar(s);
  renderStatusbar();
  if (s.workspace === 'overview') applyCanvasTransform();
  if (s.workspace === 'rankings') requestAnimationFrame(drawRankLines);
}

/* ---------- O1 overview ---------- */
function nodeMetaText(node, s) {
  const b = s.bound;
  switch (node.id) {
    case 'movielens': return 'MovieLens 32M（只读）';
    case 'spark': return '离线构建 · 时间截断';
    case 'features': return '特征血缘工作台';
    case 'model': return '模型与索引（只读）';
    case 'profile': {
      if (!s.context.uid) return '无匹配 · 不可用';
      const u = userById(s.context.uid);
      if (u?.unknown) return '未知观众 · 不可用';
      if (!s.bound) return `${s.context.uid} · 无匹配请求，画像不可用`;
      const hc = s.bound.historyCount != null ? s.bound.historyCount : null;
      return `${s.context.uid} · ${hc != null ? hc + ' 条历史' : '历史不可用'}`;
    }
    case 'ease': case 'itemcf': case 'als': case 'tags': {
      const key = { ease: 'EASE', itemcf: 'ItemCF', als: 'ALS', tags: 'Tags' }[node.id];
      const ch = (b?.candidates?.channels || []).find((c) => c.key === key);
      return ch ? `召回 ${ch.count} 项` : '召回池统计不可用';
    }
    case 'pool': return b ? (b.candidates?.dedup != null ? `去重 ${b.candidates.dedup} 项` : '候选统计不可用') : '无匹配请求';
    case 'A': return b ? `${b.a.length} 项 · 固定融合` : '无匹配请求';
    case 'B': return b ? `${b.b.length} 项 · 学习精排` : '无匹配请求';
    case 'C': return b ? `${b.c.length} 项 · 默认展示` : '无匹配请求';
    default: return '';
  }
}

function canvasGraphHtml(s) {
  const selectedId = s.selection.overviewNode || 'pool';
  const nodeMap = new Map(CANVAS_NODES.map((n) => [n.id, n]));
  const edges = CANVAS_EDGES.map(([from, to, dashed]) => {
    const a = nodeMap.get(from); const b = nodeMap.get(to);
    const x1 = a.x + 74, y1 = a.y + 24, x2 = b.x + 74, y2 = b.y + 24;
    const mx = (x1 + x2) / 2;
    const d = `M${x1} ${y1} C${mx} ${y1}, ${mx} ${y2}, ${x2} ${y2}`;
    const active = from === selectedId || to === selectedId;
    return `<path class="canvas-edge${dashed ? ' is-dashed' : ''}${active ? ' is-active' : ''}" data-edge="${from}->${to}" d="${d}"/>`;
  }).join('');
  const nodes = CANVAS_NODES.map((n) => {
    const on = n.id === selectedId;
    return `<button type="button" class="canvas-node${on ? ' is-selected' : ''}" data-action="canvas-select" data-node="${n.id}" style="left:${n.x}px;top:${n.y}px" aria-pressed="${on}">
      <span class="node-name">${esc(n.label)}</span>
      <span class="node-meta">${esc(nodeMetaText(n, s))}</span>
    </button>`;
  }).join('');
  const miniNodes = CANVAS_NODES.map((n) => {
    const x = n.x * (132 / 1120); const y = n.y * (84 / 650);
    const w = 148 * (132 / 1120); const h = 38 * (84 / 650);
    return `<rect class="mini-node${n.id === selectedId ? ' is-selected' : ''}" x="${x.toFixed(1)}" y="${y.toFixed(1)}" width="${w.toFixed(1)}" height="${h.toFixed(1)}" rx="1.5"/>`;
  }).join('');
  return { edges, nodes, miniNodes };
}

function renderOverview(s) {
  const graph = canvasGraphHtml(s);
  const collapsed = s.selection.overviewCollapsed;
  els.main.innerHTML = `<div class="ws-head">
      <div>
        <h1 class="ws-title">系统总览</h1>
        <p class="ws-sub">上层离线构建、下层单次推荐；点选看右侧详情，双击进入工作区。</p>
      </div>
      <div class="ws-tabs" role="tablist" aria-label="总览控制">
        <button type="button" data-action="canvas-fit">适配画布</button>
        <button type="button" data-action="canvas-locate">定位所选</button>
      </div>
    </div>
    ${s.noMatchReason ? `<div class="notice notice-warn" data-no-match="${esc(s.noMatchReason)}">${esc(noMatchText(s))} 画布仍可浏览，但节点计数显示不可用。</div>` : ''}
    <div class="canvas-wrap">
      <div class="canvas-viewport" id="canvasViewport" aria-label="推荐链路全景画布">
        <div class="canvas-world" id="canvasWorld" data-x="0" data-y="0" data-scale="1">
          <svg class="canvas-edges" viewBox="0 0 1120 650" aria-hidden="true">${graph.edges}</svg>
          ${graph.nodes}
        </div>
      </div>
      <div class="canvas-hint">拖动画布平移 · 滚轮缩放 · 双击节点进入工作区</div>
      <div class="canvas-controls" aria-label="画布控制">
        <button type="button" data-action="canvas-zoom-out" aria-label="缩小">−</button>
        <button type="button" data-action="canvas-zoom-in" aria-label="放大">＋</button>
        <button type="button" data-action="canvas-pan-left" aria-label="向左平移">←</button>
        <button type="button" data-action="canvas-pan-right" aria-label="向右平移">→</button>
        <button type="button" data-action="canvas-pan-up" aria-label="向上平移">↑</button>
        <button type="button" data-action="canvas-pan-down" aria-label="向下平移">↓</button>
        <button type="button" data-action="canvas-fit">适配</button>
        <button type="button" data-action="canvas-locate">定位</button>
      </div>
      <div class="canvas-minimap" aria-hidden="true">
        <svg viewBox="0 0 132 84">${graph.miniNodes}<rect class="mini-view" x="0" y="0" width="132" height="84"/></svg>
      </div>
    </div>`;
  if (!canvasFitted) {
    fitCanvas();
    canvasFitted = true;
  }
}

function applyCanvasTransform() {
  const vp = document.getElementById('canvasViewport');
  const world = document.getElementById('canvasWorld');
  if (!vp || !world) return;
  world.style.transform = `translate(${canvasView.x.toFixed(1)}px, ${canvasView.y.toFixed(1)}px) scale(${canvasView.scale.toFixed(3)})`;
  world.dataset.x = canvasView.x.toFixed(1);
  world.dataset.y = canvasView.y.toFixed(1);
  world.dataset.scale = canvasView.scale.toFixed(3);
  vp.dataset.scale = canvasView.scale.toFixed(3);
  const mini = document.querySelector('.mini-view');
  if (mini) {
    const worldW = 1120; const worldH = 650; const mw = 132; const mh = 84;
    const vw = vp.clientWidth || 1000; const vh = vp.clientHeight || 600;
    const rx = (-canvasView.x / canvasView.scale) / worldW * mw;
    const ry = (-canvasView.y / canvasView.scale) / worldH * mh;
    const rw = (vw / canvasView.scale) / worldW * mw;
    const rh = (vh / canvasView.scale) / worldH * mh;
    mini.setAttribute('x', Math.max(0, Math.min(mw, rx)).toFixed(1));
    mini.setAttribute('y', Math.max(0, Math.min(mh, ry)).toFixed(1));
    mini.setAttribute('width', Math.max(4, Math.min(mw, rw)).toFixed(1));
    mini.setAttribute('height', Math.max(4, Math.min(mh, rh)).toFixed(1));
  }
}

function clampCanvasScale(v) { return Math.max(0.55, Math.min(1.8, v)); }

function zoomCanvas(factor) {
  const vp = document.getElementById('canvasViewport');
  if (!vp) return;
  const cx = vp.clientWidth / 2; const cy = vp.clientHeight / 2;
  const old = canvasView.scale;
  const next = clampCanvasScale(old * factor);
  if (next === old) return;
  // keep world point under viewport center stationary
  const wx = (cx - canvasView.x) / old;
  const wy = (cy - canvasView.y) / old;
  canvasView.scale = next;
  canvasView.x = cx - wx * next;
  canvasView.y = cy - wy * next;
  applyCanvasTransform();
}

function fitCanvas() {
  const vp = document.getElementById('canvasViewport');
  if (!vp) return;
  const w = vp.clientWidth; const h = vp.clientHeight;
  const scale = clampCanvasScale(Math.min((w - 48) / 1120, (h - 48) / 650));
  canvasView.scale = scale;
  canvasView.x = (w - 1120 * scale) / 2;
  canvasView.y = (h - 650 * scale) / 2;
  applyCanvasTransform();
}

function locateNode(nodeId) {
  const vp = document.getElementById('canvasViewport');
  if (!vp) return;
  const node = CANVAS_NODES.find((n) => n.id === (nodeId || store.getState().selection.overviewNode || 'C'));
  if (!node) return;
  canvasView.x = vp.clientWidth / 2 - (node.x + 74) * canvasView.scale;
  canvasView.y = vp.clientHeight / 2 - (node.y + 24) * canvasView.scale;
  applyCanvasTransform();
}

function panCanvas(dx, dy) {
  canvasView.x += dx;
  canvasView.y += dy;
  applyCanvasTransform();
}

function enterNode(nodeId) {
  const node = CANVAS_NODES.find((n) => n.id === nodeId);
  if (!node) return;
  const s = store.getState();
  if (node.target === 'features') {
    store.navigate('features', { featureId: node.featureId || 'f_rating_count', lineageNode: node.featureId ? undefined : null });
  } else if (node.target === 'profile') {
    store.navigate('profile');
  } else if (node.target === 'rankings') {
    let movieId = null;
    if (s.bound) {
      const policy = node.policy || 'C';
      const list = policy === 'A' ? s.bound.a : policy === 'B' ? s.bound.b : s.bound.c;
      movieId = list[0] ?? s.bound.c[0] ?? s.bound.a[0] ?? s.bound.b[0] ?? null;
    }
    store.navigate('rankings', { movieId, selectedRankPolicy: node.policy || 'C' });
  } else if (node.target === 'versions') {
    store.navigate('versions');
  }
}

/* ---------- O2 features ---------- */
function featureById(id) {
  return (snapshot.features || []).find((f) => f.id === id) || null;
}

function distributionBars(dist) {
  if (!Array.isArray(dist) || !dist.length) return '<div class="rb-note">分布不可用</div>';
  const max = Math.max(1, ...dist.map((d) => Number(d.count) || 0));
  return dist.map((d) => `<div class="bar-row"><span>${esc(d.bin)}</span><span class="bar-track"><span class="bar-fill" style="width:${Math.round((Number(d.count) || 0) / max * 100)}%"></span></span><span class="bar-num">${esc(d.count)}</span></div>`).join('');
}

function featureTableHtml(rows, selectedFeature) {
  return `<div class="table-scroll"><table class="data"><thead><tr><th>字段</th><th>类型</th><th>粒度</th><th>来源</th><th class="num">缺失率</th><th>计算逻辑</th></tr></thead><tbody>
    ${rows.map((f) => `<tr class="is-clickable${f.id === selectedFeature ? ' is-selected' : ''}" data-action="select-feature" data-feature="${esc(f.id)}"><td><b>${esc(f.name)}</b> <span class="mono dim">${esc(f.id)}</span></td><td>${esc(f.type)}</td><td>${esc(f.granularity)}</td><td>${esc(f.source)}</td><td class="num">${fmtPct(f.missingRate, 1)}</td><td class="muted">${esc(f.logic)}</td></tr>`).join('')}
  </tbody></table></div>`;
}

function renderFeatures(s) {
  const tab = s.selection.featuresTab || 'lineage';
  const features = snapshot.features || [];
  const selectedFeature = s.selection.featureId || 'f_rating_count';
  let body = '';
  if (tab === 'overview') {
    const avgMissing = features.length ? features.reduce((a, f) => a + (Number(f.missingRate) || 0), 0) / features.length : null;
    body = `<div class="stat-row">
        <div class="stat-card"><div class="stat-k">特征字段</div><div class="stat-v">${features.length || '不可用'}</div><div class="stat-s">来自特征血缘表</div></div>
        <div class="stat-card"><div class="stat-k">预览观众行</div><div class="stat-v">${snapshot.featureLineage?.previewRows?.length ?? '不可用'}</div><div class="stat-s">可选择当前用户行进入画像</div></div>
        <div class="stat-card"><div class="stat-k">平均缺失率</div><div class="stat-v">${avgMissing == null ? '不可用' : fmtPct(avgMissing, 1)}</div><div class="stat-s">只按已记录字段计算</div></div>
        <div class="stat-card"><div class="stat-k">数据口径</div><div class="stat-v" style="font-size:12px">${snapshot.synthetic ? '合成示例' : '本机只读'}</div><div class="stat-s">t70 / t80 开发窗</div></div>
      </div>
      <div class="panel" style="margin-top:12px"><h2 class="panel-title">字段总览</h2>${features.length ? featureTableHtml(features, selectedFeature) : '<div class="empty-state">本机模式未提供特征字段（不可用）。</div>'}</div>`;
  } else if (tab === 'quality') {
    if (!features.length) body = '<div class="empty-state">本机模式未提供数据质量记录（不可用）。</div>';
    else {
      body = `<div class="panel"><h2 class="panel-title">数据质量<span class="panel-sub">缺失率与分布来自已记录字段；没有记录时显示不可用</span></h2>
        <div class="table-scroll"><table class="data"><thead><tr><th>字段</th><th class="num">缺失率</th><th>质量提示</th><th>分布</th></tr></thead><tbody>
        ${features.map((f) => {
          const miss = Number(f.missingRate);
          const warn = Number.isFinite(miss) && miss > 0.01;
          return `<tr class="is-clickable${f.id === selectedFeature ? ' is-selected' : ''}" data-action="select-feature" data-feature="${esc(f.id)}"><td><b>${esc(f.name)}</b> <span class="mono dim">${esc(f.id)}</span></td><td class="num">${fmtPct(f.missingRate, 1)}</td><td>${warn ? '<span class="tag amber">存在缺失</span>' : '<span class="tag mint">正常</span>'}</td><td>${esc((f.distribution || []).map((d) => d.bin + ':' + d.count).join(' · ') || '不可用')}</td></tr>`;
        }).join('')}</tbody></table></div></div>`;
    }
  } else {
    const lineage = snapshot.featureLineage;
    if (!lineage) {
      body = '<div class="empty-state">本机模式未提供特征血缘（不可用）。</div>';
    } else {
      const nodes = lineage.nodes || [];
      const byId = new Map(nodes.map((n) => [n.id, n]));
      const order = ['n_ratings', 'n_cut', 'n_agg', 'n_count'];
      const flow = order.map((id) => byId.get(id)).filter(Boolean);
      const mainHtml = flow.map((n, idx) => {
        const selectedNode = s.selection.lineageNode === n.id || (n.featureId && n.featureId === selectedFeature);
        return `${idx ? '<span class="lineage-arrow" aria-hidden="true">→</span>' : ''}<button type="button" class="lineage-node${selectedNode ? ' is-selected' : ''}" data-action="lineage-node" data-node="${esc(n.id)}" data-feature="${esc(n.featureId || '')}"><span class="ln-kind">${esc(n.kind === 'source' ? '数据源' : n.kind === 'transform' ? '转换' : '特征')}</span><span>${esc(n.label)}</span></button>`;
      }).join('');
      const excludedNode = byId.get('n_future');
      const excludedHtml = excludedNode ? `<div class="lineage-excluded"><span class="lineage-arrow is-dashed" aria-hidden="true"></span><button type="button" class="lineage-node is-excluded${s.selection.lineageNode === excludedNode.id ? ' is-selected' : ''}" data-action="lineage-node" data-node="${esc(excludedNode.id)}"><span class="ln-kind">排除</span><span>${esc(excludedNode.label)}</span></button><span>时间截断后的未来评分不参与当前窗口特征（合成示例）。</span></div>` : '';
      const chips = features.map((f) => `<button type="button" class="field-chip${f.id === selectedFeature ? ' is-selected' : ''}" data-action="select-feature" data-feature="${esc(f.id)}">${esc(f.name)}</button>`).join('');
      const cols = lineage.previewColumns || [];
      const colLabel = (col) => col === 'uid' ? '观众' : col === 'historyCount' ? '历史条数' : (featureById(col)?.name || col);
      const header = cols.map((col) => {
        const isFeature = col.startsWith('f_');
        return `<th class="${isFeature && col === selectedFeature ? 'is-selected' : ''}">${isFeature ? `<button type="button" data-action="select-feature" data-feature="${esc(col)}">${esc(colLabel(col))}</button>` : esc(colLabel(col))}</th>`;
      }).join('');
      const rows = (lineage.previewRows || []).map((row) => {
        const isCurrent = s.context.uid && String(row.uid) === String(s.context.uid);
        const selectedRow = String(s.selection.previewUid) === String(row.uid);
        const cells = cols.map((col) => {
          const val = row[col];
          const text = typeof val === 'number' ? (Number.isInteger(val) ? String(val) : val.toFixed(2)) : (val ?? '—');
          return `<td class="${col === 'uid' ? 'mono' : 'num'}"${col === 'uid' && isCurrent ? ' data-current-uid="true"' : ''}>${esc(text)}${col === 'uid' && isCurrent ? ' <span class="tag blue">当前</span>' : ''}</td>`;
        }).join('');
        return `<tr class="is-clickable${isCurrent ? ' is-current-uid' : ''}${selectedRow ? ' is-selected' : ''}" data-action="preview-row" data-uid="${esc(row.uid)}" tabindex="0">${cells}</tr>`;
      }).join('');
      body = `<div class="panel"><h2 class="panel-title">特征血缘<span class="panel-sub">ratings.csv → 时间截断 → 按用户聚合 → 评分次数；虚线指向排除的未来评分</span></h2>
          <div class="lineage">${mainHtml}</div>${excludedHtml}</div>
        <div class="panel"><h2 class="panel-title">特征预览表<span class="panel-sub">点列名选字段；点当前用户行进入用户画像</span></h2>
          <div class="field-chips">${chips || '<span class="muted">未提供字段</span>'}</div>
          <div class="table-scroll"><table class="data preview-table"><thead><tr>${header}</tr></thead><tbody>${rows || '<tr><td class="muted">未提供预览行（不可用）</td></tr>'}</tbody></table></div>
        </div>`;
    }
  }
  els.main.innerHTML = `<div class="ws-head">
      <div><h1 class="ws-title">数据与特征</h1><p class="ws-sub">字段来源、血缘与预览表；点当前用户行进入画像。</p></div>
      <div class="ws-tabs" role="tablist" aria-label="数据与特征视图">
        <button type="button" class="${tab === 'overview' ? 'is-active' : ''}" data-action="features-tab" data-tab="overview">数据概览</button>
        <button type="button" class="${tab === 'lineage' ? 'is-active' : ''}" data-action="features-tab" data-tab="lineage">特征血缘</button>
        <button type="button" class="${tab === 'quality' ? 'is-active' : ''}" data-action="features-tab" data-tab="quality">数据质量</button>
      </div>
    </div>${body}`;
}

/* ---------- O3 profile ---------- */
function monthListBetween(start, end) {
  const out = [];
  if (!start || !end) return out;
  let [y, m] = start.split('-').map(Number);
  const [ey, em] = end.split('-').map(Number);
  let guard = 0;
  while ((y < ey || (y === ey && m <= em)) && guard++ < 120) {
    out.push(`${String(y).padStart(4, '0')}-${String(m).padStart(2, '0')}`);
    m += 1;
    if (m > 12) { m = 1; y += 1; }
  }
  return out;
}

function profileData(uid) {
  const user = userById(uid);
  if (!user || user.unknown) return null;
  const ratings = Array.isArray(user.ratings) ? user.ratings : [];
  const entries = ratings.map((r) => {
    const m = movieById(r.movieId);
    return { ...r, movie: m, genres: Array.isArray(m.genres) ? m.genres : [], month: String(r.date || '').slice(0, 7) };
  });
  const months = [...new Set(entries.map((e) => e.month).filter(Boolean))].sort();
  return { user, entries, months };
}

function profileCapability(s) {
  if (!s.bound) {
    return { ok: false, code: 'no-request', text: '当前筛选没有匹配请求，完整画像不可用；已清空不相容的评分、曲线与偏好。' };
  }
  if (s.bound.source === 'archive' || s.bound.profileAvailable === false) {
    const why = s.bound.profileAvailable === false ? '（profileAvailable=false）' : '';
    return { ok: false, code: 'profile-unavailable', text: `当前请求来源为 ${s.bound.source}${why}，未提供完整画像；不展示评分记录、按月曲线或高分偏好。` };
  }
  return { ok: true };
}

function lineChartSvg(months, series, opts = {}) {
  const W = 760; const H = 246; const L = 38; const R = 14; const T = 14; const B = 30;
  const fixedMax = isNum(opts.yMax) ? opts.yMax : null;
  const maxVal = fixedMax ?? Math.max(1, ...series.flatMap((s) => s.values.filter(isNum)));
  const plotW = W - L - R; const plotH = H - T - B;
  const xAt = (i) => months.length <= 1 ? L + plotW / 2 : L + (i / (months.length - 1)) * plotW;
  const yAt = (v) => T + plotH - (Math.max(0, Math.min(maxVal, v)) / maxVal) * plotH;
  const tickFracs = Array.isArray(opts.yTicks) && opts.yTicks.length ? opts.yTicks : [0, 0.25, 0.5, 0.75, 1];
  const formatY = opts.formatY || ((v) => String(Math.round(v)));
  const formatValue = opts.formatValue || ((v) => String(v));
  const grid = tickFracs.map((f) => {
    const val = maxVal * f;
    const y = yAt(val);
    return `<line class="grid-line" x1="${L}" y1="${y.toFixed(1)}" x2="${W - R}" y2="${y.toFixed(1)}"/><text class="axis-label" x="${L - 6}" y="${(y + 3).toFixed(1)}" text-anchor="end">${esc(formatY(val))}</text>`;
  }).join('');
  const step = months.length > 8 ? Math.ceil(months.length / 8) : 1;
  const xLabels = months.map((mo, i) => i % step === 0 ? `<text class="axis-label" x="${xAt(i).toFixed(1)}" y="${H - 9}" text-anchor="middle">${esc(mo.slice(2).replace('-', '/'))}</text>` : '').join('');
  const lines = series.map((s) => {
    const segments = [];
    let current = [];
    s.values.forEach((v, i) => {
      if (isNum(v)) {
        current.push({ i, v });
      } else if (current.length) {
        segments.push(current);
        current = [];
      }
    });
    if (current.length) segments.push(current);
    return segments.map((seg) => {
      const pts = seg.map(({ i, v }) => `${xAt(i).toFixed(1)},${yAt(v).toFixed(1)}`).join(' ');
      const dots = seg.map(({ i, v }) => `<circle cx="${xAt(i).toFixed(1)}" cy="${yAt(v).toFixed(1)}" r="2.7" fill="${s.color}" data-point-genre="${esc(s.name)}" data-month="${esc(months[i])}" data-value="${v}"><title>${esc(s.name)} · ${esc(months[i])} · ${esc(formatValue(v))}</title></circle>`).join('');
      const poly = seg.length >= 2 ? `<polyline class="profile-line" data-genre="${esc(s.name)}" points="${pts}" fill="none" stroke="${s.color}" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/>` : '';
      return poly + dots;
    }).join('');
  }).join('');
  return `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(opts.label || '按月多线图')}" data-y-axis="${esc(opts.yAxis || 'value')}" data-y-min="0" data-y-max="${maxVal}">${grid}${xLabels}${lines}</svg>`;
}

function renderProfile(s) {
  const uid = s.context.uid;
  const data = profileData(uid);
  const userOpts = `${(snapshot.users || []).map((u) => `<option value="${esc(u.uid)}"${String(u.uid) === String(uid ?? '') ? ' selected' : ''}>${esc(u.name || u.uid)}${u.unknown ? '（未知）' : ''}</option>`).join('')}`;
  let body = '';
  if (!uid) {
    body = '<div class="empty-state">未选择观众（不可用）。请从顶部选择观众，或先在运行监控装入本机请求。</div>';
  } else if (!data) {
    const u = userById(uid);
    body = `<div class="panel"><div class="profile-head">
        <label class="range-controls">观众 <select id="profileUser">${userOpts}</select></label>
      </div></div>
      <div class="empty-state" style="margin-top:12px" data-unknown-user="true">不可用：${u?.unknown ? '未知观众不提供伪个性化结果。' : '没有该观众的评分记录。'}</div>`;
  } else if (!profileCapability(s).ok) {
    const cap = profileCapability(s);
    const b = s.bound;
    body = `${s.noMatchReason ? `<div class="notice notice-warn" data-no-match="${esc(s.noMatchReason)}">${esc(noMatchText(s))}</div>` : ''}
      <div class="panel" data-profile-unavailable="${esc(cap.code)}">
        <div class="profile-head">
          <div class="profile-avatar" aria-hidden="true">${esc(data.user.name.slice(0, 1))}</div>
          <div>
            <div style="font-size:14px;font-weight:600">${esc(data.user.name)} <span class="mono dim">${esc(data.user.uid)}</span></div>
            <div class="dim" style="font-size:11px;margin-top:3px">${b ? `当前请求 ${esc(b.requestId)} · t${esc(b.window)} · ${esc(b.edition)} · ${esc(b.source)}/${esc(b.execution || '—')}` : '无匹配请求'}</div>
          </div>
          <label class="range-controls" style="margin-left:auto">观众 <select id="profileUser" aria-label="切换观众">${userOpts}</select></label>
        </div>
        <div class="notice notice-warn" style="margin:12px 0 0">${esc(cap.text)}</div>
        <dl class="rb-kv" style="margin-top:12px">
          <dt>画像能力</dt><dd>不可用（${esc(cap.code)}）</dd>
          <dt>当前来源</dt><dd>${b ? esc(b.source) : '无请求'}${b?.profileAvailable === false ? ' · profileAvailable=false' : ''}</dd>
        </dl>
      </div>`;
  } else {
    const { user, entries, months } = data;
    const storedRange = s.selection.profileRange || {};
    const firstMonth = months[0] || null;
    const lastMonth = months[months.length - 1] || null;
    let start = storedRange.start && months.includes(storedRange.start) ? storedRange.start : firstMonth;
    let end = storedRange.end && months.includes(storedRange.end) ? storedRange.end : lastMonth;
    if (start && end && start > end) { const t = start; start = end; end = t; }
    const rangeMonths = start && end ? monthListBetween(start, end) : [];
    const filtered = entries.filter((e) => (!start || e.month >= start) && (!end || e.month <= end));
    const genreTotals = new Map();
    for (const e of entries) for (const g of e.genres) genreTotals.set(g, (genreTotals.get(g) || 0) + 1);
    const topGenres = [...genreTotals.entries()].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0], 'zh')).slice(0, 6).map(([g]) => g);
    const validEntries = filtered.filter((e) => e.month);
    const monthTotals = new Map();
    for (const e of validEntries) monthTotals.set(e.month, (monthTotals.get(e.month) || 0) + 1);
    const emptyMonths = rangeMonths.filter((mo) => !(monthTotals.get(mo) > 0));
    const series = topGenres.map((g, idx) => ({
      name: g,
      color: COLORS[idx % COLORS.length],
      values: rangeMonths.map((mo) => {
        const total = monthTotals.get(mo) || 0;
        if (!total) return null;
        const count = validEntries.filter((e) => e.month === mo && e.genres.includes(g)).length;
        return count / total;
      }),
    }));
    const highGenres = new Map();
    for (const e of filtered) if (Number(e.rating) >= 4) for (const g of e.genres) highGenres.set(g, (highGenres.get(g) || 0) + 1);
    const highSorted = [...highGenres.entries()].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0], 'zh'));
    const maxHigh = Math.max(1, ...highSorted.map((x) => x[1]));
    const monthOpts = months.map((mo) => `<option value="${esc(mo)}">${esc(monthLabel(mo))}</option>`).join('');
    const summary = user.summary || {
      ratingCount: entries.length,
      avgRating: entries.length ? entries.reduce((a, e) => a + Number(e.rating || 0), 0) / entries.length : null,
      highScoreRatio: entries.length ? entries.filter((e) => Number(e.rating) >= 4).length / entries.length : null,
    };
    const recordsRows = filtered.slice().sort((a, b) => String(b.date).localeCompare(String(a.date))).map((e) => `<tr><td class="mono">${esc(e.date)}</td><td>${esc(e.movie.title)}</td><td class="muted">${esc(e.genres.join(' / ') || '类型未知')}</td><td class="num">${Number(e.rating).toFixed(1)}</td></tr>`).join('');
    const chartHtml = filtered.length && rangeMonths.length && monthTotals.size
      ? `<div class="chart-box" data-chart-genres="${esc(topGenres.join(','))}" data-chart-metric="genre-month-share" data-y-axis="percent" data-empty-months="${esc(emptyMonths.join(','))}">${lineChartSvg(rangeMonths, series, { label: '按月类型记录占比多线图', yMax: 1, yTicks: [0, 0.25, 0.5, 0.75, 1], formatY: (v) => `${Math.round(v * 100)}%`, formatValue: (v) => `${(v * 100).toFixed(1)}%`, yAxis: 'percent' })}</div>
         <div class="chart-legend">${series.map((sr) => `<span class="legend-item"><span class="legend-swatch" style="background:${sr.color}"></span>${esc(sr.name)}</span>`).join('')}</div>`
      : '<div class="empty-state">该日期范围没有评分记录。</div>';
    body = `${s.noMatchReason ? `<div class="notice notice-warn" data-no-match="${esc(s.noMatchReason)}">${esc(noMatchText(s))} 画像按当前观众 ${esc(uid)} 显示；查看推荐链路需要匹配请求。</div>` : ''}
      <div class="panel">
        <div class="profile-head">
          <div class="profile-avatar" aria-hidden="true">${esc(user.name.slice(0, 1))}</div>
          <div>
            <div style="font-size:14px;font-weight:600">${esc(user.name)} <span class="mono dim">${esc(user.uid)}</span></div>
            <div class="dim" style="font-size:11px;margin-top:3px">历史条数 ${user.historyCount ?? '不可用'} · 评分记录 ${entries.length} 条</div>
          </div>
          <label class="range-controls" style="margin-left:auto">观众 <select id="profileUser" aria-label="切换观众">${userOpts}</select></label>
          <div class="profile-summary">
            <div class="ps-item"><div class="k">评分条数</div><div class="v">${summary.ratingCount ?? '不可用'}</div></div>
            <div class="ps-item"><div class="k">平均评分</div><div class="v">${isNum(summary.avgRating) ? summary.avgRating.toFixed(2) : '不可用'}</div></div>
            <div class="ps-item"><div class="k">高分占比</div><div class="v">${fmtPct(summary.highScoreRatio, 0)}</div></div>
          </div>
        </div>
      </div>
      <div class="panel">
        <div class="ws-head" style="margin-bottom:6px">
          <div><h2 class="panel-title" style="margin:0">按月类型兴趣占比<span class="panel-sub">纵轴 0%–100%；分母为当月全部有效影片记录数，一部电影有多个类型时分别计入；空月不绘制比例</span></h2></div>
          <div class="range-controls">
            <label>日期筛选 <select id="rangeStart" aria-label="起始月份">${monthOpts}</select></label>
            <span>至</span>
            <select id="rangeEnd" aria-label="结束月份">${monthOpts}</select>
            <span class="dim">只影响本图与记录</span>
          </div>
        </div>
        ${chartHtml}
      </div>
      <div class="panel">
        <h2 class="panel-title">评分记录<span class="panel-sub">${filtered.length} 条（随日期筛选变化）</span></h2>
        <div class="table-scroll"><table class="data"><thead><tr><th>日期</th><th>片名</th><th>类型</th><th class="num">评分</th></tr></thead><tbody>${recordsRows || '<tr><td colspan="4" class="muted">该日期范围没有记录</td></tr>'}</tbody></table></div>
      </div>`;
    // Set range selects values after insertion via stored attributes
    data.__range = { start, end, highSorted, maxHigh, startLabel: start ? monthLabel(start) : '—', endLabel: end ? monthLabel(end) : '—' };
  }
  els.main.innerHTML = `<div class="ws-head">
      <div><h1 class="ws-title">用户画像</h1><p class="ws-sub">评分摘要、按月类型占比多线图与记录；日期筛选只影响本页，不改全局开发窗。</p></div>
    </div>${body}`;
  const rs = document.getElementById('rangeStart'); const re = document.getElementById('rangeEnd');
  if (rs && data?.__range) { rs.value = data.__range.start || ''; }
  if (re && data?.__range) { re.value = data.__range.end || ''; }
}

/* ---------- O4 rankings ---------- */
function rankOf(list, movieId) {
  if (!Array.isArray(list)) return null;
  const i = list.indexOf(String(movieId));
  return i >= 0 ? i + 1 : null;
}

function renderRankCol(s, policy, list, label) {
  const b = s.bound;
  const selectedMovie = s.selection.movieId;
  const key = policy.toLowerCase();
  const expanded = Boolean(s.selection.expandedLists?.[key]);
  const truncated = (policy === 'A' || policy === 'B') && list.length > 10 && !expanded;
  const shown = truncated ? list.slice(0, 10) : list;
  const rows = shown.map((mid, i) => {
    const on = String(selectedMovie) === String(mid);
    return `<button type="button" class="rank-row${on ? ' is-selected' : ''}" data-action="select-movie" data-movie="${esc(mid)}" data-policy="${policy}" data-rank="${i + 1}">
      <span class="rr-num">${i + 1}</span>
      <span class="rr-title">${esc(movieTitle(mid))}</span>
      <span class="rr-id mono">${esc(mid)}</span>
    </button>`;
  }).join('');
  let foot = '';
  if (!list.length) foot = '空榜（不补位）';
  else if (list.length < 10 && policy !== 'C') foot = `短榜：仅 ${list.length} 项（不补位）`;
  else if (list.length < 10 && policy === 'C') foot = `短榜：仅 ${list.length} 项（不补位）`;
  else if (truncated) foot = `截断显示前 10 项 · 共 ${list.length} 项`;
  else foot = `共 ${list.length} 项`;
  let expandBtn = '';
  if ((policy === 'A' || policy === 'B') && list.length > 10) {
    expandBtn = `<button type="button" class="btn is-small" style="margin-top:7px" data-action="expand-list" data-list="${key}">${expanded ? '收起至前 10 项' : `展开全部（共 ${list.length} 项）`}</button>`;
  }
  return `<div class="rank-col" data-policy-col="${policy}">
    <div class="rank-col-head"><span class="rc-title">${esc(label)}</span><span class="rc-count" data-rank-count="${list.length}">共 ${list.length} 项</span></div>
    <div class="rank-list">${rows || '<div class="rank-empty">空榜（不补位）</div>'}</div>
    <div class="rank-foot">${esc(foot)}</div>${expandBtn}
  </div>`;
}

function renderRankings(s) {
  const b = s.bound;
  if (!b) {
    els.main.innerHTML = `<div class="ws-head"><div><h1 class="ws-title">推荐链路</h1><p class="ws-sub">A 固定融合、B 学习精排、C 分组补位三榜按 movieId 连线；默认展示 C。</p></div></div>
      <div class="notice notice-warn" data-no-match="${esc(s.noMatchReason || 'no-request')}">${esc(noMatchText(s))}</div>
      <div class="empty-state">没有可展示的三榜数据（不沿用上一位用户或上一条请求的榜单）。</div>`;
    return;
  }
  const prefix = Number.isInteger(b.historyCount) && b.hiddenCount === 0 && b.source !== 'archive' ? prefixSize(b.historyCount) : null;
  const kept = prefix != null ? Math.min(prefix, b.b.length) : null;
  const front = prefix != null && b.hiddenCount === 0 ? b.b.slice(0, prefix) : null;
  const fill = front ? b.c.filter((id) => !front.includes(id)).length : null;
  const policyNote = b.hiddenCount > 0
    ? `发生屏蔽 ${b.hiddenCount} 项（屏蔽后不补位）；缺少屏蔽前名次证据时不反推 C 的来源。`
    : (b.source === 'archive' ? '显式存档（p4-round2，cached）：无完整历史，不反推 C 的来源。' : policyText(b.historyCount));
  els.main.innerHTML = `<div class="ws-head">
      <div><h1 class="ws-title">推荐链路</h1><p class="ws-sub">同一请求三榜按 movieId 连线，缺榜不补线 · ${esc(b.edition)} · t${esc(b.window)} · ${esc(b.source)}/${esc(b.execution)}</p></div>
    </div>
    <div class="notice notice-info" data-policy-note>${esc(policyNote)}</div>
    <div class="panel rankings-wrap">
      <div class="rankings-canvas" id="rankingsCanvas">
        <svg class="rank-lines" id="rankLines" aria-hidden="true"></svg>
        ${renderRankCol(s, 'A', b.a, 'A 固定融合')}
        ${renderRankCol(s, 'B', b.b, 'B 学习精排')}
        ${renderRankCol(s, 'C', b.c, 'C 分组补位')}
      </div>
    </div>
    <div class="rank-summary">
      <div class="summary-cell"><div class="k">候选池（去重）</div><div class="v" data-summary="pool">${b.candidates?.dedup != null ? b.candidates.dedup + ' 项' : '不可用'}</div></div>
      <div class="summary-cell"><div class="k">精排保留（B 前 ${prefix ?? '—'} 名）</div><div class="v" data-summary="kept">${kept != null ? kept + ' 项' : '不可用'}</div></div>
      <div class="summary-cell"><div class="k">融合补位（A 去重补足）</div><div class="v" data-summary="fill">${fill != null ? fill + ' 项' : '不可用'}</div></div>
    </div>`;
}

function drawRankLines() {
  const canvas = document.getElementById('rankingsCanvas');
  const svg = document.getElementById('rankLines');
  if (!canvas || !svg) return;
  const cr = canvas.getBoundingClientRect();
  const w = Math.max(1, canvas.scrollWidth);
  const h = Math.max(1, canvas.scrollHeight);
  svg.setAttribute('viewBox', `0 0 ${w} ${h}`);
  svg.style.width = `${w}px`;
  svg.style.height = `${h}px`;
  const s = store.getState();
  const selected = s.selection.movieId != null ? String(s.selection.movieId) : null;
  const rows = [...canvas.querySelectorAll('.rank-row')];
  const byId = new Map();
  for (const row of rows) {
    const id = String(row.dataset.movie);
    if (!byId.has(id)) byId.set(id, {});
    const rect = row.getBoundingClientRect();
    byId.get(id)[row.dataset.policy] = { cx: rect.left - cr.left, cy: rect.top - cr.top + rect.height / 2, left: rect.left - cr.left, right: rect.right - cr.left, col: row.dataset.policy };
  }
  const order = ['A', 'B', 'C'];
  const paths = [];
  for (const [id, ptsByCol] of byId.entries()) {
    const present = order.filter((p) => ptsByCol[p]);
    if (present.length < 2) continue;
    for (let i = 0; i < present.length - 1; i += 1) {
      const a = ptsByCol[present[i]]; const b = ptsByCol[present[i + 1]];
      const x1 = a.right + 2; const y1 = a.cy; const x2 = b.left - 2; const y2 = b.cy;
      const mx = (x1 + x2) / 2;
      const d = `M${x1.toFixed(1)} ${y1.toFixed(1)} C${mx.toFixed(1)} ${y1.toFixed(1)}, ${mx.toFixed(1)} ${y2.toFixed(1)}, ${x2.toFixed(1)} ${y2.toFixed(1)}`;
      paths.push(`<path class="rank-line${selected === id ? ' is-selected' : ''}" data-movie-id="${esc(id)}" data-from="${present[i]}" data-to="${present[i + 1]}" d="${d}"/>`);
    }
  }
  svg.innerHTML = paths.join('');
}

/* ---------- O5 lab ---------- */
function strategyCondition(st) {
  return `t${st.window} · ${st.edition} · ${st.measurement}`;
}

function scatterHtml(strategies, selectedId) {
  const paired = (strategies || []).filter((st) => st.paired === true && isNum(st.cpuMs) && isNum(st.ndcg10));
  if (!paired.length) return '<div class="empty-state">没有配对成本，不绘制无依据的实测坐标。</div>';
  const W = 760; const H = 248; const L = 44; const R = 18; const T = 16; const B = 32;
  const xs = paired.map((p) => p.cpuMs); const ys = paired.map((p) => p.ndcg10);
  const minX = Math.min(...xs); const maxX = Math.max(...xs);
  const minY = Math.min(...ys); const maxY = Math.max(...ys);
  const padX = (maxX - minX || 1) * 0.16; const padY = (maxY - minY || 0.01) * 0.2;
  const x0 = minX - padX; const x1 = maxX + padX; const y0 = minY - padY; const y1 = maxY + padY;
  const px = (v) => L + ((v - x0) / (x1 - x0 || 1)) * (W - L - R);
  const py = (v) => T + (H - T - B) - ((v - y0) / (y1 - y0 || 1)) * (H - T - B);
  const grid = [0, 0.25, 0.5, 0.75, 1].map((f) => {
    const val = y0 + (y1 - y0) * f; const y = py(val);
    return `<line class="grid-line" x1="${L}" y1="${y.toFixed(1)}" x2="${W - R}" y2="${y.toFixed(1)}"/><text class="axis-label" x="${L - 6}" y="${(y + 3).toFixed(1)}" text-anchor="end">${val.toFixed(3)}</text>`;
  }).join('');
  const xticks = [0, 0.5, 1].map((f) => { const val = x0 + (x1 - x0) * f; const x = px(val); return `<text class="axis-label" x="${x.toFixed(1)}" y="${H - 12}" text-anchor="middle">${val.toFixed(1)}</text>`; }).join('');
  const points = paired.map((st) => {
    const cx = px(st.cpuMs); const cy = py(st.ndcg10); const on = st.id === selectedId;
    return `<g class="scatter-point${on ? ' is-selected' : ''}" data-action="select-strategy" data-strategy="${esc(st.id)}" role="button" tabindex="0" aria-label="${esc(st.name)}：CPU ${st.cpuMs} ms，NDCG@10 ${st.ndcg10}"><circle cx="${cx.toFixed(1)}" cy="${cy.toFixed(1)}" r="${on ? 6 : 5}"/><text x="${(cx + 8).toFixed(1)}" y="${(cy - 6).toFixed(1)}">${esc(st.id)}</text><title>${esc(st.name)} · CPU ${st.cpuMs} ms · NDCG@10 ${st.ndcg10} · 墙钟 ${st.wallMs} ms</title></g>`;
  }).join('');
  return `<div class="scatter-box"><svg viewBox="0 0 ${W} ${H}" role="img" aria-label="策略质量与成本散点图" data-paired-points="${paired.length}">
    ${grid}${xticks}
    <text class="axis-label" x="${(L + W - R) / 2}" y="${H - 1}" text-anchor="middle">单次 CPU 毫秒（配对测量）</text>
    <text class="axis-label" x="12" y="${(T + H - B) / 2}" transform="rotate(-90 12 ${(T + H - B) / 2})" text-anchor="middle">NDCG@10</text>
    ${points}
  </svg></div><div class="dim" style="font-size:10.5px;margin-top:4px">只绘制有配对成本的策略（${paired.length} 个）；无配对成本不画坐标。</div>`;
}

function compareBlockHtml(sel, baseline, selected) {
  if (!selected) return '';
  if (!baseline) {
    return `<div data-comparable="false" data-compare-reasons="baseline-missing"><div class="rb-note">未找到对照组策略（不可用）。</div></div>`;
  }
  if (selected.id === baseline.id) {
    return `<div class="compare-block" data-comparable="baseline"><div class="rb-note">当前选择即对照组基线（${esc(baseline.id)} ${esc(baseline.name)}）。</div></div>`;
  }
  const reasons = [];
  if (selected.window !== baseline.window) reasons.push(`窗口不一致（${selected.window} ≠ ${baseline.window}）`);
  if (selected.edition !== baseline.edition) reasons.push(`版本不一致（${selected.edition} ≠ ${baseline.edition}）`);
  if (selected.measurement !== baseline.measurement) reasons.push(`测量方式不一致（${selected.measurement} ≠ ${baseline.measurement}）`);
  if (selected.paired !== true || baseline.paired !== true) reasons.push('缺少配对成本');
  if (reasons.length) {
    return `<div class="compare-block" data-comparable="false" data-compare-reasons="${esc(reasons.join('；'))}"><div class="notice notice-warn" style="margin:0">实验条件不一致：${esc(reasons.join('；'))}。只用同一口径、窗口、版本和测量条件比较，因此不显示指标差。</div></div>`;
  }
  const metric = (key, label, fmt) => {
    const av = baseline[key]; const bv = selected[key];
    let diffHtml = '<span class="dim">不可用</span>';
    if (isNum(av) && isNum(bv)) {
      const d = bv - av;
      const cls = d > 0 ? 'diff-pos' : d < 0 ? 'diff-neg' : 'diff-zero';
      diffHtml = `<span class="${cls}" data-diff="${key}">${d > 0 ? '+' : ''}${fmt(d)}</span>`;
    }
    return `<div class="compare-metric"><div class="k">${label}</div><div class="v">${fmt(bv)}</div><div class="d">对照 ${fmt(av)} · 差 ${diffHtml}</div></div>`;
  };
  return `<div class="compare-block" data-comparable="true">
    <div class="panel-title" style="margin-bottom:8px">指标差（${esc(selected.id)} − ${esc(baseline.id)}）</div>
    <div class="compare-grid">
      ${metric('ndcg10', 'NDCG@10', (v) => fmtScore(v))}
      ${metric('recall10', 'Recall@10', (v) => fmtScore(v))}
      ${metric('recall100', 'Recall@100', (v) => fmtScore(v))}
      ${metric('cpuMs', '单次 CPU 毫秒', (v) => v.toFixed(1))}
      ${metric('wallMs', '单次墙钟毫秒', (v) => v.toFixed(1))}
    </div>
    <div class="rb-note">同口径：t${baseline.window} · ${esc(baseline.edition)} · ${esc(baseline.measurement)}；Recall@10 与 Recall@100 分开，CPU 与墙钟分开。</div>
  </div>`;
}

function renderLab(s) {
  const strategies = snapshot.strategies || [];
  const tab = s.selection.labTab || 'compare';
  const baselineId = s.selection.baselineStrategyId || strategies.find((st) => st.baseline)?.id || strategies[0]?.id || null;
  const selectedId = s.selection.strategyId || baselineId;
  const selected = strategies.find((st) => st.id === selectedId) || strategies[0] || null;
  const baseline = strategies.find((st) => st.id === baselineId) || strategies.find((st) => st.baseline) || strategies[0] || null;
  let body = '';
  if (!strategies.length) {
    body = '<div class="empty-state">本机模式未提供实验策略与成本记录（不可用）。</div>';
  } else if (tab === 'records') {
    const records = snapshot.experimentRecords || [];
    body = `<div class="panel"><h2 class="panel-title">实验记录<span class="panel-sub">比较只用同一口径、窗口、版本与测量条件；点行查看详情</span></h2>
      <div class="records-list">${records.map((r) => {
        const st = strategies.find((x) => x.id === r.strategyId);
        const on = s.selection.recordId === r.id;
        return `<button type="button" class="record-row${on ? ' is-selected' : ''}" data-action="select-record" data-record="${esc(r.id)}">
          <span class="mono">${esc(r.id)}</span>
          <span><b>${esc(st?.name || r.strategyId)}</b> · t${esc(r.window)} · ${esc(r.edition)} · ${esc(r.measurement)} · NDCG@10 ${fmtScore(r.ndcg10)} · CPU ${fmtMs(r.cpuMs)} · 墙钟 ${fmtMs(r.wallMs)}</span>
          <span class="tag ${r.paired ? 'mint' : 'amber'}">${r.paired ? '配对' : '无配对成本'}</span>
        </button>`;
      }).join('') || '<div class="empty-state">未提供实验记录（不可用）。</div>'}</div></div>`;
  } else if (tab === 'params') {
    body = `<div class="panel"><h2 class="panel-title">参数配置<span class="panel-sub">只读展示；不提供修改、训练或发布动作</span></h2>
      <div class="field-chips">${strategies.map((st) => `<button type="button" class="field-chip${st.id === selectedId ? ' is-selected' : ''}" data-action="select-strategy" data-strategy="${esc(st.id)}">${esc(st.id)} ${esc(st.name)}</button>`).join('')}</div>
      ${strategies.map((st) => `<div style="margin-top:12px"><div class="ws-sub" style="margin:0 0 6px">${esc(st.id)} · ${esc(st.name)} · 条件 ${esc(strategyCondition(st))}</div><pre class="params-readonly" data-readonly="true" data-strategy="${esc(st.id)}">${esc(JSON.stringify(st.params ?? {}, null, 2))}</pre></div>`).join('')}
    </div>`;
  } else {
    body = `<div class="lab-grid">
        <div class="panel"><h2 class="panel-title">策略质量与成本<span class="panel-sub">横轴单次 CPU 毫秒，纵轴 NDCG@10；点选联动下方表</span></h2>${scatterHtml(strategies, selectedId)}</div>
        <div class="panel"><h2 class="panel-title">策略对比表<span class="panel-sub">Recall@10 与 Recall@100 分列；CPU 与墙钟分列</span></h2>
          <div class="table-scroll"><table class="data"><thead><tr><th>策略</th><th>条件</th><th class="num">CPU ms</th><th class="num">墙钟 ms</th><th class="num">NDCG@10</th><th class="num">Recall@10</th><th class="num">Recall@100</th></tr></thead><tbody>
          ${strategies.map((st) => `<tr class="is-clickable${st.id === selectedId ? ' is-selected' : ''}" data-action="select-strategy" data-strategy="${esc(st.id)}">
            <td><b>${esc(st.id)}</b> ${esc(st.name)}${st.baseline ? ' <span class="tag blue">基线</span>' : ''}</td>
            <td class="muted">${esc(strategyCondition(st))} · ${esc(st.mode)}</td>
            <td class="num">${st.paired ? (isNum(st.cpuMs) ? st.cpuMs.toFixed(1) : '缺失') : '未配对'}</td>
            <td class="num">${st.paired ? (isNum(st.wallMs) ? st.wallMs.toFixed(1) : '缺失') : '未配对'}</td>
            <td class="num">${fmtScore(st.ndcg10)}</td>
            <td class="num">${fmtScore(st.recall10)}</td>
            <td class="num">${fmtScore(st.recall100)}</td>
          </tr>`).join('')}</tbody></table></div>
          <div style="margin-top:10px;display:flex;gap:8px;flex-wrap:wrap">
            ${(selected?.records || []).map((rid) => `<button type="button" class="btn is-small" data-action="goto-record" data-record="${esc(rid)}">查看记录 ${esc(rid)}</button>`).join('') || '<span class="dim" style="font-size:11px">该策略没有实验记录</span>'}
          </div>
        </div>
      </div>`;
  }
  els.main.innerHTML = `<div class="ws-head">
      <div><h1 class="ws-title">实验室</h1><p class="ws-sub">策略对比、记录与参数只读联动；仅同口径、窗口、版本和测量条件可比。</p></div>
      <div class="ws-tabs" role="tablist" aria-label="实验室视图">
        <button type="button" class="${tab === 'compare' ? 'is-active' : ''}" data-action="lab-tab" data-tab="compare">策略对比</button>
        <button type="button" class="${tab === 'records' ? 'is-active' : ''}" data-action="lab-tab" data-tab="records">实验记录</button>
        <button type="button" class="${tab === 'params' ? 'is-active' : ''}" data-action="lab-tab" data-tab="params">参数配置</button>
      </div>
    </div>${body}`;
}

/* ---------- O6 versions ---------- */
function currentComparison(s) {
  const comps = snapshot.versions?.comparisons || [];
  return comps.find((c) => c.baseline === s.compare.baseline && c.candidate === s.compare.candidate) || null;
}

function niceDeltaBinWidth(raw) {
  if (!(raw > 0)) return 0.001;
  const exp = Math.floor(Math.log10(raw));
  const base = Math.pow(10, exp);
  const f = raw / base;
  const nice = f <= 1 ? 1 : f <= 2 ? 2 : f <= 2.5 ? 2.5 : f <= 5 ? 5 : 10;
  return nice * base;
}

function deltaHistogram(users, selectedUid) {
  const binsPerSide = 4;
  const deltas = users.map((u) => ({ user: u, d: Number(u.delta) || 0 }));
  const maxAbs = Math.max(0, ...deltas.map((x) => Math.abs(x.d)));
  const width = maxAbs > 0 ? niceDeltaBinWidth(maxAbs / binsPerSide) : 0.001;
  const makeBin = (side, index, from, to) => ({ side, index, from, to, count: 0, uids: [] });
  const down = Array.from({ length: binsPerSide }, (_, i) => makeBin('down', i, -(i + 1) * width, -i * width));
  const up = Array.from({ length: binsPerSide }, (_, i) => makeBin('up', i, i * width, (i + 1) * width));
  const zero = makeBin('zero', 0, 0, 0);
  for (const { user, d } of deltas) {
    let bin;
    if (d === 0) bin = zero;
    else if (d < 0) {
      let idx = Math.floor((-d) / width);
      if (idx >= binsPerSide) idx = binsPerSide - 1;
      bin = down[idx];
    } else {
      let idx = Math.floor(d / width);
      if (idx >= binsPerSide) idx = binsPerSide - 1;
      bin = up[idx];
    }
    bin.count += 1;
    bin.uids.push(String(user.uid));
  }
  const ordered = [...down.slice().reverse(), zero, ...up];
  const maxCount = Math.max(0, ...ordered.map((b) => b.count));
  const digits = Math.max(1, Math.min(4, Math.ceil(-Math.log10(width) || 0)));
  const fmtBound = (v) => {
    if (Math.abs(v) < 1e-12) return '0';
    return `${v > 0 ? '+' : '−'}${Math.abs(v).toFixed(digits)}`;
  };
  const binHtml = (b) => {
    const kind = b.side === 'down' ? 'down' : b.side === 'up' ? 'up' : 'flat';
    const pct = maxCount > 0 ? ((b.count / maxCount) * 100).toFixed(2) : '0';
    const label = b.side === 'zero' ? '0' : `${fmtBound(b.from)}~${fmtBound(b.to)}`;
    const selected = selectedUid && b.uids.includes(String(selectedUid));
    return `<div class="delta-bin ${kind}${selected ? ' is-selected' : ''}" data-histogram-bin data-side="${b.side}" data-bin-index="${b.index}" data-bin-from="${b.from}" data-bin-to="${b.to}" data-count="${b.count}" data-uids="${esc(b.uids.join(','))}" aria-label="${esc(label)} · ${b.count} 人">
      <span class="delta-plot"><span class="delta-bar ${kind}" style="height:${pct}%" data-bin-bar data-count="${b.count}"></span></span>
      <span class="delta-range">${esc(label)}</span>
    </div>`;
  };
  return { ordered, maxCount, width, binsPerSide, html: ordered.map(binHtml).join('') };
}

function renderVersions(s) {
  const versions = snapshot.versions || { items: [], comparisons: [] };
  const items = versions.items || [];
  const opt = (cur) => items.map((v) => `<option value="${esc(v.edition)}"${v.edition === cur ? ' selected' : ''}>${esc(v.name)}（${esc(v.edition)}）</option>`).join('');
  const comp = currentComparison(s);
  let body = '';
  if (!comp) {
    body = `<div class="empty-state" data-no-comparison="true">没有 <b>${esc(s.compare.baseline)}</b> → <b>${esc(s.compare.candidate)}</b> 的版本对比证据（不可用）。</div>`;
  } else {
    const users = comp.users || [];
    const down = users.filter((u) => u.delta < 0);
    const flat = users.filter((u) => u.delta === 0);
    const up = users.filter((u) => u.delta > 0);
    const hist = deltaHistogram(users, s.selection.diffUid);
    const rows = users.map((u) => {
      const user = userById(u.uid);
      const hasReq = u.requestId && (snapshot.requests || []).some((r) => r.requestId === u.requestId);
      const cls = u.delta > 0 ? 'diff-pos' : u.delta < 0 ? 'diff-neg' : 'diff-zero';
      const on = s.selection.diffUid === u.uid;
      return `<tr class="is-clickable${on ? ' is-selected' : ''}" data-action="select-diff-user" data-uid="${esc(u.uid)}">
        <td class="mono">${esc(u.uid)}</td><td>${esc(user?.name || `观众 ${u.uid}`)}</td>
        <td class="num">${fmtScore(u.baseline)}</td><td class="num">${fmtScore(u.candidate)}</td>
        <td class="num ${cls}" data-user-delta="${esc(u.uid)}">${u.delta > 0 ? '+' : ''}${fmtScore(u.delta)}</td>
        <td>${hasReq ? `<span class="tag blue">对应 ${esc(u.requestId)}</span>` : '<span class="tag amber">缺少匹配记录</span>'}</td>
        <td><button type="button" class="btn is-small" data-action="diff-profile" data-uid="${esc(u.uid)}">查看画像</button></td>
      </tr>`;
    }).join('');
    body = `<div class="panel">
        <h2 class="panel-title">逐用户 NDCG@10 差值分布<span class="panel-sub">横轴为候选 − 基线的 NDCG@10 差值（0 居中单列），纵轴为人数；左侧珊瑚表示下降、右侧薄荷表示提升、灰色为持平；每侧 ${hist.binsPerSide} 个等宽区间，稀疏样本如实分箱</span></h2>
        ${users.length ? `<div class="delta-chart" data-histogram data-delta-chart data-zero-centered="true" data-x-axis="delta" data-y-axis="count" data-bin-width="${hist.width}" data-bins-per-side="${hist.binsPerSide}" data-max-count="${hist.maxCount}">
          <div class="delta-yaxis" aria-hidden="true"><span>${hist.maxCount}</span><span>${hist.maxCount > 1 ? Math.ceil(hist.maxCount / 2) : ''}</span><span>0</span></div>
          <div class="delta-bars" data-histogram-bins>${hist.html}</div>
        </div>
        <div class="delta-xnote">横轴：NDCG@10 差值（候选 − 基线）· 区间宽 ${fmtScore(hist.width)} · 纵轴：人数</div>` : '<div class="rb-note">没有逐用户差异记录（不可用）</div>'}
        <div class="delta-summary">
          <span class="delta-chip down" data-version-bucket="down" data-count="${down.length}"><b>${down.length}</b> 人下降</span>
          <span class="delta-chip flat" data-version-bucket="flat" data-count="${flat.length}"><b>${flat.length}</b> 人持平</span>
          <span class="delta-chip up" data-version-bucket="up" data-count="${up.length}"><b>${up.length}</b> 人提升</span>
        </div>
      </div>
      <div class="panel">
        <h2 class="panel-title">差异表<span class="panel-sub">点选用户查看画像与对应请求；缺失匹配记录时如实说明</span></h2>
        <div class="table-scroll"><table class="data"><thead><tr><th>观众</th><th>名称</th><th class="num">基线 NDCG@10</th><th class="num">候选 NDCG@10</th><th class="num">变化</th><th>对应请求</th><th></th></tr></thead><tbody>${rows || '<tr><td colspan="7" class="muted">该版本对没有逐用户差异记录（不可用）</td></tr>'}</tbody></table></div>
      </div>`;
  }
  els.main.innerHTML = `<div class="ws-head">
      <div><h1 class="ws-title">模型版本</h1><p class="ws-sub">逐用户差值分布、差异表与只读检查；对比版本独立于当前全局版本。</p></div>
    </div>
    <div class="panel">
      <div class="version-controls">
        <label>基线版本 <select id="versionBaseline" aria-label="基线版本">${opt(s.compare.baseline)}</select></label>
        <span class="dim">→</span>
        <label>候选版本 <select id="versionCandidate" aria-label="候选版本">${opt(s.compare.candidate)}</select></label>
        <span class="version-current">当前全局版本（上下文）：<b>${esc(s.context.edition || '—')}</b> · 窗口 t${esc(s.context.window ?? '—')} · 只读</span>
      </div>
    </div>${body}`;
}

/* ---------- O7 monitoring ---------- */
function timeSeriesSvg(points) {
  if (!Array.isArray(points) || !points.length) return '';
  const W = 960; const H = 210; const L = 44; const R = 16; const T = 16; const B = 28;
  const vals = points.flatMap((p) => [p.p50Ms, p.p95Ms]).filter(isNum);
  if (!vals.length) return '';
  const minV = Math.min(...vals); const maxV = Math.max(...vals);
  const y0 = Math.max(0, Math.floor(minV - 8)); const y1 = Math.ceil(maxV + 8);
  const plotW = W - L - R; const plotH = H - T - B;
  const px = (i) => points.length <= 1 ? L + plotW / 2 : L + (i / (points.length - 1)) * plotW;
  const py = (v) => T + plotH - ((v - y0) / (y1 - y0 || 1)) * plotH;
  const grid = [0, 0.5, 1].map((f) => {
    const val = y0 + (y1 - y0) * f; const y = py(val);
    return `<line class="grid-line" x1="${L}" y1="${y.toFixed(1)}" x2="${W - R}" y2="${y.toFixed(1)}"/><text class="axis-label" x="${L - 6}" y="${(y + 3).toFixed(1)}" text-anchor="end">${Math.round(val)}</text>`;
  }).join('');
  const step = points.length > 10 ? 2 : 1;
  const xlabels = points.map((p, i) => i % step === 0 ? `<text class="axis-label" x="${px(i).toFixed(1)}" y="${H - 9}" text-anchor="middle">${esc(p.label || String(p.ts || '').slice(11, 16))}</text>` : '').join('');
  const lineFor = (key, cls, color) => {
    const pts = points.map((p, i) => `${px(i).toFixed(1)},${py(p[key]).toFixed(1)}`).join(' ');
    const dots = points.map((p, i) => `<circle cx="${px(i).toFixed(1)}" cy="${py(p[key]).toFixed(1)}" r="2.4" fill="${color}"><title>${esc(p.label || '')} · ${key === 'p50Ms' ? 'P50' : 'P95'} ${p[key]} ms</title></circle>`).join('');
    return `<polyline class="${cls}" data-series="${key === 'p50Ms' ? 'p50' : 'p95'}" points="${pts}" fill="none" stroke="${color}" stroke-width="2" stroke-linejoin="round"/>${dots}`;
  };
  return `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="聚合延迟分位数时间序列" data-series-points="${points.length}">${grid}${xlabels}${lineFor('p50Ms', 'series-p50', '#7fb8ff')}${lineFor('p95Ms', 'series-p95', '#ffb86b')}</svg>`;
}

function waterfallHtml(b) {
  if (!b) return '<div class="empty-state">没有匹配请求（不可用）。</div>';
  if (!b.timing) return '<div class="empty-state" data-timing="unavailable">该请求未记录分段耗时（不可用）。</div>';
  const stages = Array.isArray(b.timing.stages) ? b.timing.stages : [];
  if (!stages.length) {
    return `<div class="empty-state" data-timing="missing-stages">缺少分段计时（不可用）· 总耗时 ${fmtMs(b.timing.totalMs)}</div>`;
  }
  const stageStart = (st) => {
    for (const key of ['startMs', 'offsetMs', 'start']) {
      if (isNum(st[key])) return Number(st[key]);
    }
    return null;
  };
  const recordedStarts = stages.map(stageStart);
  const anyExplicitStart = recordedStarts.some((v) => v !== null);
  const allMs = stages.every((st) => isNum(st.ms) && Number(st.ms) >= 0);
  const allStarts = recordedStarts.every((v) => v !== null && v >= 0);
  const totalRecorded = isNum(b.timing.totalMs) ? Number(b.timing.totalMs) : null;
  let mode = null;
  let positions = [];
  if (anyExplicitStart) {
    if (allStarts && allMs) {
      mode = 'explicit-start';
      positions = stages.map((st, i) => ({ start: recordedStarts[i], ms: Number(st.ms) }));
    }
  } else if (allMs) {
    mode = 'cumulative';
    let cursor = 0;
    positions = stages.map((st) => {
      const p = { start: cursor, ms: Number(st.ms) };
      cursor += p.ms;
      return p;
    });
  }
  if (!mode) {
    return `<div class="waterfall-box" data-waterfall-request="${esc(b.requestId)}" data-waterfall-mode="unavailable">
      <div class="empty-state" data-timing="indeterminate">分段时间或起点记录不足，无法在共用毫秒刻度上定位（不编造）· 总耗时 ${fmtMs(b.timing.totalMs)}</div>
    </div>`;
  }
  const sumEnd = Math.max(0, ...positions.map((p) => p.start + p.ms));
  const total = totalRecorded !== null ? totalRecorded : sumEnd;
  const scale = Math.max(1, total, sumEnd);
  const pct = (v) => ((v / scale) * 100).toFixed(3);
  const rows = stages.map((st, i) => {
    const p = positions[i];
    return `<div class="waterfall-row" data-stage-index="${i}" data-stage-name="${esc(st.name)}" data-start-ms="${p.start}" data-ms="${p.ms}">
      <span>${esc(st.name)}</span>
      <span class="waterfall-track"><span class="waterfall-fill" data-stage-fill data-start-ms="${p.start}" data-ms="${p.ms}" style="left:${pct(p.start)}%;width:${pct(p.ms)}%"></span></span>
      <span class="waterfall-num">${fmtMs(p.ms)}</span>
    </div>`;
  }).join('');
  const diffNote = totalRecorded !== null && Math.abs(totalRecorded - sumEnd) > 1e-9
    ? '；记录总耗时与分段终点的差异如实保留'
    : '';
  return `<div class="waterfall-box" data-waterfall-request="${esc(b.requestId)}" data-waterfall-mode="${mode}" data-scale-total-ms="${scale}">${rows}
    <div class="waterfall-axis-row" aria-hidden="true"><span></span><span class="waterfall-ticks"><span>0 ms</span><span>${fmtMs(scale / 2)}</span><span>${fmtMs(scale)}</span></span><span></span></div>
    <div class="waterfall-row waterfall-total" data-waterfall-total><span><b>总耗时</b></span><span class="waterfall-track"><span class="waterfall-fill is-total" data-total-fill style="left:0%;width:${pct(total)}%"></span></span><span class="waterfall-num">${fmtMs(total)}</span></div>
    <div class="waterfall-note">共用毫秒刻度 0–${esc(fmtMs(scale))}；${mode === 'explicit-start' ? '阶段起点使用记录的实值' : '阶段起点按记录顺序与分段耗时累积'}${diffNote}。</div>
  </div>`;
}

function renderMonitoring(s) {
  const tab = s.selection.monitorTab || 'requests';
  const b = s.bound;
  const mon = snapshot.monitoring;
  let body = '';
  if (tab === 'requests') {
    const series = mon?.series || [];
    const chart = series.length
      ? `<div class="panel"><h2 class="panel-title">聚合延迟分位数<span class="panel-sub">P50 / P95 是聚合统计，不代表任何一次请求的耗时</span></h2>
          <div class="series-box">${timeSeriesSvg(series)}</div>
          <div class="legend-row"><span class="legend-item"><span class="legend-swatch" style="background:#7fb8ff"></span>P50</span><span class="legend-item"><span class="legend-swatch" style="background:#ffb86b"></span>P95</span><span class="dim">纵轴毫秒 · ${series.length} 个时间点</span></div>
        </div>`
      : '<div class="panel"><h2 class="panel-title">聚合延迟分位数</h2><div class="empty-state">本机模式未提供聚合延迟序列（不可用）。</div></div>';
    const reqRows = (snapshot.requests || []).map((r) => {
      const on = r.requestId === s.context.requestId;
      return `<tr class="is-clickable${on ? ' is-selected' : ''}" data-action="select-monitor-request" data-request="${esc(r.requestId)}">
        <td class="mono">${esc(r.requestId)}</td><td>${esc(r.uid)}</td><td>t${esc(r.window)}</td><td class="muted">${esc(r.edition)}</td><td class="num">${fmtMs(r.timing?.totalMs)}</td>
      </tr>`;
    }).join('');
    body = `${chart}
      <div class="req-layout" style="margin-top:12px">
        <div class="panel"><h2 class="panel-title">单次请求耗时瀑布<span class="panel-sub">${b ? esc(b.requestId) + ' · 总耗时 ' + fmtMs(b.timing?.totalMs) : '未选择请求'}</span></h2>${waterfallHtml(b)}</div>
        <div class="panel"><h2 class="panel-title">请求列表<span class="panel-sub">选择一条请求一次恢复四项上下文</span></h2>
          <div class="table-scroll"><table class="data"><thead><tr><th>请求</th><th>观众</th><th>窗口</th><th>版本</th><th class="num">总耗时</th></tr></thead><tbody>${reqRows || '<tr><td colspan="5" class="muted">尚未装入请求（不可用）</td></tr>'}</tbody></table></div>
        </div>
      </div>`;
  } else if (tab === 'resources') {
    const res = mon?.resources || [];
    if (!res.length) body = '<div class="empty-state">本机模式未提供资源使用记录（不可用）。</div>';
    else {
      const maxCpu = Math.max(100, ...res.map((r) => r.cpuPct));
      const maxMem = Math.max(1, ...res.map((r) => r.memMb));
      const chartSvg = (key, color, max, label) => {
        const W = 740; const H = 170; const L = 40; const R = 12; const T = 12; const B = 24;
        const pts = res.map((r, i) => `${(L + (i / Math.max(1, res.length - 1)) * (W - L - R)).toFixed(1)},${(T + (H - T - B) - (r[key] / max) * (H - T - B)).toFixed(1)}`).join(' ');
        const dots = res.map((r, i) => `<circle cx="${(L + (i / Math.max(1, res.length - 1)) * (W - L - R)).toFixed(1)}" cy="${(T + (H - T - B) - (r[key] / max) * (H - T - B)).toFixed(1)}" r="2.4" fill="${color}"><title>${esc(r.label)} · ${label} ${r[key]}</title></circle>`).join('');
        return `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${label}">${[0, 0.5, 1].map((f) => { const y = T + (H - T - B) * (1 - f); return `<line class="grid-line" x1="${L}" y1="${y}" x2="${W - R}" y2="${y}"/><text class="axis-label" x="${L - 6}" y="${y + 3}" text-anchor="end">${Math.round(max * f)}</text>`; }).join('')}<polyline points="${pts}" fill="none" stroke="${color}" stroke-width="2"/>${dots}</svg>`;
      };
      body = `<div class="panel"><h2 class="panel-title">CPU 使用率<span class="panel-sub">合成示例聚合记录，非单次请求耗时</span></h2><div class="resource-chart">${chartSvg('cpuPct', '#7ee2b8', maxCpu, 'CPU%')}</div></div>
        <div class="panel"><h2 class="panel-title">内存使用<span class="panel-sub">MB（合成示例聚合记录）</span></h2><div class="resource-chart">${chartSvg('memMb', '#7fb8ff', maxMem, 'MB')}</div></div>
        <div class="panel"><table class="data"><thead><tr><th>时间</th><th class="num">CPU %</th><th class="num">内存 MB</th></tr></thead><tbody>${res.map((r) => `<tr><td>${esc(r.label)}</td><td class="num">${r.cpuPct}</td><td class="num">${r.memMb}</td></tr>`).join('')}</tbody></table></div>`;
    }
  } else {
    const jobs = mon?.jobs || [];
    body = jobs.length
      ? `<div class="panel"><h2 class="panel-title">作业记录<span class="panel-sub">只读作业记录，不代表当前请求耗时</span></h2>
        <div class="table-scroll"><table class="data"><thead><tr><th>作业</th><th>名称</th><th>状态</th><th class="num">耗时</th><th>完成时间</th><th>窗口</th></tr></thead><tbody>
        ${jobs.map((j) => `<tr><td class="mono">${esc(j.jobId)}</td><td>${esc(j.name)}</td><td><span class="tag ${j.status === '成功' ? 'mint' : 'amber'}">${esc(j.status)}</span></td><td class="num">${j.durationMs ? fmtMs(j.durationMs) : '—'}</td><td>${esc(j.finishedAt)}</td><td>t${esc(j.window)}</td></tr>`).join('')}
        </tbody></table></div></div>`
      : '<div class="empty-state">本机模式未提供作业记录（不可用）。</div>';
  }
  const livePanel = !snapshot.synthetic ? `<div class="panel"><div class="live-loader">
      <span class="muted">装入本机请求：</span>
      <input id="liveUidInput" type="text" inputmode="numeric" placeholder="观众 uid（整数）" value="${esc(uiState.liveUid)}" aria-label="观众 uid">
      <button type="button" class="btn is-primary" data-action="load-live-request" ${uiState.liveBusy ? 'disabled' : ''}>${uiState.liveBusy ? '读取中…' : '读取请求（单次 ask，返回 A/B/C）'}</button>
      <span class="dim" style="font-size:11px">不自动回退到合成数据；未知用户返回不可用。</span>
      ${uiState.liveError ? `<span style="color:var(--coral);font-size:11px" data-live-error>${esc(uiState.liveError)}</span>` : ''}
    </div></div>` : '';
  els.main.innerHTML = `<div class="ws-head">
      <div><h1 class="ws-title">运行监控</h1><p class="ws-sub">聚合分位数与单次请求瀑布分开；选请求查看分解并定位到同一链路。</p></div>
      <div class="ws-tabs" role="tablist" aria-label="运行监控视图">
        <button type="button" class="${tab === 'requests' ? 'is-active' : ''}" data-action="monitor-tab" data-tab="requests">请求分析</button>
        <button type="button" class="${tab === 'resources' ? 'is-active' : ''}" data-action="monitor-tab" data-tab="resources">资源使用</button>
        <button type="button" class="${tab === 'jobs' ? 'is-active' : ''}" data-action="monitor-tab" data-tab="jobs">作业记录</button>
      </div>
    </div>
    ${livePanel}${body}`;
}

/* ---------- rightbar ---------- */
function renderRightbar(s) {
  const ws = s.workspace;
  let body = '';
  if (ws === 'overview') body = rightOverview(s);
  else if (ws === 'features') body = rightFeatures(s);
  else if (ws === 'profile') body = rightProfile(s);
  else if (ws === 'rankings') body = rightRankings(s);
  else if (ws === 'lab') body = rightLab(s);
  else if (ws === 'versions') body = rightVersions(s);
  else if (ws === 'monitoring') body = rightMonitoring(s);
  els.rightbar.innerHTML = `${contextCardHtml()}<div class="rb-section" data-right-workspace="${esc(ws)}">${body}</div>`;
}

function rightOverview(s) {
  const nodeId = s.selection.overviewNode || 'pool';
  const node = CANVAS_NODES.find((n) => n.id === nodeId);
  const b = s.bound;
  if (!node) return '<div class="rb-note">未选择节点</div>';
  const targetLabel = node.target ? workspaceLabel(node.target) : '';
  let extra = '';
  if (node.id === 'pool') {
    const ch = b?.candidates?.channels || [];
    const maxCh = Math.max(1, ...ch.map((c) => Number(c.count) || 0));
    const bars = ch.length
      ? ch.map((c) => `<div class="bar-row"><span>${esc(c.key)}</span><span class="bar-track"><span class="bar-fill" style="width:${Math.round((Number(c.count) || 0) / maxCh * 100)}%"></span></span><span class="bar-num">${esc(c.count)}</span></div>`).join('')
      : '<div class="rb-note">四路召回统计不可用（未记录）。</div>';
    const poolMovies = b ? [...new Set([...b.c, ...b.a, ...b.b])].slice(0, 5) : [];
    const movieBtns = poolMovies.length
      ? poolMovies.map((id) => `<button type="button" class="btn is-small" style="margin:3px 4px 0 0" data-action="open-movie-rankings" data-movie="${esc(id)}">${esc(movieTitle(id))}</button>`).join('')
      : '<div class="rb-note">没有可展示的候选片（不可用）。</div>';
    extra = `<div class="rb-section">
        <div class="rb-title">候选池概览</div>
        <dl class="rb-kv">
          <dt>去重数量</dt><dd data-pool-dedup="${b?.candidates?.dedup != null ? esc(b.candidates.dedup) : ''}">${b?.candidates?.dedup != null ? esc(b.candidates.dedup) + ' 项' : '不可用'}</dd>
          <dt>原始数量</dt><dd>${b?.candidates?.raw != null ? esc(b.candidates.raw) + ' 项' : '不可用'}</dd>
          <dt>候选片</dt><dd>${movieBtns}</dd>
        </dl>
        <div class="rb-title" style="margin-top:12px">四路召回</div>${bars}
      </div>`;
  }
  const actions = node.target
    ? `<div class="rb-section"><button type="button" class="btn is-primary" data-action="open-node" data-node="${esc(node.id)}">进入${esc(targetLabel)} →</button><div class="rb-note">也可以双击画布节点进入。${node.id === 'pool' ? '进入后会选中当前请求的对应电影。' : ''}</div></div>`
    : '';
  return `<div class="rb-title">节点详情</div>
    <dl class="rb-kv">
      <dt>节点</dt><dd>${esc(node.label)}</dd>
      <dt>层级</dt><dd>${esc(node.layer)}</dd>
      <dt>当前值</dt><dd>${esc(nodeMetaText(node, s))}</dd>
    </dl>
    <div class="rb-note">${esc(node.desc)}</div>${extra}${actions}`;
}

function rightFeatures(s) {
  const feature = featureById(s.selection.featureId || 'f_rating_count');
  const lineageNode = (snapshot.featureLineage?.nodes || []).find((n) => n.id === s.selection.lineageNode);
  const contextUnknown = Boolean(s.context.uid && userById(s.context.uid)?.unknown);
  const previewUid = contextUnknown || !profileCapability(s).ok ? null : s.selection.previewUid;
  const row = previewUid != null
    ? (snapshot.featureLineage?.previewRows || []).find((r) => String(r.uid) === String(previewUid))
    : null;
  let html = '<div class="rb-title">字段详情</div>';
  if (!feature) {
    html += '<div class="rb-note">该字段不可用（未记录）。</div>';
  } else {
    html += `<dl class="rb-kv">
      <dt>字段</dt><dd><b>${esc(feature.name)}</b> <span class="mono dim">${esc(feature.id)}</span></dd>
      <dt>类型</dt><dd>${esc(feature.type)}</dd>
      <dt>粒度</dt><dd>${esc(feature.granularity)}</dd>
      <dt>来源</dt><dd>${esc(feature.source)}</dd>
      <dt>缺失率</dt><dd>${fmtPct(feature.missingRate, 1)}</dd>
    </dl>
    <div class="rb-title" style="margin-top:12px">分布</div>${distributionBars(feature.distribution)}
    <div class="rb-title" style="margin-top:12px">计算逻辑</div><div class="rb-note" style="margin-top:0">${esc(feature.logic)}</div>`;
  }
  if (lineageNode && !lineageNode.featureId) {
    html += `<div class="rb-section"><div class="rb-title">血缘节点</div><dl class="rb-kv"><dt>节点</dt><dd>${esc(lineageNode.label)}</dd><dt>类型</dt><dd>${esc(lineageNode.kind === 'source' ? '数据源' : lineageNode.kind === 'excluded' ? '排除项' : '转换')}</dd></dl></div>`;
  }
  if (row) {
    html += `<div class="rb-section" data-preview-row="${esc(row.uid)}"><div class="rb-title">预览行 ${esc(row.uid)}</div><dl class="rb-kv">
      <dt>历史条数</dt><dd>${esc(row.historyCount ?? '不可用')}</dd>
      <dt>评分次数</dt><dd>${esc(row.f_rating_count ?? '不可用')}</dd>
      <dt>类型偏好</dt><dd>${row.f_genre_affinity != null ? Number(row.f_genre_affinity).toFixed(2) : '不可用'}</dd>
      <dt>精排分数</dt><dd>${row.f_lambda_score != null ? Number(row.f_lambda_score).toFixed(2) : '不可用'}</dd>
    </dl>`;
    if (s.context.uid && String(row.uid) === String(s.context.uid)) {
      html += '<button type="button" class="btn is-primary" style="margin-top:10px" data-action="goto-profile">进入当前观众画像 →</button>';
    } else {
      html += '<div class="rb-note">这不是当前上下文观众，不能直接进入画像；请先切换观众。</div>';
    }
    html += '</div>';
  }
  return html;
}

function rightProfile(s) {
  const uid = s.context.uid;
  const data = profileData(uid);
  let html = '';
  if (!data) {
    html = `<div class="rb-title">观众画像</div><div class="rb-note">${uid ? (userById(uid)?.unknown ? '未知观众不提供画像（不可用）。' : '没有该观众的评分记录（不可用）。') : '未选择观众。'}</div>`;
    return html;
  }
  const cap = profileCapability(s);
  if (!cap.ok) {
    return `<div class="rb-title">观众画像</div><div class="rb-note" data-profile-unavailable="${esc(cap.code)}">${esc(cap.text)}</div>`;
  }
  const { entries, months } = data;
  const storedRange = s.selection.profileRange || {};
  let start = storedRange.start && months.includes(storedRange.start) ? storedRange.start : (months[0] || null);
  let end = storedRange.end && months.includes(storedRange.end) ? storedRange.end : (months[months.length - 1] || null);
  if (start && end && start > end) { const t = start; start = end; end = t; }
  const filtered = entries.filter((e) => (!start || e.month >= start) && (!end || e.month <= end));
  const highGenres = new Map();
  for (const e of filtered) if (Number(e.rating) >= 4) for (const g of e.genres) highGenres.set(g, (highGenres.get(g) || 0) + 1);
  const pref = [...highGenres.entries()].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0], 'zh'));
  const maxHigh = Math.max(1, ...pref.map((x) => x[1]));
  const bars = pref.length
    ? pref.slice(0, 6).map(([g, n]) => `<div class="bar-row"><span>${esc(g)}</span><span class="bar-track"><span class="bar-fill" style="width:${Math.round(n / maxHigh * 100)}%"></span></span><span class="bar-num">${n}</span></div>`).join('')
    : '<div class="rb-note">该范围内没有高分偏好可展示。</div>';
  return `<div class="rb-title">高分偏好（评分 ≥ 4）</div>${bars}
    <div class="rb-section"><dl class="rb-kv">
      <dt>日期范围</dt><dd data-profile-range>${esc(start ? monthLabel(start) : '—')} – ${esc(end ? monthLabel(end) : '—')}</dd>
      <dt>本地窗口</dt><dd>日期筛选只影响本图与记录；全局开发窗保持 t${esc(s.context.window ?? '—')}</dd>
    </dl>
    <button type="button" class="btn is-primary" style="margin-top:10px" data-action="goto-rankings" ${s.bound ? '' : 'disabled title="当前没有匹配请求"'}>查看推荐链路 →</button>
    <div class="rb-note">${s.bound ? '仍指向原请求 ' + esc(s.bound.requestId) + '（不改上下文）。' : '当前没有匹配请求，无法查看推荐链路。'}</div>
    </div>`;
}

function rightRankings(s) {
  const b = s.bound;
  if (!b) return `<div class="rb-title">所选电影</div><div class="rb-note">${esc(noMatchText(s))}</div>`;
  const movieId = s.selection.movieId;
  if (movieId == null) return '<div class="rb-title">所选电影</div><div class="rb-note">当前请求的榜单为空，未选择电影（不编造影片）。</div>';
  const m = movieById(movieId);
  const ra = rankOf(b.a, movieId); const rb = rankOf(b.b, movieId); const rc = rankOf(b.c, movieId);
  const csrc = cSourceForMovie(String(movieId), b);
  const ev = b.evidence?.[String(movieId)] || null;
  const recallRows = ev?.recallRanks
    ? ['EASE', 'ItemCF', 'ALS', 'Tags'].map((k) => `<li><span class="k">${k}</span><span class="v">${ev.recallRanks[k] != null ? '第 ' + esc(ev.recallRanks[k]) + ' 名' : '未记录'}</span></li>`).join('')
    : '';
  const recallHtml = ev?.recallRanks
    ? `<ul class="kv-list" data-recall-evidence>${recallRows}</ul>`
    : '<div class="rb-note" data-recall-evidence="unavailable">不可用（缺少召回证据）。</div>';
  const featureIds = Array.isArray(ev?.features) ? ev.features : [];
  const featuresHtml = featureIds.length
    ? featureIds.map((fid) => `<button type="button" class="btn is-small" style="margin:3px 4px 0 0" data-action="goto-feature" data-feature="${esc(fid)}">查看特征 ${esc(fid)}</button>`).join('')
    : '<div class="rb-note" data-feature-evidence="unavailable">不可用（缺少排序特征证据）。</div>';
  const routes = routeEntries(b.routes);
  const routesHtml = routes.length
    ? `<ul class="kv-list" data-routes>${routes.map(([k, v]) => `<li><span class="k">${esc(k)}</span><span class="v mono">${esc(v)}</span></li>`).join('')}</ul><div class="rb-note">仅选择器执行路径，不代表影片名次、候选池大小或阶段耗时。</div>`
    : '<div class="rb-note" data-routes="unavailable">未记录选择器执行路径（不可用）。</div>';
  return `<div class="rb-title">所选电影</div>
    <div class="rb-value" style="font-size:14px">${esc(m.title)} <span class="mono dim" style="font-size:11px">${esc(movieId)}</span></div>
    <div class="rb-section"><div class="rb-title">所在榜位</div>
      <dl class="rb-kv">
        <dt>A 固定融合</dt><dd data-rank-a="${ra ?? ''}">${ra ? '第 ' + ra + ' 名' : '未上榜'}</dd>
        <dt>B 学习精排</dt><dd data-rank-b="${rb ?? ''}">${rb ? '第 ' + rb + ' 名' : '未上榜'}</dd>
        <dt>C 分组补位</dt><dd data-rank-c="${rc ?? ''}">${rc ? '第 ' + rc + ' 名' : '未上榜'}</dd>
      </dl>
    </div>
    <div class="rb-section"><div class="rb-title">C 的最终来源</div>
      <div data-final-source="${esc(csrc.source)}"><span class="tag ${csrc.source === 'B' ? 'blue' : csrc.source === 'A' ? 'mint' : 'amber'}">${csrc.source === 'B' ? 'B 学习精排' : csrc.source === 'A' ? 'A 固定融合' : csrc.source === 'not-in-c' ? '未进入 C' : '不可用'}</span></div>
      <div class="rb-note">${esc(csrc.reason)}</div>
      ${b.hiddenCount > 0 ? `<div class="rb-note">屏蔽 ${esc(b.hiddenCount)} 项（不补位）；缺少屏蔽前名次证据，不由屏蔽后名次反推来源。</div>` : ''}
    </div>
    <div class="rb-section"><div class="rb-title">召回名次<span class="panel-sub">仅在有证据时显示</span></div>${recallHtml}</div>
    <div class="rb-section"><div class="rb-title">排序特征</div>${featuresHtml}</div>
    <div class="rb-section"><div class="rb-title">选择器执行路径 (routes)</div>${routesHtml}</div>
      <div class="rb-note" style="margin-top:0">${esc(b.source === 'archive' ? '显式存档：无完整历史，来源不反推。' : (b.hiddenCount > 0 ? '发生屏蔽：缺少屏蔽前名次证据时不反推 C 来源。' : policyText(b.historyCount)))}</div></div>`;
}

function rightLab(s) {
  const strategies = snapshot.strategies || [];
  const selectedId = s.selection.strategyId || s.selection.baselineStrategyId || strategies.find((st) => st.baseline)?.id || strategies[0]?.id || null;
  const selected = strategies.find((st) => st.id === selectedId) || null;
  const baselineId = s.selection.baselineStrategyId || strategies.find((st) => st.baseline)?.id || strategies[0]?.id || null;
  const baseline = strategies.find((st) => st.id === baselineId) || null;
  if (!selected) return '<div class="rb-title">策略详情</div><div class="rb-note">本机模式未提供策略数据（不可用）。</div>';
  const baselineOpts = strategies.map((st) => `<option value="${esc(st.id)}"${st.id === baselineId ? ' selected' : ''}>${esc(st.id)} · ${esc(st.name)}${st.baseline ? '（基线）' : ''}</option>`).join('');
  const recs = (snapshot.experimentRecords || []).filter((r) => r.strategyId === selected.id || (selected.records || []).includes(r.id));
  const recordHtml = recs.map((r) => `<button type="button" class="btn is-small" style="margin:3px 4px 0 0" data-action="goto-record" data-record="${esc(r.id)}">${esc(r.id)} · t${esc(r.window)} · ${esc(r.measurement)}</button>`).join('');
  let detail = '';
  if (s.selection.labTab === 'records' && s.selection.recordId) {
    const rec = (snapshot.experimentRecords || []).find((r) => r.id === s.selection.recordId);
    if (rec) {
      const reqExists = rec.requestId && (snapshot.requests || []).some((r) => r.requestId === rec.requestId);
      detail = `<div class="rb-section" data-record-detail="${esc(rec.id)}">
        <div class="rb-title">实验记录 ${esc(rec.id)}</div>
        <dl class="rb-kv">
          <dt>策略</dt><dd>${esc(rec.strategyId)}</dd>
          <dt>条件</dt><dd>t${esc(rec.window)} · ${esc(rec.edition)} · ${esc(rec.measurement)} · ${esc(rec.mode)}</dd>
          <dt>配对成本</dt><dd>${rec.paired ? '有（CPU ' + fmtMs(rec.cpuMs) + ' · 墙钟 ' + fmtMs(rec.wallMs) + '）' : '无（未配对）'}</dd>
          <dt>指标</dt><dd>NDCG@10 ${fmtScore(rec.ndcg10)} · Recall@10 ${fmtScore(rec.recall10)} · Recall@100 ${fmtScore(rec.recall100)}</dd>
          <dt>日期</dt><dd>${esc(rec.startedAt)}</dd>
        </dl>
        <div class="rb-note">${esc(rec.note || '')}</div>
        ${reqExists ? `<button type="button" class="btn is-primary" style="margin-top:9px" data-action="open-request" data-request="${esc(rec.requestId)}" data-target="monitoring">定位到原请求 ${esc(rec.requestId)} →</button>` : '<div class="rb-note">该记录没有对应请求（不可用）。</div>'}
      </div>`;
    }
  }
  const paramsHtml = s.selection.labTab === 'params'
    ? `<div class="rb-section"><div class="rb-title">参数（只读）</div><pre class="params-readonly" data-readonly="true">${esc(JSON.stringify(selected.params ?? {}, null, 2))}</pre></div>`
    : '';
  return `<div class="rb-title">所选策略</div>
    <dl class="rb-kv">
      <dt>策略</dt><dd><b>${esc(selected.id)}</b> ${esc(selected.name)}</dd>
      <dt>条件</dt><dd>t${esc(selected.window)} · ${esc(selected.edition)} · ${esc(selected.measurement)} · ${esc(selected.mode)}</dd>
      <dt>指标</dt><dd>NDCG@10 ${fmtScore(selected.ndcg10)} · Recall@10 ${fmtScore(selected.recall10)} · Recall@100 ${fmtScore(selected.recall100)}</dd>
      <dt>成本</dt><dd>${selected.paired ? 'CPU ' + fmtMs(selected.cpuMs) + ' · 墙钟 ' + fmtMs(selected.wallMs) : '无配对成本'}</dd>
    </dl>
    <div class="rb-section"><label class="range-controls">对照组 <select id="baselineSelect" aria-label="对照组策略">${baselineOpts}</select></label>${compareBlockHtml(s, baseline, selected)}</div>
    <div class="rb-section"><div class="rb-title">实验记录</div>${recordHtml || '<div class="rb-note">该策略没有实验记录（不可用）。</div>'}</div>
    ${detail}${paramsHtml}`;
}

function rightVersions(s) {
  const comp = currentComparison(s);
  if (!comp) return '<div class="rb-title">版本对比</div><div class="rb-note">当前版本对没有对比证据（不可用）。</div>';
  const checks = comp.checks || [];
  const statusTag = (st) => st === '通过' ? 'mint' : st === '警告' ? 'amber' : '';
  const diffRow = (comp.users || []).find((u) => u.uid === s.selection.diffUid);
  let diffHtml = '<div class="rb-note">选择差异用户查看画像和对应请求。</div>';
  if (diffRow) {
    const req = diffRow.requestId ? (snapshot.requests || []).find((r) => r.requestId === diffRow.requestId) : null;
    diffHtml = `<div data-diff-user="${esc(diffRow.uid)}">
      <dl class="rb-kv">
        <dt>观众</dt><dd>${esc(diffRow.uid)} · ${esc(userById(diffRow.uid)?.name || '')}</dd>
        <dt>基线</dt><dd>${fmtScore(diffRow.baseline)}</dd>
        <dt>候选</dt><dd>${fmtScore(diffRow.candidate)}</dd>
        <dt>变化</dt><dd class="${diffRow.delta > 0 ? 'diff-pos' : diffRow.delta < 0 ? 'diff-neg' : 'diff-zero'}">${diffRow.delta > 0 ? '+' : ''}${fmtScore(diffRow.delta)}</dd>
        <dt>对应请求</dt><dd>${req ? '对应 ' + esc(diffRow.requestId) : '<span data-missing-record="true">缺少匹配记录（该对比行未绑定请求）</span>'}</dd>
      </dl>
      <div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:9px">
        ${req ? `<button type="button" class="btn is-primary" data-action="open-request" data-request="${esc(diffRow.requestId)}" data-target="rankings">打开对应请求 →</button>` : ''}
        <button type="button" class="btn" data-action="diff-profile" data-uid="${esc(diffRow.uid)}">查看画像 →</button>
      </div>
    </div>`;
  }
  return `<div class="rb-title">发布检查（只读）</div>
    <ul class="check-list">${checks.map((c) => `<li><span>${esc(c.name)}<span class="check-detail">${esc(c.detail || '')}</span></span><span class="tag ${statusTag(c.status)}">${esc(c.status)}</span></li>`).join('') || '<li class="muted">没有检查记录（不可用）</li>'}</ul>
    <div class="rb-note">仅只读检查，无发布动作。</div>
    <div class="rb-section"><div class="rb-title">前十重合率</div><div class="rb-value" data-overlap="${comp.top10Overlap ?? ''}">${fmtPct(comp.top10Overlap, 0)}</div><div class="rb-note">基线 ${esc(comp.baseline)} → 候选 ${esc(comp.candidate)} · t${esc(comp.window)}</div></div>
    <div class="rb-section"><div class="rb-title">差异用户</div>${diffHtml}</div>`;
}

function rightMonitoring(s) {
  const b = s.bound;
  if (!b) {
    return `<div class="rb-title">请求详情</div><div class="rb-note">${esc(noMatchText(s))}</div>
      <div class="rb-note">监控、版本和实验室即使只有聚合证据，也保留当前筛选字段供返回。</div>`;
  }
  const stages = Array.isArray(b.timing?.stages) ? b.timing.stages : [];
  const mainStage = stages.length ? stages.reduce((best, st) => Number(st.ms) > Number(best.ms) ? st : best, stages[0]) : null;
  const originText = b.requestIdOrigin === 'local' ? '本地稳定标识（引擎未提供请求号）' : b.requestIdOrigin === 'fixture' ? '快照内请求号' : '引擎提供';
  return `<div class="rb-title">请求详情</div>
    <dl class="rb-kv">
      <dt>请求</dt><dd class="mono">${esc(b.requestId)} <span class="tag">${esc(originText)}</span></dd>
      <dt>观众</dt><dd>${esc(b.uid)} · ${esc(userById(b.uid)?.name || '')}</dd>
      <dt>总耗时</dt><dd data-request-total="${isNum(b.timing?.totalMs) ? Number(b.timing.totalMs).toFixed(1) : ''}">${fmtMs(b.timing?.totalMs)} <span class="dim" style="font-size:10.5px">（单次请求，非 P95）</span></dd>
      <dt>执行模式</dt><dd>${esc(b.execution || '不可用')}</dd>
      <dt>候选/返回</dt><dd>${b.candidates ? `${esc(b.candidates.raw ?? '—')} 候选 / ${esc(b.candidates.dedup ?? '—')} 去重` : '候选统计不可用'} · 返回 A${b.a.length}/B${b.b.length}/C${b.c.length}</dd>
      <dt>主要耗时</dt><dd>${mainStage ? esc(mainStage.name) + ' ' + fmtMs(mainStage.ms) : '不可用（缺少分段计时）'}</dd>
      <dt>来源</dt><dd>${esc(b.source)} · ${esc(b.edition)} · t${esc(b.window)}</dd>
    </dl>
    <button type="button" class="btn is-primary" style="margin-top:10px" data-action="goto-rankings-from-monitor">定位到推荐链路 →</button>
    <div class="rb-note">定位保持同一条请求与四项上下文，不重新组榜。</div>`;
}

/* ---------- actions ---------- */
function actionSelectStrategy(id) {
  if (!id) return;
  store.patchSelection({ strategyId: id });
}

async function actionOpenRequest(requestId, target) {
  if (!requestId) return;
  const res = await store.bindRequest(requestId);
  if (res.stale) return;
  if (!res.ok) {
    showToast('无法绑定该请求：' + (res.reason || 'no-request'));
    return;
  }
  store.navigate(target || 'monitoring');
}

async function actionLoadLiveRequest() {
  if (uiState.liveBusy) return;
  const input = document.getElementById('liveUidInput');
  const uid = String(input?.value ?? uiState.liveUid).trim();
  uiState.liveUid = uid;
  if (!uid) { uiState.liveError = '请输入观众 uid'; render(); return; }
  uiState.liveBusy = true;
  uiState.liveError = '';
  render();
  try {
    const out = await source.ask(uid, { window: store.getState().filter.window, edition: store.getState().filter.edition });
    uiState.liveBusy = false;
    if (out.error) {
      uiState.liveError = `不可用：${out.error}（不切换数据源）`;
      render();
      return;
    }
    rebuildMaps();
    const res = store.adoptRecord(out.record);
    if (!res.ok) {
      uiState.liveError = `返回记录不符合契约：${(res.issues || [res.reason]).join(', ')}`;
      render();
      return;
    }
    showToast(`已装入请求 ${out.record.requestId}`);
  } catch (err) {
    uiState.liveBusy = false;
    uiState.liveError = `请求失败：${err.message || 'request-failed'}（不切换数据源）`;
    render();
  }
}

async function actionDiffProfile(uid) {
  if (!uid) return;
  const comp = currentComparison(store.getState());
  const row = (comp?.users || []).find((u) => u.uid === uid);
  if (row?.requestId && (snapshot.requests || []).some((r) => r.requestId === row.requestId)) {
    const res = await store.bindRequest(row.requestId);
    if (res.stale) return;
    if (!res.ok) { showToast('对应请求不可用，保留筛选并清空详情'); }
  } else {
    await store.applyFilter({ uid });
  }
  store.navigate('profile');
}

function onClick(e) {
  const el = e.target.closest('[data-action]');
  const ds = el?.dataset || {};
  const action = ds.action;
  if (!action) return;
  switch (action) {
    case 'workspace': store.navigate(ds.workspace); break;
    case 'set-window': { const w = Number(ds.window); if (w === 70 || w === 80) store.applyFilter({ window: w }); break; }
    case 'history-back': if (store.getHistory().canBack) window.history.back(); break;
    case 'history-forward': if (store.getHistory().canForward) window.history.forward(); break;
    case 'canvas-select':
      if (ds.node) {
        store.patchSelection({ overviewNode: ds.node });
        if (e.detail >= 2) enterNode(ds.node);
      }
      break;
    case 'open-node': if (ds.node) enterNode(ds.node); break;
    case 'open-movie-rankings': if (ds.movie) store.navigate('rankings', { movieId: ds.movie }); break;
    case 'canvas-zoom-in': zoomCanvas(1.15); break;
    case 'canvas-zoom-out': zoomCanvas(1 / 1.15); break;
    case 'canvas-pan-left': panCanvas(70, 0); break;
    case 'canvas-pan-right': panCanvas(-70, 0); break;
    case 'canvas-pan-up': panCanvas(0, 70); break;
    case 'canvas-pan-down': panCanvas(0, -70); break;
    case 'canvas-fit': fitCanvas(); break;
    case 'canvas-locate': locateNode(); break;
    case 'features-tab': store.patchSelection({ featuresTab: ds.tab }); break;
    case 'lineage-node': {
      const node = (snapshot.featureLineage?.nodes || []).find((n) => n.id === ds.node);
      if (node?.featureId) store.patchSelection({ featureId: node.featureId, lineageNode: node.id });
      else store.patchSelection({ lineageNode: ds.node });
      break;
    }
    case 'select-feature': if (ds.feature) store.patchSelection({ featureId: ds.feature, lineageNode: featureById(ds.feature)?.lineageNode || null }); break;
    case 'preview-row': {
      const uid = ds.uid;
      if (!uid) break;
      const st = store.getState();
      const cur = st.context.uid;
      if (cur && userById(cur)?.unknown) { showToast('未知观众不可选择预览行'); break; }
      if (!profileCapability(st).ok) { showToast('当前请求未提供完整画像，不能查看个人预览行'); break; }
      if (cur && String(uid) === String(cur)) {
        store.navigate('profile');
      } else {
        store.patchSelection({ previewUid: uid });
      }
      break;
    }
    case 'goto-profile': store.navigate('profile'); break;
    case 'goto-feature': if (ds.feature) store.navigate('features', { featureId: ds.feature, featuresTab: 'lineage' }); break;
    case 'goto-rankings': store.navigate('rankings'); break;
    case 'goto-rankings-from-monitor': store.navigate('rankings'); break;
    case 'select-movie': if (ds.movie) store.patchSelection({ movieId: ds.movie }); break;
    case 'expand-list': {
      const key = ds.list;
      const cur = Boolean(store.getState().selection.expandedLists?.[key]);
      store.patchSelection({ expandedLists: { ...(store.getState().selection.expandedLists || {}), [key]: !cur } });
      break;
    }
    case 'lab-tab': store.patchSelection({ labTab: ds.tab }); break;
    case 'select-strategy': actionSelectStrategy(ds.strategy); break;
    case 'goto-record': {
      if (!ds.record) break;
      const s = store.getState();
      if (s.selection.labTab === 'records') store.patchSelection({ recordId: ds.record, strategyId: (snapshot.experimentRecords || []).find((r) => r.id === ds.record)?.strategyId || s.selection.strategyId });
      else store.patchSelection({ labTab: 'records', recordId: ds.record, strategyId: (snapshot.experimentRecords || []).find((r) => r.id === ds.record)?.strategyId || s.selection.strategyId });
      break;
    }
    case 'select-record': {
      if (!ds.record) break;
      const rec = (snapshot.experimentRecords || []).find((r) => r.id === ds.record);
      store.patchSelection({ recordId: ds.record, strategyId: rec?.strategyId || store.getState().selection.strategyId });
      break;
    }
    case 'select-diff-user': if (ds.uid) store.patchSelection({ diffUid: ds.uid }); break;
    case 'diff-profile': actionDiffProfile(ds.uid); break;
    case 'open-request': actionOpenRequest(ds.request, ds.target); break;
    case 'monitor-tab': store.patchSelection({ monitorTab: ds.tab }); break;
    case 'select-monitor-request': if (ds.request) store.bindRequest(ds.request); break;
    case 'load-live-request': actionLoadLiveRequest(); break;
    default: break;
  }
}

function onChange(e) {
  const t = e.target;
  if (!t) return;
  if (t.id === 'userSelect') {
    store.applyFilter({ uid: t.value });
  } else if (t.id === 'editionSelect') {
    store.applyFilter({ edition: t.value });
  } else if (t.id === 'profileUser') {
    store.applyFilter({ uid: t.value });
  } else if (t.id === 'rangeStart' || t.id === 'rangeEnd') {
    const start = document.getElementById('rangeStart')?.value || null;
    const end = document.getElementById('rangeEnd')?.value || null;
    if (start && end) {
      const lo = start <= end ? start : end;
      const hi = start <= end ? end : start;
      store.setProfileRange(lo, hi);
    }
  } else if (t.id === 'baselineSelect') {
    store.patchSelection({ baselineStrategyId: t.value });
  } else if (t.id === 'versionBaseline') {
    store.setCompare({ baseline: t.value });
  } else if (t.id === 'versionCandidate') {
    store.setCompare({ candidate: t.value });
  }
}

function onInput(e) {
  const t = e.target;
  if (t?.id === 'liveUidInput') uiState.liveUid = t.value;
}

function onWheel(e) {
  const vp = e.target.closest?.('#canvasViewport');
  if (!vp) return;
  e.preventDefault();
  zoomCanvas(e.deltaY < 0 ? 1.12 : 1 / 1.12);
}

function onPointerDown(e) {
  const vp = e.target.closest?.('#canvasViewport');
  if (!vp) return;
  if (e.target.closest('button')) return;
  dragState = { startX: e.clientX, startY: e.clientY, x: canvasView.x, y: canvasView.y, vp };
  vp.classList.add('is-dragging');
  if (vp.setPointerCapture) { try { vp.setPointerCapture(e.pointerId); } catch (err) { /* ignore */ } }
}

function onPointerMove(e) {
  if (!dragState) return;
  canvasView.x = dragState.x + (e.clientX - dragState.startX);
  canvasView.y = dragState.y + (e.clientY - dragState.startY);
  applyCanvasTransform();
}

function onPointerUp() {
  if (!dragState) return;
  dragState.vp.classList.remove('is-dragging');
  dragState = null;
}

function onKeydown(e) {
  if (e.key === 'Enter' || e.key === ' ') {
    const nodeEl = e.target.closest?.('[data-node]');
    if (nodeEl && !e.target.closest('[data-action]') && e.target.closest('#canvasWorld')) { enterNode(nodeEl.dataset.node); }
  }
}

/* ---------- boot + history ---------- */
function setupHistory() {
  try { window.history.replaceState({ mvIndex: 0 }, '', window.location.pathname); } catch (err) { /* ignore */ }
  lastPushedIndex = 0;
  let handlingPopstate = false;
  store.subscribe(() => {
    const idx = store.getHistory().index;
    if (!handlingPopstate) {
      if (idx > lastPushedIndex) {
        for (let i = lastPushedIndex + 1; i <= idx; i += 1) {
          try { window.history.pushState({ mvIndex: i }, '', window.location.pathname); } catch (err) { /* ignore */ }
        }
      }
      lastPushedIndex = idx;
    }
    render();
  });
  window.addEventListener('popstate', (ev) => {
    const target = ev.state && Number.isInteger(ev.state.mvIndex) ? ev.state.mvIndex : 0;
    let guard = 0;
    handlingPopstate = true;
    try {
      while (store.getHistory().index > target && guard++ < 20) store.back();
      while (store.getHistory().index < target && guard++ < 20) store.forward();
    } finally {
      handlingPopstate = false;
    }
    lastPushedIndex = store.getHistory().index;
    if (lastPushedIndex !== target) {
      try { window.history.replaceState({ mvIndex: lastPushedIndex }, '', window.location.pathname); } catch (err) { /* ignore */ }
    }
  });
}

async function boot() {
  els.main.innerHTML = '<div class="loading-screen">载入中…</div>';
  try {
    source = await createDataSource();
    snapshot = source.snapshot;
    rebuildMaps();
    store = createObserverStore(snapshot, {
      loadRequest: (selector) => source.loadRequest(selector),
      viewerUid: source.info?.viewerUid ?? null,
    });
    setupHistory();
    window.__movielab = {
      getState: () => store.getState(),
      getHistory: () => store.getHistory(),
      getStats: () => store.getStats(),
      store,
      source: { mode: source.mode, synthetic: source.synthetic },
    };
    // Both live and archive read the server-side read-only projection; the
    // initial record (if any) is already bound by contextDefaults. Never ask here.
    render();
  } catch (err) {
    els.main.innerHTML = `<div class="error-screen"><div class="error-card"><h1>页面载入失败</h1><div>${esc(err.message || '请通过 python3 frontend/serve.py 启动本地页面')}</div></div></div>`;
  }
}

document.addEventListener('click', onClick);
document.addEventListener('change', onChange);
document.addEventListener('input', onInput);
document.addEventListener('wheel', onWheel, { passive: false });
document.addEventListener('pointerdown', onPointerDown);
document.addEventListener('pointermove', onPointerMove);
document.addEventListener('pointerup', onPointerUp);
document.addEventListener('pointercancel', onPointerUp);
document.addEventListener('keydown', onKeydown);
window.addEventListener('resize', () => {
  if (store?.getState().workspace === 'overview') applyCanvasTransform();
  if (store?.getState().workspace === 'rankings') requestAnimationFrame(drawRankLines);
});
boot();
