export function esc(value) {
  return String(value ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

export function isNum(v) { return typeof v === 'number' && Number.isFinite(v); }

export function fmtMs(v) { return isNum(v) ? `${v.toFixed(1)} ms` : '不可用'; }

export function fmtPct(v, digits = 0) {
  return isNum(v) ? `${(v * 100).toFixed(digits)}%` : '不可用';
}

export function fmtScore(v, digits = 4) { return isNum(v) ? v.toFixed(digits) : '不可用'; }

export function fmtDuration(min) {
  return Number.isInteger(min) && min > 0 ? `${min} 分钟` : '时长未知';
}

export function mediaMeta(movie) {
  if (!movie) return '';
  const parts = [String(movie.year ?? '年份未知'), (movie.genres || []).join(' / ') || '类型未知', fmtDuration(movie.durationMin)];
  return parts.join(' · ');
}

export function fmtDate(iso) {
  if (typeof iso !== 'string') return '日期未知';
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(iso);
  if (!m) return iso;
  return `${m[1]}.${m[2]}.${m[3]}`;
}

export function monthLabel(month) {
  const m = /^(\d{4})-(\d{2})$/.exec(String(month || ''));
  return m ? `${m[1]} 年 ${Number(m[2])} 月` : String(month || '');
}

export function stars(rating) {
  const n = isNum(rating) ? Math.max(0, Math.min(5, Math.round(rating))) : 0;
  return '★'.repeat(n) + '☆'.repeat(5 - n);
}

export function clamp(n, lo, hi) { return Math.max(lo, Math.min(hi, n)); }
