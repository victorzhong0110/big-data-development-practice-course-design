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

export async function createDataSource(fetchImpl) {
  const doFetch = fetchImpl || (globalThis.fetch ? globalThis.fetch.bind(globalThis) : null);
  if (!doFetch) throw new Error('当前环境不支持 fetch，请使用 frontend/serve.py 启动本地页面');
  let info = null;
  try {
    const res = await doFetch('/api/info', { headers: { Accept: 'application/json' } });
    if (res.ok) info = await res.json();
  } catch (err) {
    info = null;
  }
  const mode = info?.mode || 'synthetic';

  if (mode === 'synthetic') {
    const url = new URL('../fixtures/synthetic-snapshot.json', import.meta.url);
    const res = await doFetch(url.href, { headers: { Accept: 'application/json' } });
    if (!res.ok) throw new Error(`合成快照加载失败（HTTP ${res.status}）`);
    const snapshot = await res.json();
    snapshot.synthetic = true;
    const warnings = [];
    for (const rec of snapshot.requests || []) {
      const issues = validateRecord(rec);
      if (issues.length) warnings.push(`${rec.requestId || '?'}: ${issues.join(', ')}`);
    }
    async function loadRequest(selector) {
      const rec = findMatchingRequest(snapshot, selector);
      const ms = testDelay(selector, rec?.requestId);
      if (ms) await wait(ms);
      return rec;
    }
    return {
      mode,
      synthetic: true,
      label: snapshot.label || '合成示例（非真实模型输出）',
      info,
      snapshot,
      warnings,
      loadRequest,
      ask(uid, opts = {}) { return loadRequest({ uid, ...opts }); },
      describe() { return { mode, synthetic: true, label: snapshot.label, warnings, info }; },
    };
  }

  if (mode === 'snapshot') {
    const res = await doFetch('/api/snapshot', { headers: { Accept: 'application/json' } });
    if (!res.ok) throw new Error(`本机快照加载失败（HTTP ${res.status}）`);
    const snapshot = await res.json();
    if (typeof snapshot.synthetic !== 'boolean') snapshot.synthetic = false;
    const warnings = [];
    const kept = [];
    for (const rec of snapshot.requests || []) {
      const issues = validateRecord(rec);
      if (issues.length) warnings.push(`${rec.requestId || '?'}: ${issues.join(', ')}`);
      else kept.push(rec);
    }
    snapshot.requests = kept;
    async function loadRequest(selector) {
      const rec = findMatchingRequest(snapshot, selector);
      const ms = testDelay(selector, rec?.requestId);
      if (ms) await wait(ms);
      return rec;
    }
    return {
      mode: 'snapshot',
      synthetic: Boolean(snapshot.synthetic),
      label: snapshot.label || '本机只读快照',
      info,
      snapshot,
      warnings,
      loadRequest,
      ask(uid, opts = {}) { return loadRequest({ uid, ...opts }); },
      describe() { return { mode: 'snapshot', synthetic: Boolean(snapshot.synthetic), label: snapshot.label, warnings, info }; },
    };
  }

  if (mode === 'live' || mode === 'archive') {
    // Real local engine through frontend/serve.py. No fallback to synthetic data.
    const snapshot = {
      schema: 1,
      synthetic: false,
      label: mode === 'archive' ? '显式存档（本机只读）' : '本机实时计算（只读）',
      viewer: info.viewerUid != null ? String(info.viewerUid) : null,
      users: [],
      movies: [],
      themes: [],
      explore: { tasteTitle: '换换口味', movieIds: [] },
      requests: [],
      monitoring: null,
      features: [],
      featureLineage: null,
      strategies: [],
      experimentRecords: [],
      versions: { currentEdition: info.edition, items: [], comparisons: [] },
      editions: [info.edition],
      windows: [info.window],
      contextDefaults: info.viewerUid != null ? { uid: String(info.viewerUid), requestId: null, window: info.window, edition: info.edition } : null,
      limits: info.limits || {},
      dataMode: mode,
      info,
    };
    const cache = new Map();
    const lastErrors = [];

    function mergeMovies(map) {
      if (!map || typeof map !== 'object') return;
      for (const [mid, meta] of Object.entries(map)) {
        const id = String(mid);
        if (!snapshot.movies.some((m) => m.movieId === id)) {
          snapshot.movies.push({
            movieId: id,
            title: meta?.title || `影片 ${id}`,
            titleEn: meta?.titleEn || '',
            year: Number.isInteger(meta?.year) ? meta.year : null,
            genres: Array.isArray(meta?.genres) ? meta.genres : [],
            durationMin: null,
            synopsis: '',
            director: '',
            cast: [],
            stills: [],
            art: null,
            heroArt: null,
            detailArt: null,
            featured: false,
          });
        }
      }
    }

    async function askRaw(uid, selector = {}) {
      const payload = {
        uid: /^\d+$/.test(String(uid)) ? Number(uid) : String(uid),
        window: selector.window ?? info.window,
        edition: selector.edition ?? info.edition,
      };
      const res = await doFetch('/api/ask', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
        body: JSON.stringify(payload),
      });
      let data = null;
      try { data = await res.json(); } catch (err) { data = { error: 'request-failed' }; }
      if (!res.ok && !data?.error) data = { error: 'request-failed' };
      if (data?.error) {
        lastErrors.push(String(data.error));
        return { error: String(data.error) };
      }
      mergeMovies(data.movies);
      const normalized = normalizeEngineResponse(data, { uid: String(uid) });
      if (normalized.error) {
        lastErrors.push(normalized.error);
        return normalized;
      }
      const rec = normalized.record;
      if (!snapshot.requests.some((r) => r.requestId === rec.requestId)) snapshot.requests.push(rec);
      if (!snapshot.users.some((u) => u.uid === rec.uid)) {
        snapshot.users.push({ uid: rec.uid, name: `观众 ${rec.uid}`, historyCount: rec.historyCount, ratings: [] });
        if (!snapshot.contextDefaults) {
          snapshot.contextDefaults = { uid: rec.uid, requestId: rec.requestId, window: rec.window, edition: rec.edition };
        }
      }
      cache.set(rec.requestId, rec);
      return { record: rec };
    }

    async function loadRequest(selector) {
      let delayKey = selector.requestId;
      if (selector.requestId) {
        const rec = cache.get(selector.requestId);
        if (!rec) return null;
        const ms = testDelay(selector, rec.requestId);
        if (ms) await wait(ms);
        return rec;
      }
      const uid = selector.uid != null ? String(selector.uid) : null;
      if (!uid) return null;
      const key = `${uid}|${selector.window ?? info.window}|${selector.edition ?? info.edition}`;
      const cached = [...cache.values()].find((r) => r.uid === uid && r.window === (selector.window ?? info.window) && r.edition === (selector.edition ?? info.edition));
      if (cached) {
        const ms = testDelay(selector, cached.requestId);
        if (ms) await wait(ms);
        return cached;
      }
      const ms = testDelay(selector, key);
      if (ms) await wait(ms);
      const out = await askRaw(uid, selector);
      if (out.error) {
        if (out.error === 'unavailable-user') return null;
        throw new Error(out.error);
      }
      return out.record;
    }

    return {
      mode,
      synthetic: false,
      label: snapshot.label,
      info,
      snapshot,
      warnings: [],
      loadRequest,
      ask(uid, opts = {}) { return askRaw(uid, opts); },
      lastErrors,
      describe() {
        return { mode, synthetic: false, label: snapshot.label, warnings: [], info };
      },
    };
  }

  throw new Error(`未知服务模式：${mode}`);
}
