import { findMatchingRequest, normalizeEngineResponse, validateRecord } from './contract.js';

function wait(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

function testDelay(selector, recordId) {
  const delays = globalThis.__movielabTestDelays;
  if (!delays || typeof delays !== 'object') return 0;
  const key = selector.requestId || recordId || `${selector.uid}|${selector.window}|${selector.edition}`;
  const ms = Number(delays[key] ?? 0);
  return Number.isFinite(ms) && ms > 0 ? ms : 0;
}

const KNOWN_MODES = ['synthetic', 'snapshot', 'live', 'archive'];

async function readInfo(doFetch) {
  let res;
  try {
    res = await doFetch('/api/info', { headers: { Accept: 'application/json' } });
  } catch (err) {
    throw new Error('本地服务不可用（/api/info 网络错误）；不会加载合成示例。');
  }
  if (!res || !res.ok) {
    throw new Error(`本地服务不可用（/api/info HTTP ${res?.status ?? '错误'}）；不会加载合成示例。`);
  }
  let info;
  try {
    info = await res.json();
  } catch (err) {
    throw new Error('本地服务 /api/info 返回无法解析的 JSON；不会加载合成示例。');
  }
  if (!info || typeof info !== 'object' || Array.isArray(info)) {
    throw new Error('本地服务 /api/info 返回格式错误；不会加载合成示例。');
  }
  const mode = info.mode;
  if (!KNOWN_MODES.includes(mode)) {
    throw new Error(`本地服务模式缺失或未知（${mode === undefined ? '缺失' : String(mode)}）；不会加载合成示例。`);
  }
  return info;
}

async function readJson(doFetch, url, label) {
  let res;
  try {
    res = await doFetch(url, { headers: { Accept: 'application/json' } });
  } catch (err) {
    throw new Error(`${label}加载失败（网络错误）；不会回退到合成示例。`);
  }
  if (!res || !res.ok) {
    throw new Error(`${label}加载失败（HTTP ${res?.status ?? '错误'}）；不会回退到合成示例。`);
  }
  let data;
  try {
    data = await res.json();
  } catch (err) {
    throw new Error(`${label}不是有效的 JSON；不会回退到合成示例。`);
  }
  if (!data || typeof data !== 'object' || Array.isArray(data)) {
    throw new Error(`${label}格式错误；不会回退到合成示例。`);
  }
  if (!Array.isArray(data.requests)) {
    throw new Error(`${label}缺少 requests 列表；不会回退到合成示例。`);
  }
  return data;
}

function keepValidRequests(snapshot, warnings) {
  const kept = [];
  for (const rec of snapshot.requests || []) {
    const issues = validateRecord(rec);
    if (issues.length) warnings.push(`${rec?.requestId || '?'}: ${issues.join(', ')}`);
    else kept.push(rec);
  }
  snapshot.requests = kept;
}

function snapshotSource(snapshot, info, mode, synthetic, label, warnings) {
  async function loadRequest(selector) {
    const rec = findMatchingRequest(snapshot, selector);
    const ms = testDelay(selector, rec?.requestId);
    if (ms) await wait(ms);
    return rec;
  }
  return {
    mode,
    synthetic,
    label,
    info,
    snapshot,
    warnings,
    loadRequest,
    ask(uid, opts = {}) { return loadRequest({ uid, ...opts }); },
    describe() { return { mode, synthetic, label: snapshot.label, warnings, info }; },
  };
}

export async function createDataSource(fetchImpl) {
  const doFetch = fetchImpl || (globalThis.fetch ? globalThis.fetch.bind(globalThis) : null);
  if (!doFetch) throw new Error('当前环境不支持 fetch，请使用 frontend/serve.py 启动本地页面');
  const info = await readInfo(doFetch);
  const mode = info.mode;

  if (mode === 'synthetic') {
    const url = new URL('../fixtures/synthetic-snapshot.json', import.meta.url);
    const snapshot = await readJson(doFetch, url.href, '合成快照');
    snapshot.synthetic = true;
    const warnings = [];
    keepValidRequests(snapshot, warnings);
    const label = snapshot.label || '合成示例（非真实模型输出）';
    return snapshotSource(snapshot, info, mode, true, label, warnings);
  }

  if (mode === 'snapshot') {
    const snapshot = await readJson(doFetch, '/api/snapshot', '本机快照');
    if (typeof snapshot.synthetic !== 'boolean') snapshot.synthetic = false;
    const warnings = [];
    keepValidRequests(snapshot, warnings);
    const label = snapshot.label || '本机只读快照';
    return snapshotSource(snapshot, info, 'snapshot', Boolean(snapshot.synthetic), label, warnings);
  }

  if (mode === 'live' || mode === 'archive') {
    // Both pages read the same server-side read-only projection. The server performs
    // the single /api/ask and stores the record; neither page asks on its own for the
    // initial projection. No fallback to synthetic data.
    const snapshot = await readJson(doFetch, '/api/projection', '只读投影');
    if (snapshot.synthetic === true) {
      throw new Error('只读投影被错误标记为合成示例；已拒绝加载。');
    }
    snapshot.synthetic = false;
    const warnings = [];
    keepValidRequests(snapshot, warnings);
    const label = snapshot.label || (mode === 'archive' ? '显式存档（本机只读）' : '本机实时计算（只读）');
    const base = snapshotSource(snapshot, info, mode, false, label, warnings);
    const lastErrors = [];

    async function refreshProjection() {
      const next = await readJson(doFetch, '/api/projection', '只读投影');
      if (next.synthetic === true) throw new Error('只读投影被错误标记为合成示例；已拒绝加载。');
      next.synthetic = false;
      const nextWarnings = [];
      keepValidRequests(next, nextWarnings);
      for (const key of Object.keys(snapshot)) {
        if (!(key in next)) delete snapshot[key];
      }
      Object.assign(snapshot, next);
      warnings.splice(0, warnings.length, ...nextWarnings);
      base.label = next.label || base.label;
    }

    async function askRaw(uid, selector = {}) {
      const payload = {
        uid: /^\d+$/.test(String(uid)) ? Number(uid) : String(uid),
        window: selector.window ?? info.window,
        edition: selector.edition ?? info.edition,
      };
      let res;
      try {
        res = await doFetch('/api/ask', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
          body: JSON.stringify(payload),
        });
      } catch (err) {
        lastErrors.push('request-failed');
        return { error: 'request-failed' };
      }
      let data = null;
      try { data = await res.json(); } catch (err) { data = { error: 'request-failed' }; }
      if (!res.ok && !data?.error) data = { error: 'request-failed' };
      if (data?.error) {
        lastErrors.push(String(data.error));
        return { error: String(data.error) };
      }
      const normalized = normalizeEngineResponse(data, { uid: String(uid) });
      if (normalized.error) {
        lastErrors.push(normalized.error);
        return normalized;
      }
      const rid = normalized.record.requestId;
      try {
        await refreshProjection();
      } catch (err) {
        lastErrors.push('projection-refresh-failed');
        return { error: 'projection-refresh-failed' };
      }
      const rec = snapshot.requests.find((r) => r.requestId === rid) || null;
      if (!rec) {
        lastErrors.push('invalid-response');
        return { error: 'invalid-response' };
      }
      return { record: rec };
    }

    return {
      ...base,
      async loadRequest(selector) {
        // Read only from the shared projection; never trigger an engine ask here.
        const rec = findMatchingRequest(snapshot, selector);
        const ms = testDelay(selector, rec?.requestId);
        if (ms) await wait(ms);
        return rec;
      },
      ask(uid, opts = {}) { return askRaw(uid, opts); },
      refreshProjection,
      lastErrors,
      describe() {
        return { mode, synthetic: false, label: base.label, warnings, info };
      },
    };
  }

  throw new Error(`未知服务模式：${mode}`);
}
