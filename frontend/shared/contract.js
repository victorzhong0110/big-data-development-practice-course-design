import { WINDOWS } from './constants.js';

export const SOURCE_EDITIONS = Object.freeze({ live: 'ml32-display-1', rebuild: 'ml32-mac-rebuild-1' });
export const ALL_SOURCES = Object.freeze(['live', 'rebuild', 'archive']);

export function routeEntries(routes) {
  // routes are selector execution paths, never movie ranks, pool sizes or stage timings.
  if (!routes) return [];
  if (Array.isArray(routes)) {
    return routes.map((item) => Array.isArray(item) ? [String(item[0]), String(item[1])] : ['route', String(item)]);
  }
  if (typeof routes === 'object') return Object.entries(routes).map(([k, v]) => [String(k), String(v)]);
  return [];
}

export function validateRecord(rec) {
  const issues = [];
  if (!rec || typeof rec !== 'object') return ['record missing'];
  if (typeof rec.requestId !== 'string' || !rec.requestId.trim()) issues.push('requestId');
  if (typeof rec.uid !== 'string' || !rec.uid) issues.push('uid');
  if (!WINDOWS.includes(rec.window)) issues.push('window');
  if (!ALL_SOURCES.includes(rec.source)) issues.push('source');
  if (rec.source === 'live' && rec.edition !== SOURCE_EDITIONS.live) issues.push('live edition');
  if (rec.source === 'rebuild' && rec.edition !== SOURCE_EDITIONS.rebuild) issues.push('rebuild edition');
  for (const key of ['a', 'b', 'c']) {
    if (!Array.isArray(rec[key])) { issues.push(`${key} list`); continue; }
    if (new Set(rec[key]).size !== rec[key].length) issues.push(`duplicate in ${key}`);
  }
  if (Array.isArray(rec.a) && Array.isArray(rec.b) && Array.isArray(rec.c)) {
    const allowed = new Set([...rec.a, ...rec.b]);
    if (rec.c.some((id) => !allowed.has(id))) issues.push('c outside a/b');
  }
  if (rec.source === 'archive') {
    if (rec.window !== 80 || rec.execution !== 'cached') issues.push('archive window/execution');
    for (const key of ['a', 'b', 'c']) if (Array.isArray(rec[key]) && rec[key].length > 10) issues.push(`archive ${key} length`);
    if (rec.profileAvailable || rec.trialAvailable) issues.push('archive profile/trial');
  } else {
    if (Array.isArray(rec.a) && rec.a.length > 100) issues.push('a length');
    if (Array.isArray(rec.b) && rec.b.length > 100) issues.push('b length');
    if (Array.isArray(rec.c) && rec.c.length > 10) issues.push('c length');
  }
  return issues;
}

export function isUnknownUid(snapshot, uid) {
  if (!uid) return false;
  const user = (snapshot.users || []).find((u) => u.uid === uid);
  return Boolean(user && user.unknown);
}

// All matching records, deterministic order. A requestId must identify one record.
export function findMatchingRequests(snapshot, filter = {}) {
  const list = (snapshot.requests || []).filter((r) => {
    if (!r || typeof r !== 'object') return false;
    if (filter.requestId && r.requestId !== filter.requestId) return false;
    if (filter.uid && r.uid !== filter.uid) return false;
    if (filter.window != null && r.window !== filter.window) return false;
    if (filter.edition && r.edition !== filter.edition) return false;
    if (filter.source && r.source !== filter.source) return false;
    return true;
  });
  list.sort((x, y) => String(x.requestId).localeCompare(String(y.requestId)));
  return list;
}

// Bind only when the selector identifies exactly one record. No first-row fallback:
// multiple requests for the same uid/window/edition without an explicit requestId
// are ambiguous, and a contradictory requestId/uid/window/edition yields no match.
export function findMatchingRequest(snapshot, filter = {}) {
  const list = findMatchingRequests(snapshot, filter);
  return list.length === 1 ? list[0] : null;
}

