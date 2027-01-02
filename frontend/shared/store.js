import { WORKSPACE_IDS } from './constants.js';
import {
  findMatchingRequest,
  findMatchingRequests,
  initialBindingConflict,
  viewerIdForSnapshot,
  contextFromRecord,
  noMatchContext,
  isUnknownUid,
  validateRecord,
} from './contract.js';

const clone = (value) => JSON.parse(JSON.stringify(value));
const DEFAULT_EDITION = 'ml32-display-1';

export function createObserverStore(snapshot, options = {}) {
  const loadRequest = options.loadRequest || (async (selector) => findMatchingRequest(snapshot, selector));
  const externalViewerUid = options.viewerUid ?? null;
  const maxTrail = options.maxTrail ?? 200;
  let listeners = new Set();
  let seq = 0;
  let staleIgnores = 0;
  let trail = [];
  let trailIndex = -1;
  let state = initialState();

  function defaultWindow(value) { return value === 70 || value === 80 ? value : null; }

  function initialDefaults() {
    const d = snapshot.contextDefaults || {};
    return {
      uid: d.uid ?? null,
      window: defaultWindow(d.window),
      edition: d.edition || snapshot.versions?.currentEdition || DEFAULT_EDITION,
      requestId: typeof d.requestId === 'string' && d.requestId ? d.requestId : null,
      source: typeof d.source === 'string' && d.source ? d.source : null,
    };
  }

  function hasPreviewRow(uid) {
    return (snapshot.featureLineage?.previewRows || []).some((row) => String(row.uid) === String(uid));
  }

  function canPreview(rec) {
    if (!rec) return false;
    if (rec.source === 'archive' || rec.profileAvailable === false) return false;
    return hasPreviewRow(rec.uid);
  }

  function reasonForFilter(filter) {
    if (isUnknownUid(snapshot, filter.uid)) return 'unknown-user';
    if (findMatchingRequests(snapshot, { uid: filter.uid, window: filter.window, edition: filter.edition }).length > 1) return 'ambiguous-request';
    return 'no-request';
  }

  function resolveInitial() {
    const d = initialDefaults();
    const selector = {};
    if (d.requestId) selector.requestId = d.requestId;
    if (d.uid) selector.uid = d.uid;
    if (d.window != null) selector.window = d.window;
    if (d.edition) selector.edition = d.edition;
    if (d.source) selector.source = d.source;
    const conflict = initialBindingConflict(snapshot, selector, externalViewerUid);
    if (conflict) {
      const viewer = String(conflict.viewer ?? viewerIdForSnapshot(snapshot, { viewerUid: externalViewerUid }) ?? '');
      return {
        filter: {
          uid: viewer || d.uid,
          window: d.window ?? 80,
          edition: d.edition || snapshot.versions?.currentEdition || DEFAULT_EDITION,
        },
        first: null,
        reason: 'viewer-mismatch',
      };
    }
    const matches = findMatchingRequests(snapshot, selector);
    const first = matches.length === 1 ? matches[0] : null;
    let reason = null;
    if (!first) {
      if (d.requestId) reason = 'default-mismatch';
      else if (matches.length > 1) reason = 'ambiguous-request';
      else {
        const filter = {
          uid: d.uid,
          window: d.window ?? 80,
          edition: d.edition || snapshot.versions?.currentEdition || DEFAULT_EDITION,
        };
        reason = reasonForFilter(filter);
      }
    }
    const filter = {
      uid: d.uid ?? first?.uid ?? null,
      window: d.window ?? first?.window ?? 80,
      edition: d.edition || first?.edition || snapshot.versions?.currentEdition || DEFAULT_EDITION,
    };
    return { filter, first, reason };
  }

  function initialState() {
    const { filter, first, reason } = resolveInitial();
    const versions = snapshot.versions || {};
    const items = versions.items || [];
    const baseline = items.find((i) => i.role === 'baseline')?.edition || versions.comparisons?.[0]?.baseline || null;
    const candidate = items.find((i) => i.role === 'candidate')?.edition || versions.comparisons?.[0]?.candidate || null;
    const context = first ? contextFromRecord(first) : noMatchContext(filter, reason || 'no-request');
    return {
      workspace: 'overview',
      filter,
      context,
      bound: first,
      noMatchReason: first ? null : (reason || 'no-request'),
      loading: null,
      selection: {
        overviewNode: 'pool',
        featureId: 'f_rating_count',
        previewUid: canPreview(first) ? first.uid : null,
        movieId: first ? (first.c[0] ?? first.a[0] ?? first.b[0] ?? null) : null,
        strategyId: (snapshot.strategies || [])[0]?.id ?? null,
        recordId: null,
        labTab: 'compare',
        diffUid: null,
        monitorRequestId: first?.requestId ?? null,
        monitorTab: 'requests',
        profileRange: { start: null, end: null },
        expandedLists: {},
      },
      compare: { baseline, candidate },
      revision: 1,
    };
  }

  trail = [clone(state)];
  trailIndex = 0;

  function notify() {
    for (const fn of [...listeners]) fn(state);
  }

  function pushTrail() {
    trail = trail.slice(0, trailIndex + 1);
    trail.push(clone(state));
    if (trail.length > maxTrail) trail.shift();
    trailIndex = trail.length - 1;
  }

  function commit(mutator, { push = true } = {}) {
    mutator(state);
    state.revision += 1;
    if (push) pushTrail();
    notify();
  }

  function clearIncompatibleSelection() {
    state.selection.previewUid = null;
    state.selection.movieId = null;
    state.selection.monitorRequestId = null;
    state.selection.diffUid = null;
    state.selection.expandedLists = {};
    state.selection.recordId = null;
  }

  function applyRecord(rec) {
    const prevUid = state.filter.uid;
    state.filter = { uid: rec.uid, window: rec.window, edition: rec.edition };
    state.context = contextFromRecord(rec);
    state.bound = rec;
    state.noMatchReason = null;
    state.loading = null;
    state.selection.previewUid = canPreview(rec) ? rec.uid : null;
    state.selection.movieId = rec.c[0] ?? rec.a[0] ?? rec.b[0] ?? null;
    state.selection.monitorRequestId = rec.requestId;
    state.selection.diffUid = null;
    state.selection.expandedLists = {};
    state.selection.recordId = null;
    if (String(prevUid ?? '') !== String(rec.uid ?? '')) {
      state.selection.profileRange = { start: null, end: null };
    }
  }

  function clearRequestDetails(filter, reason) {
    state.filter = {
      uid: filter.uid ?? null,
      window: filter.window ?? null,
      edition: filter.edition ?? null,
    };
    state.context = noMatchContext(state.filter, reason);
    state.bound = null;
    state.noMatchReason = reason;
    state.loading = null;
    clearIncompatibleSelection();
  }

  const api = {
    getState() { return state; },
    getSnapshot() { return snapshot; },
    subscribe(fn) {
      listeners.add(fn);
      return () => listeners.delete(fn);
    },
    getHistory() {
      return { index: trailIndex, length: trail.length, canBack: trailIndex > 0, canForward: trailIndex < trail.length - 1 };
    },
    getStats() { return { staleIgnores, seq, trailIndex, trailLength: trail.length }; },

    navigate(workspace, selectionPatch = {}) {
      if (!WORKSPACE_IDS.includes(workspace)) throw new Error('unknown workspace');
      commit((s) => {
        s.workspace = workspace;
        if (selectionPatch && Object.keys(selectionPatch).length) {
          s.selection = { ...s.selection, ...selectionPatch };
        }
      });
    },

    patchSelection(patch, { push = true } = {}) {
      commit((s) => { s.selection = { ...s.selection, ...patch }; }, { push });
    },

    setCompare(patch, { push = true } = {}) {
      // Compare versions are deliberately separate from the global current edition.
      commit((s) => { s.compare = { ...s.compare, ...patch }; }, { push });
    },

    setProfileRange(start, end, { push = true } = {}) {
      // Local chart/table date range is separate from the global development window.
      commit((s) => {
        s.selection = { ...s.selection, profileRange: { start, end } };
      }, { push });
    },

    async applyFilter(patch) {
      const nextFilter = { ...state.filter };
      if (Object.prototype.hasOwnProperty.call(patch, 'uid')) nextFilter.uid = patch.uid;
      if (Object.prototype.hasOwnProperty.call(patch, 'window')) nextFilter.window = patch.window;
      if (Object.prototype.hasOwnProperty.call(patch, 'edition')) nextFilter.edition = patch.edition;
      const selector = { uid: nextFilter.uid, window: nextFilter.window, edition: nextFilter.edition };
      if (patch.requestId) selector.requestId = patch.requestId;
      if (patch.source) selector.source = patch.source;
      const prevUid = state.filter.uid;
      const token = ++seq;
      // Never leave the previous user's/request's details under a new filter while loading.
      clearRequestDetails(nextFilter, 'loading');
      // A local profile date range belongs to the previous viewer; reset it on viewer change.
      if (nextFilter.uid !== prevUid) state.selection.profileRange = { start: null, end: null };
      state.loading = { kind: 'filter', token };
      state.revision += 1;
      notify();
      let rec = null;
      let failure = null;
      try {
        rec = await loadRequest(selector);
      } catch (err) {
        failure = 'request-failed';
      }
      if (token !== seq) {
        staleIgnores += 1;
        return { stale: true };
      }
      if (failure) {
        clearRequestDetails(nextFilter, failure);
        state.revision += 1;
        pushTrail();
        notify();
        return { stale: false, ok: false, reason: failure };
      }
      if (!rec) {
        const reason = reasonForFilter(nextFilter);
        clearRequestDetails(nextFilter, reason);
        state.revision += 1;
        pushTrail();
        notify();
        return { stale: false, ok: false, reason };
      }
      applyRecord(rec);
      state.revision += 1;
      pushTrail();
      notify();
      return { stale: false, ok: true, record: rec };
    },

    async bindRequest(requestId) {
      const token = ++seq;
      state.loading = { kind: 'request', requestId, token };
      state.bound = null;
      state.context = { ...state.context, requestId, source: null, execution: null, pending: true };
      state.noMatchReason = null;
      clearIncompatibleSelection();
      state.selection.profileRange = { start: null, end: null };
      state.revision += 1;
      notify();
      let rec = null;
      let failure = null;
      try {
        rec = await loadRequest({ requestId });
      } catch (err) {
        failure = 'request-failed';
      }
      if (token !== seq) {
        staleIgnores += 1;
        return { stale: true };
      }
      if (failure || !rec) {
        const filter = { ...state.filter };
        clearRequestDetails(filter, failure || 'no-request');
        state.revision += 1;
        pushTrail();
        notify();
        return { stale: false, ok: false, reason: failure || 'no-request' };
      }
      applyRecord(rec);
      state.revision += 1;
      pushTrail();
      notify();
      return { stale: false, ok: true, record: rec };
    },

    // Used after the one and only /api/ask for a live request has already completed.
    adoptRecord(rec) {
      seq += 1;
      const issues = validateRecord(rec);
      if (issues.length) {
        const filter = { ...state.filter };
        clearRequestDetails(filter, 'invalid-response');
        state.revision += 1;
        pushTrail();
        notify();
        return { stale: false, ok: false, reason: 'invalid-response', issues };
      }
      applyRecord(rec);
      state.revision += 1;
      pushTrail();
      notify();
      return { stale: false, ok: true, record: rec };
    },

    back() {
      if (trailIndex <= 0) return false;
      seq += 1;
      trailIndex -= 1;
      state = clone(trail[trailIndex]);
      state.loading = null;
      state.revision += 1;
      notify();
      return true;
    },

    forward() {
      if (trailIndex >= trail.length - 1) return false;
      seq += 1;
      trailIndex += 1;
      state = clone(trail[trailIndex]);
      state.loading = null;
      state.revision += 1;
      notify();
      return true;
    },
  };
  return api;
}
