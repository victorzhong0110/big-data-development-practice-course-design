// Shared display policy, mirroring stability/display_policy.py without importing browser code.
export const POLICY_LIMITS = Object.freeze({ smallMax: 20, midMax: 50, prefixSmall: 10, prefixMid: 6, prefixLarge: 7, displaySize: 10 });

export function prefixSize(historyCount) {
  if (!Number.isInteger(historyCount) || historyCount < 0) return null;
  if (historyCount <= POLICY_LIMITS.smallMax) return POLICY_LIMITS.prefixSmall;
  if (historyCount <= POLICY_LIMITS.midMax) return POLICY_LIMITS.prefixMid;
  return POLICY_LIMITS.prefixLarge;
}

export function composeC(fixed, learned, historyCount) {
  const prefix = prefixSize(historyCount);
  if (prefix === null || !Array.isArray(fixed) || !Array.isArray(learned)) return null;
  const front = learned.slice(0, prefix);
  const chosen = new Set(front);
  return [...front, ...fixed.filter((id) => !chosen.has(id))].slice(0, POLICY_LIMITS.displaySize);
}

export function policyText(historyCount) {
  const prefix = prefixSize(historyCount);
  if (prefix === null) return '缺少原始历史计数，无法说明 C 的保留前缀。';
  const band = historyCount <= 20 ? '历史 ≤ 20' : historyCount <= 50 ? '历史 21–50' : '历史 > 50';
  return `${band}（${historyCount} 条）：先保留 B 学习精排前 ${prefix} 名，再由 A 固定融合按 movieId 去重补足至 10。`;
}

// C's source is only derived when the policy inputs are actually present.
export function cSourceForMovie(movieId, request) {
  if (!request) return { source: 'unavailable', reason: '当前上下文没有匹配请求' };
  if (!Array.isArray(request.c) || !request.c.includes(movieId)) {
    return { source: 'not-in-c', reason: '该电影未进入 C 榜' };
  }
  if (!Number.isInteger(request.historyCount) || request.historyCount < 0) {
    return { source: 'unavailable', reason: '缺少原始历史计数，不反推 C 的来源' };
  }
  if (request.source === 'archive') {
    return { source: 'unavailable', reason: '存档缺少完整历史，不反推 C 的来源' };
  }
  if (!Number.isInteger(request.hiddenCount) || request.hiddenCount < 0) {
    return { source: 'unavailable', reason: '缺少屏蔽计数，不反推 C 的来源' };
  }
  if (request.hiddenCount > 0) {
    // A hidden request only exposes post-block lists. Never infer C's source from
    // those ranks: require explicit pre-block evidence, which this contract does
    // not carry, regardless of whether blockedInfoAvailable is true/false/missing.
    return { source: 'unavailable', reason: '发生屏蔽且缺少屏蔽前名次证据，不反推 C 的来源' };
  }
  const prefix = prefixSize(request.historyCount);
  const front = (request.b || []).slice(0, prefix);
  if (front.includes(movieId)) {
    return { source: 'B', prefix, reason: `B 学习精排前 ${prefix} 名（历史 ${request.historyCount} 条）` };
  }
  if ((request.a || []).includes(movieId)) {
    return { source: 'A', prefix, reason: 'A 固定融合去重补位' };
  }
  return { source: 'unavailable', reason: '不在可解释的 A/B 范围' };
}