export function viewerIdForSnapshot(snapshot, info = null) {
  const raw = snapshot?.viewer ?? info?.viewerUid;
  if (raw !== undefined && raw !== null && String(raw).trim() !== '') return String(raw).trim();
  const defaults = snapshot?.contextDefaults;
  if (defaults && typeof defaults === 'object' && defaults.uid !== undefined && defaults.uid !== null && String(defaults.uid).trim() !== '') {
    return String(defaults.uid).trim();
  }
  return null;
}

// Initial binding must never adopt another viewer's uid/request. Later explicit
// observer filter changes are separate user actions and are checked by the store.
export function initialBindingConflict(snapshot, selector = {}, viewerUid = null) {
  const viewer = viewerUid !== undefined && viewerUid !== null && String(viewerUid).trim() !== ''
    ? String(viewerUid).trim()
    : viewerIdForSnapshot(snapshot);
  if (!viewer) return null;
  const selectedUid = selector && selector.uid !== undefined && selector.uid !== null ? String(selector.uid).trim() : '';
  if (selectedUid && selectedUid !== viewer) {
    return { viewer, reason: 'selector-uid', uid: selectedUid };
  }
  if (selector && selector.requestId) {
    const rec = (snapshot?.requests || []).find((r) => r && r.requestId === selector.requestId);
    if (rec && String(rec.uid).trim() !== viewer) {
      return { viewer, reason: 'request-uid', uid: String(rec.uid).trim(), requestId: rec.requestId };
    }
  }
  const matches = findMatchingRequests(snapshot, selector || {});
  const foreign = matches.find((r) => String(r.uid).trim() !== viewer);
  if (foreign) {
    return { viewer, reason: 'matched-uid', uid: String(foreign.uid).trim(), requestId: foreign.requestId };
  }
  return null;
}

export function contextFromRecord(rec) {
  return {
    uid: rec.uid,
    requestId: rec.requestId,
    window: rec.window,
    edition: rec.edition,
    source: rec.source,
    execution: rec.execution,
  };
}

export function noMatchContext(filter, reason) {
  return {
    uid: filter.uid ?? null,
    requestId: null,
    window: filter.window ?? null,
    edition: filter.edition ?? null,
    source: null,
    execution: null,
    noMatch: true,
    reason,
  };
}

export function stableLocalRequestId(rec) {
  return `local:${rec.source}:${rec.window}:${rec.edition}:${rec.uid}`;
}

// Convert one /api/ask response into one normalized read-only record.
// Missing engine fields stay null/empty; nothing is inferred or filled from defaults.
export function normalizeEngineResponse(payload, request) {
  if (!payload || typeof payload !== 'object') return { error: 'request-failed' };
  if (payload.error) return { error: String(payload.error) };
  const source = payload.source;
  const edition = payload.edition;
  const window = payload.window;
  const rawUid = payload.uid ?? request.uid;
  if (rawUid === undefined || rawUid === null || rawUid === '') return { error: 'invalid-request' };
  const uid = String(rawUid);
  const rec = {
    requestId: payload.requestId || stableLocalRequestId({ source, edition, window, uid }),
    requestIdOrigin: payload.requestIdOrigin === 'local' || !payload.requestId ? 'local' : 'engine',
    uid,
    window,
    edition,
    source,
    execution: payload.execution,
    historyCount: Number.isInteger(payload.historyCount) ? payload.historyCount : null,
    hiddenCount: Number.isInteger(payload.hiddenCount) ? payload.hiddenCount : 0,
    blockedInfoAvailable: typeof payload.blockedInfoAvailable === 'boolean' ? payload.blockedInfoAvailable : null,
    profileAvailable: typeof payload.profileAvailable === 'boolean' ? payload.profileAvailable : source !== 'archive',
    trialAvailable: typeof payload.trialAvailable === 'boolean' ? payload.trialAvailable : false,
    routes: routeEntries(payload.routes),
    a: Array.isArray(payload.a) ? payload.a.map(String) : [],
    b: Array.isArray(payload.b) ? payload.b.map(String) : [],
    c: Array.isArray(payload.c) ? payload.c.map(String) : [],
    candidates: payload.candidates ?? null,
    timing: payload.timing ?? null,
    evidence: payload.evidence && typeof payload.evidence === 'object' ? payload.evidence : {},
  };
  const issues = validateRecord(rec);
  if (issues.length) return { error: 'invalid-response', issues };
  return { record: rec };
}
