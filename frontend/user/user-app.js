import { createDataSource } from '../shared/data-source.js';
import { initialBindingConflict } from '../shared/contract.js';
import { artUrl } from '../shared/art.js';
import {
  esc, fmtDate, mediaMeta, monthLabel, stars, fmtDuration
} from '../shared/format.js';

const els = {
  app: document.getElementById('app'),
  view: document.getElementById('view'),
  dialogRoot: document.getElementById('dialogRoot'),
  toast: document.getElementById('toast'),
  badge: document.getElementById('syntheticBadge'),
  avatar: document.getElementById('avatarBtn'),
};

const state = {
  source: null,
  snapshot: null,
  synthetic: false,
  movieMap: new Map(),
  viewerId: null,
  viewerName: '',
  request: null,
  requestError: null,
  ready: false,
  page: 'home',
  lastPrimaryNav: 'home',
  detailMovieId: null,
  libraryTab: 'overview',
  playlistOpenId: null,
  diaryMonth: 'all',
  explore: { query: '', genre: '' },
  local: { want: [], watched: {}, playlists: [], seq: 1 },
  stack: [],
  ui: { moreMovie: null, modal: null, toastTimer: null },
};

function $(sel, root = document) { return root.querySelector(sel); }
function todayIso() {
  const d = new Date();
  const m = String(d.getMonth() + 1).padStart(2, '0');
  const day = String(d.getDate()).padStart(2, '0');
  return `${d.getFullYear()}-${m}-${day}`;
}

/* ---------- local viewer state, isolated in localStorage per viewer ---------- */
function storageKey(uid) { return `movielab.user.v1.${uid}`; }

function seedLocal() {
  if (!state.synthetic) return { want: [], watched: {}, playlists: [], seq: 1 };
  return {
    want: ['M006', 'M008', 'M010', 'M012', 'M013'],
    watched: {
      M002: { date: '2025-06-08', rating: 5, review: '海风把最后一个夏天吹得很慢。' },
      M003: { date: '2025-06-02', rating: 4, review: '霓虹和高架之间，节奏一直没松。' },
      M005: { date: '2025-05-21', rating: 4, review: '雾散得刚刚好。' },
      M007: { date: '2025-05-11', rating: 5, review: '凌晨两点的歌单。' },
      M009: { date: '2025-04-27', rating: 4, review: '只在那二十分钟里见面。' },
      M011: { date: '2025-04-05', rating: 3, review: '设定喜欢，末尾略急。' },
    },
    playlists: [
      { id: 'p_seed_1', name: '周末重看', movieIds: ['M001', 'M002', 'M005'] },
      { id: 'p_seed_2', name: '海边与夏天', movieIds: ['M002', 'M006', 'M015'] },
      { id: 'p_seed_3', name: '夜班电台', movieIds: ['M003', 'M007', 'M014'] },
      { id: 'p_seed_4', name: '待补片单', movieIds: [] },
    ],
    seq: 5,
  };
}

function knownMovie(id) { return state.movieMap.has(String(id)); }
function rebuildMovieMap() {
  state.movieMap = new Map((state.snapshot?.movies || []).map((m) => [String(m.movieId), m]));
}
function idList(value) {
  if (!Array.isArray(value)) return [];
  return [...new Set(value.map((x) => String(x)).filter((x) => x.trim()))];
}

function sanitizeLocal(raw) {
  const base = state.synthetic ? seedLocal() : { want: [], watched: {}, playlists: [], seq: 1 };
  if (!raw || typeof raw !== 'object') return base;
  const out = { want: [], watched: {}, playlists: [], seq: Number.isInteger(raw.seq) ? raw.seq : 1 };
  // Keep valid local records by movieId even when the current catalogue/source
  // does not provide that movie yet. Missing metadata renders as an honest
  // placeholder instead of permanently deleting the user's local state.
  if (Array.isArray(raw.want)) out.want = idList(raw.want);
  if (raw.watched && typeof raw.watched === 'object') {
    for (const [mid, rec] of Object.entries(raw.watched)) {
      const key = String(mid);
      if (!key || !rec || typeof rec !== 'object') continue;
      if (typeof rec.date !== 'string' || !/^\d{4}-\d{2}-\d{2}$/.test(rec.date)) continue;
      const rating = Math.round(Number(rec.rating));
      if (!Number.isInteger(rating) || rating < 1 || rating > 5) continue;
      out.watched[key] = { date: rec.date, rating, review: typeof rec.review === 'string' ? rec.review.slice(0, 200) : '' };
    }
  }
  if (Array.isArray(raw.playlists)) {
    for (const pl of raw.playlists) {
      if (!pl || typeof pl !== 'object') continue;
      const id = String(pl.id || '');
      const name = typeof pl.name === 'string' ? pl.name.trim().slice(0, 40) : '';
      if (!id || !name) continue;
      if (out.playlists.some((p) => p.id === id)) continue;
      out.playlists.push({ id, name, movieIds: idList(pl.movieIds) });
    }
  }
  return out;
}

function loadLocal(uid) {
  try {
    const raw = localStorage.getItem(storageKey(uid));
    if (!raw) return seedLocal();
    return sanitizeLocal(JSON.parse(raw));
  } catch (err) {
    return state.synthetic ? seedLocal() : { want: [], watched: {}, playlists: [], seq: 1 };
  }
}

function canPersistLocal() {
  if (!state.ready) return false;
  if (!state.snapshot || !Array.isArray(state.snapshot.movies)) return false;
  const uid = state.viewerId == null ? '' : String(state.viewerId).trim();
  if (!uid || uid === 'null' || uid === 'undefined') return false;
  const declared = state.snapshot.viewer ?? state.source?.info?.viewerUid ?? null;
  if (declared !== null && declared !== undefined && String(declared).trim() && String(declared).trim() !== uid) return false;
  if (state.request && String(state.request.uid) !== uid) return false;
  return true;
}

function saveLocal() {
  if (!canPersistLocal()) return false;
  try {
    localStorage.setItem(storageKey(state.viewerId), JSON.stringify(state.local));
    return true;
  } catch (err) { return false; /* local persistence unavailable: keep in-memory state */ }
}

const isWanted = (id) => state.local.want.includes(String(id));
const isWatched = (id) => Object.prototype.hasOwnProperty.call(state.local.watched, String(id));

function toggleWant(id) {
  if (!state.ready) return;
  const key = String(id);
  const idx = state.local.want.indexOf(key);
  if (idx >= 0) {
    state.local.want.splice(idx, 1);
    showToast('已取消想看');
  } else {
    state.local.want.unshift(key);
    showToast('已加入想看');
  }
  saveLocal();
}

function removeWant(id) {
  if (!state.ready) return;
  const idx = state.local.want.indexOf(String(id));
  if (idx >= 0) { state.local.want.splice(idx, 1); saveLocal(); showToast('已取消想看'); }
}

/* ---------- helpers ---------- */
function movieById(id) {
  const key = String(id);
  if (state.movieMap.has(key)) return state.movieMap.get(key);
  return {
    movieId: key, title: `片名不可用（#${key}）`, titleEn: '', year: null, genres: [],
    durationMin: null, synopsis: '', director: '', cast: [], stills: [], art: null, heroArt: null, detailArt: null,
  };
}

function artFor(kind) {
  if (!state.synthetic || !kind) return null;
  return artUrl(kind);
}

function safeAssetUrl(url) {
  if (typeof url !== 'string') return null;
  if (!url.startsWith('/api/asset/')) return null;
  if (/["'<>\s]/.test(url)) return null;
  return url;
}

function localAssetFor(movie, slot) {
  if (state.synthetic || !movie || !movie.assetUrls || typeof movie.assetUrls !== 'object') return null;
  const urls = movie.assetUrls;
  if (slot === 'theme') return safeAssetUrl(urls.theme) || safeAssetUrl(urls.hero);
  return safeAssetUrl(urls[slot]);
}

function mediaHtml(movie, kind, { alt = '', missingLabel = '暂无图片', showTitle = true, slot = 'card' } = {}) {
  if (state.synthetic) {
    const url = artFor(kind);
    if (url) {
      const label = alt ? (String(alt).startsWith('合成示例') ? alt : `合成示例图：${alt}`) : `合成示例图：${movie?.title || ''}`;
      return `<div class="media-box"><img src="${url}" alt="${esc(label)}" data-art="synthetic"></div>`;
    }
  } else {
    const url = localAssetFor(movie, slot);
    if (url) {
      const label = alt || movie?.title || '本地素材';
      return `<div class="media-box"><img src="${esc(url)}" alt="${esc(label)}" data-art="local" data-movie="${esc(movie?.movieId || '')}" data-slot="${esc(slot)}"></div>`;
    }
  }
  const title = showTitle && movie?.title ? `<span class="ph-title">${esc(movie.title)}</span>` : '';
  return `<div class="media-placeholder">${title}<span>${esc(missingLabel)}</span></div>`;
}

function stillHtml(movie, index) {
  if (state.synthetic) {
    const kind = (movie.stills || [])[index];
    if (kind) return mediaHtml(movie, kind, { alt: `合成示例剧照：${movie.title}` });
  } else if (movie?.assetUrls && Array.isArray(movie.assetUrls.stills)) {
    const url = safeAssetUrl(movie.assetUrls.stills[index]);
    if (url) {
      return `<div class="media-box"><img src="${esc(url)}" alt="${esc(movie.title)} 剧照 ${index + 1}" data-art="local" data-movie="${esc(movie.movieId)}" data-slot="still"></div>`;
    }
  }
  return '<div class="media-placeholder"><span>剧照暂无</span></div>';
}

function showToast(message) {
  if (!els.toast) return;
  els.toast.textContent = message;
  els.toast.classList.add('is-show');
  clearTimeout(state.ui.toastTimer);
  state.ui.toastTimer = setTimeout(() => els.toast.classList.remove('is-show'), 2200);
}

function currentPrimary() {
  if (state.page === 'library') return 'library';
  if (state.page === 'explore') return 'explore';
  if (state.page === 'home') return 'home';
  return state.lastPrimaryNav || 'home';
}

function navigate(to, { push = true } = {}) {
  if (push) {
    state.stack.push({
      page: state.page,
      tab: state.libraryTab,
      playlistId: state.playlistOpenId,
      detailMovieId: state.detailMovieId,
      scrollY: window.scrollY,
      lastPrimaryNav: state.lastPrimaryNav,
      diaryMonth: state.diaryMonth,
    });
  }
  state.ui.moreMovie = null;
  if (to.page === 'detail') {
    if (state.page !== 'detail') state.lastPrimaryNav = currentPrimary();
    state.page = 'detail';
    state.detailMovieId = String(to.movieId);
  } else if (to.page === 'home') {
    state.page = 'home'; state.lastPrimaryNav = 'home'; state.detailMovieId = null;
  } else if (to.page === 'explore') {
    state.page = 'explore'; state.lastPrimaryNav = 'explore'; state.detailMovieId = null;
  } else if (to.page === 'library') {
    state.page = 'library'; state.lastPrimaryNav = 'library'; state.detailMovieId = null;
    state.libraryTab = to.tab || 'overview';
    state.playlistOpenId = to.playlistId ?? null;
  }
  render();
  window.scrollTo(0, 0);
}

function goBack(fallback = { page: 'home' }) {
  const origin = state.stack.pop();
  state.ui.moreMovie = null;
  if (!origin) {
    if (fallback.page === 'detail' && fallback.movieId) { navigate(fallback, { push: false }); return; }
    navigate(fallback, { push: false });
    return;
  }
  state.page = origin.page;
  state.libraryTab = origin.tab || state.libraryTab;
  state.playlistOpenId = origin.playlistId ?? null;
  state.detailMovieId = origin.detailMovieId ?? null;
  state.lastPrimaryNav = origin.lastPrimaryNav || state.lastPrimaryNav;
  if (origin.diaryMonth) state.diaryMonth = origin.diaryMonth;
  render();
  requestAnimationFrame(() => window.scrollTo(0, origin.scrollY || 0));
}

function renderCurrent() {
  const y = window.scrollY;
  render();
  window.scrollTo(0, y);
}

/* ---------- topbar ---------- */
function updateTopbar() {
  const active = state.page === 'detail' ? state.lastPrimaryNav : currentPrimary();
  document.querySelectorAll('.nav-item').forEach((btn) => {
    const on = btn.dataset.nav === active;
    btn.classList.toggle('is-active', on);
    if (on) btn.setAttribute('aria-current', 'page'); else btn.removeAttribute('aria-current');
  });
  els.app.dataset.page = state.page;
  els.app.dataset.synthetic = String(state.synthetic);
  if (state.page === 'detail' && state.detailMovieId) els.app.dataset.movie = state.detailMovieId;
  else delete els.app.dataset.movie;
  if (state.page === 'library') els.app.dataset.tab = state.libraryTab || 'overview';
  else delete els.app.dataset.tab;
  if (els.avatar) els.avatar.title = `当前观众：${state.viewerName}（本地记录与模型推荐隔离）`;
  if (els.badge) {
    if (!state.source) {
      els.badge.hidden = true;
    } else if (state.synthetic) {
      els.badge.hidden = false;
      els.badge.textContent = '合成示例';
      els.badge.title = state.snapshot?.label || '合成示例（非真实模型输出）';
    } else if (state.source?.mode === 'archive') {
      els.badge.hidden = false;
      els.badge.textContent = '显式存档';
      els.badge.title = '本机显式存档（只读，cached）';
    } else if (state.source?.mode === 'live') {
      els.badge.hidden = false;
      els.badge.textContent = '本机实时';
      els.badge.title = '本机实时计算（只读）';
    } else {
      const ed = state.request?.edition || state.snapshot?.contextDefaults?.edition || '';
      els.badge.hidden = false;
      els.badge.textContent = ed === 'ml32-mac-rebuild-1' ? '本机重建快照' : '本机快照';
      els.badge.title = state.snapshot?.label || '本机只读快照';
    }
  }
}

/* ---------- render pages ---------- */
function render() {
  updateTopbar();
  if (!els.view) return;
  if (state.page === 'home') els.view.innerHTML = renderHome();
  else if (state.page === 'detail') els.view.innerHTML = renderDetail();
  else if (state.page === 'explore') els.view.innerHTML = renderExplore();
  else if (state.page === 'library') els.view.innerHTML = renderLibrary();
  if (state.ui.modal) renderDialog();
}

function renderHome() {
  const featured = state.synthetic ? (state.snapshot.movies || []).find((m) => m.featured) : null;
  const recIds = state.request?.c || [];
  let heroMovie = featured || (recIds.length ? movieById(recIds[0]) : null);
  let body = '';
  if (!heroMovie) {
    body = `<section class="page home" data-page="home">
      <div class="page-pad" style="padding-top:140px">
        <div class="empty-state">
          <div>${state.requestError ? esc(state.requestError) : '暂无可展示的推荐。'}</div>
          <div class="empty-actions">
            <button class="btn-line" data-action="nav" data-nav="explore">去探索</button>
            <button class="btn-line" data-action="nav" data-nav="library">打开资料库</button>
          </div>
        </div>
      </div>
    </section>`;
    return body;
  }
  const heroId = heroMovie.movieId;
  const heroWanted = isWanted(heroId);
  const cards = recIds.map((id) => {
    const m = movieById(id);
    return `<button type="button" class="rec-card" data-action="open-detail" data-movie="${esc(id)}">
      <div class="rec-media">${mediaHtml(m, m.art, { alt: m.title, slot: 'card' })}</div>
      <div class="rec-title">${esc(m.title)}</div>
      <div class="rec-meta">${esc([m.year ?? '年份未知', (m.genres || []).join(' / ') || '类型未知'].join(' · '))}</div>
    </button>`;
  }).join('');
  const recHtml = recIds.length
    ? `<div class="rec-row" id="recRow" data-policy="C">${cards}</div>`
    : `<div class="empty-state" data-empty="c-list">${state.requestError ? esc(state.requestError) : 'C 榜为空，不补位、不编造影片。'}</div>`;
  return `<section class="page home" data-page="home">
    <div class="hero" id="hero" data-hero-movie="${esc(heroId)}">
      <div class="hero-media">${mediaHtml(heroMovie, heroMovie.heroArt || heroMovie.art, { alt: heroMovie.title, missingLabel: '主视觉暂无', slot: 'hero' })}</div>
      <div class="hero-scrim"></div>
      <div class="hero-content">
        <h1 class="hero-title">${esc(heroMovie.title)}</h1>
        <p class="hero-meta">${esc(mediaMeta(heroMovie))}</p>
        <div class="hero-actions">
          <button type="button" class="btn-light" data-action="open-detail" data-movie="${esc(heroId)}">查看详情</button>
          <button type="button" class="btn-round${heroWanted ? ' is-active' : ''}" data-action="toggle-want" data-movie="${esc(heroId)}" aria-label="${heroWanted ? '取消想看' : '加入想看'}" aria-pressed="${heroWanted}">${heroWanted ? '✓' : '+'}</button>
        </div>
      </div>
      <div class="hero-dot" aria-hidden="true"></div>
    </div>
    <section class="rec-section" aria-labelledby="forYouTitle">
      <h2 class="row-title" id="forYouTitle">为你推荐</h2>
      ${recHtml}
    </section>
  </section>`;
}

function renderDetail() {
  const m = movieById(state.detailMovieId);
  const wanted = isWanted(m.movieId);
  const watched = isWatched(m.movieId);
  const menuOpen = state.ui.moreMovie === m.movieId;
  const playlists = state.local.playlists;
  const playlistItems = playlists.length
    ? playlists.map((pl) => {
      const inList = pl.movieIds.includes(m.movieId);
      return `<button type="button" class="menu-item" data-action="more-add-playlist" data-movie="${esc(m.movieId)}" data-playlist="${esc(pl.id)}">
        <span>${esc(pl.name)}</span><span class="menu-check">${inList ? '已在片单' : '加入'}</span>
      </button>`;
    }).join('')
    : '<div class="more-menu-label">还没有片单</div>';
  const moreMenu = menuOpen ? `<div class="more-menu" role="menu" id="moreMenu">
      <div class="more-menu-label">加入片单</div>
      ${playlistItems}
      <div class="menu-divider"></div>
      <button type="button" class="menu-item" data-action="more-new-playlist" data-movie="${esc(m.movieId)}"><span>新建片单并加入…</span><span>＋</span></button>
    </div>` : '';
  const cast = (m.cast || []).length
    ? (m.cast || []).map((c) => `<div class="cast-item">
        <div class="cast-avatar" aria-hidden="true">${esc(String(c.name || '?').slice(0, 1))}</div>
        <div class="cast-name">${esc(c.name || '姓名未知')}</div>
        <div class="cast-role">${esc(c.role || '角色未知')}</div>
      </div>`).join('')
    : '<div class="cast-empty">演职人员信息缺失</div>';
  const stillSlots = [0, 1, 2].map((i) => `<div class="still">${stillHtml(m, i)}</div>`).join('');
  return `<section class="page detail" data-page="detail" data-movie="${esc(m.movieId)}">
    <div class="detail-hero">
      <div class="hero-media">${mediaHtml(m, m.detailArt || m.art, { alt: m.title, missingLabel: '主视觉暂无', slot: 'detail' })}</div>
      <div class="detail-scrim"></div>
      <button type="button" class="back-btn" data-action="go-back" aria-label="返回">←</button>
      <div class="detail-info">
        <h1 class="detail-title">${esc(m.title)}${m.titleEn ? `<span class="detail-title-en">${esc(m.titleEn)}</span>` : ''}</h1>
        <p class="detail-meta">${esc(mediaMeta(m))}</p>
        <p class="detail-synopsis">${esc(m.synopsis || '简介暂不可用。')}</p>
        <div class="detail-actions">
          <button type="button" class="pill${wanted ? ' is-active' : ''}" data-action="toggle-want" data-movie="${esc(m.movieId)}" aria-pressed="${wanted}">${wanted ? '✓ 想看' : '想看'}</button>
          <button type="button" class="pill${watched ? ' is-active' : ''}" data-action="open-watched" data-movie="${esc(m.movieId)}" aria-pressed="${watched}">${watched ? '✓ 看过' : '看过'}</button>
          <div class="more-wrap">
            <button type="button" class="pill" data-action="open-more" data-movie="${esc(m.movieId)}" aria-expanded="${menuOpen}">更多</button>
            ${moreMenu}
          </div>
        </div>
      </div>
    </div>
    <section class="detail-credits">
      <div class="cast-list">${cast}</div>
      <div class="stills-grid">${stillSlots}</div>
    </section>
  </section>`;
}

function filteredTasteIds() {
  const ids = state.snapshot.explore?.movieIds || [];
  const q = state.explore.query.trim().toLowerCase();
  const genre = state.explore.genre;
  return ids.filter((id) => {
    const m = movieById(id);
    if (genre && !(m.genres || []).includes(genre)) return false;
    if (!q) return true;
    const hay = [m.title, m.titleEn, ...(m.genres || [])].filter(Boolean).join(' ').toLowerCase();
    return hay.includes(q);
  });
}

function tasteGridHtml() {
  const ids = filteredTasteIds();
  if (!ids.length) return '<div class="empty-state explore-grid-empty">没有找到匹配的影片</div>';
  return ids.map((id) => {
    const m = movieById(id);
    return `<button type="button" class="taste-card" data-action="open-detail" data-movie="${esc(id)}">
      <div class="taste-media">${mediaHtml(m, m.art, { alt: m.title, slot: 'card' })}
        <div class="taste-scrim"></div>
        <div class="taste-title">${esc(m.title)}</div>
      </div>
      <div class="taste-meta">${esc([m.year ?? '年份未知', (m.genres || []).join(' / ')].filter(Boolean).join(' · '))}</div>
    </button>`;
  }).join('');
}

function renderExplore() {
  const genres = [...new Set((state.snapshot.movies || []).flatMap((m) => m.genres || []))].sort((a, b) => a.localeCompare(b, 'zh'));
  const genreOptions = ['<option value="">全部类型</option>', ...genres.map((g) => `<option value="${esc(g)}"${state.explore.genre === g ? ' selected' : ''}>${esc(g)}</option>`)].join('');
  const themes = state.snapshot.themes || [];
  const themeHtml = themes.length
    ? `<div class="themes">${themes.map((t) => {
      const m = movieById(t.movieId);
      const synthUrl = state.synthetic ? artFor(t.art) : null;
      const localUrl = !state.synthetic ? localAssetFor(m, 'theme') : null;
      const media = state.synthetic
        ? (synthUrl ? `<img src="${synthUrl}" alt="合成示例主题图：${esc(t.title)}" data-art="synthetic">` : `<div class="media-placeholder"><span>主题图暂无</span></div>`)
        : (localUrl ? `<img src="${esc(localUrl)}" alt="${esc(t.title)}" data-art="local" data-movie="${esc(t.movieId)}" data-slot="theme">` : `<div class="media-placeholder" data-missing-art="theme"><span>主题图暂无</span></div>`);
      return `<button type="button" class="theme-card" data-action="open-detail" data-movie="${esc(t.movieId)}" data-theme="${esc(t.id)}">
        ${media}
        <div class="theme-scrim"></div>
        <div class="theme-overlay">
          <div class="theme-title">${esc(t.title)}</div>
          <div class="theme-movie">${esc(m.title)}</div>
        </div>
      </button>`;
    }).join('')}</div>`
    : '';
  const tasteTitle = state.snapshot.explore?.tasteTitle || '换换口味';
  const count = filteredTasteIds().length;
  const gridEmpty = !(state.snapshot.explore?.movieIds || []).length;
  return `<section class="page explore" data-page="explore">
    <div class="page-pad">
      <div class="page-head">
        <h1 class="page-title">探索</h1>
        <div class="explore-controls">
          <div class="search-box">
            <input id="exploreSearch" type="search" value="${esc(state.explore.query)}" placeholder="搜索片名或类型" aria-label="搜索片名或类型" autocomplete="off">
          </div>
          <select id="genreFilter" class="select-pill" aria-label="按类型筛选">${genreOptions}</select>
        </div>
      </div>
      ${themeHtml}
      <div class="taste-head">
        <h2>${esc(tasteTitle)}<span class="taste-sub" id="exploreCount">${gridEmpty ? '本机模式未提供分类片目' : `共 ${count} 部`}</span></h2>
        ${(state.explore.query || state.explore.genre) ? '<button type="button" class="link-btn" data-action="clear-explore-filters">清除筛选</button>' : ''}
      </div>
      <div class="taste-grid" id="tasteGrid">${gridEmpty ? '<div class="empty-state explore-grid-empty">本机模式未提供探索片目；可通过搜索访问资料库中的影片。</div>' : tasteGridHtml()}</div>
    </div>
  </section>`;
}

function updateExploreGrid() {
  const grid = $('#tasteGrid');
  if (grid) {
    const hasSource = (state.snapshot.explore?.movieIds || []).length > 0;
    grid.innerHTML = hasSource ? tasteGridHtml() : '<div class="empty-state explore-grid-empty">本机模式未提供探索片目；可通过搜索访问资料库中的影片。</div>';
  }
  const countEl = $('#exploreCount');
  if (countEl) {
    const hasSource = (state.snapshot.explore?.movieIds || []).length > 0;
    countEl.textContent = hasSource ? `共 ${filteredTasteIds().length} 部` : '本机模式未提供分类片目';
  }
  const head = $('.taste-head');
  const hasFilter = Boolean(state.explore.query || state.explore.genre);
  const existingClear = $('[data-action="clear-explore-filters"]');
  if (hasFilter && !existingClear && head) {
    const btn = document.createElement('button');
    btn.type = 'button'; btn.className = 'link-btn'; btn.dataset.action = 'clear-explore-filters'; btn.textContent = '清除筛选';
    head.appendChild(btn);
  } else if (!hasFilter && existingClear) {
    existingClear.remove();
  }
}

function diaryEntries() {
  return Object.entries(state.local.watched)
    .map(([movieId, rec]) => ({ movieId, ...rec }))
    .filter((r) => r.date && movieById(r.movieId))
    .sort((a, b) => (a.date === b.date ? a.movieId.localeCompare(b.movieId) : b.date.localeCompare(a.date)));
}

function diaryMonths() {
  return [...new Set(diaryEntries().map((r) => r.date.slice(0, 7)))].sort().reverse();
}

function diaryListHtml() {
  const all = diaryEntries();
  const rows = state.diaryMonth === 'all' ? all : all.filter((r) => r.date.startsWith(state.diaryMonth));
  if (!all.length) {
    return `<div class="empty-state" data-empty="diary">还没有观影记录。<div class="empty-actions"><button type="button" class="btn-line" data-action="open-record">记录观影</button></div></div>`;
  }
  if (!rows.length) return '<div class="empty-state" data-empty="diary-month">这个月份没有观影记录。</div>';
  return `<div class="diary-list" id="diaryList">${rows.map((r) => {
    const m = movieById(r.movieId);
    const review = r.review ? esc(r.review) : '未写短评';
    return `<div class="diary-row" data-diary-movie="${esc(r.movieId)}">
      <div class="diary-date">${esc(fmtDate(r.date))}</div>
      <button type="button" class="diary-media-btn" data-action="open-detail" data-movie="${esc(r.movieId)}" aria-label="打开${esc(m.title)}">${mediaHtml(m, m.art, { alt: m.title, slot: 'card' })}</button>
      <div class="diary-info">
        <button type="button" class="diary-title" data-action="open-detail" data-movie="${esc(r.movieId)}" style="text-align:left;width:100%">${esc(m.title)}</button>
        <div class="diary-year">${esc(m.year ?? '年份未知')}</div>
      </div>
      <div class="diary-review${r.review ? '' : ' is-empty'}">${review}</div>
      <div class="diary-stars" aria-label="${r.rating} 星">${stars(r.rating)}</div>
      <button type="button" class="icon-more" data-action="diary-more" data-movie="${esc(r.movieId)}" aria-label="更多操作">⋯</button>
    </div>`;
  }).join('')}</div>`;
}

function playlistCoverHtml(pl) {
  const firstId = pl.movieIds[0];
  if (!firstId) return '<div class="media-placeholder"><span>暂无封面</span></div>';
  const m = movieById(firstId);
  return mediaHtml(m, m.art, { alt: `片单封面：${m.title}`, showTitle: false, missingLabel: '封面暂无', slot: 'card' });
}

function renderLibrary() {
  const tab = state.libraryTab;
  const tabs = [['overview', '总览'], ['want', '想看'], ['diary', '观影日记'], ['playlists', '我的片单']];
  let actions = '';
  if (tab === 'diary') {
    const months = diaryMonths();
    const options = ['<option value="all"', state.diaryMonth === 'all' ? ' selected' : '', '>全部月份</option>',
      ...months.map((mo) => `<option value="${esc(mo)}"${state.diaryMonth === mo ? ' selected' : ''}>${esc(monthLabel(mo))}</option>`)].join('');
    actions = `<button type="button" class="pill" data-action="open-record">记录观影</button>
      <select id="diaryMonth" class="select-pill" aria-label="按年月筛选">${options}</select>`;
  } else if (tab === 'playlists') {
    actions = '<button type="button" class="pill" data-action="open-new-playlist">新建片单</button>';
  }
  let body = '';
  if (tab === 'overview') body = renderLibraryOverview();
  else if (tab === 'want') body = renderLibraryWant();
  else if (tab === 'diary') body = diaryListHtml();
  else body = renderPlaylists();
  return `<section class="page library" data-page="library" data-tab="${esc(tab)}">
    <div class="library-head">
      <div class="library-title-row">
        <h1 class="page-title">资料库</h1>
        <div class="library-actions">${actions}</div>
      </div>
      <div class="tabs" role="tablist" aria-label="资料库视图">
        ${tabs.map(([id, label]) => `<button type="button" class="tab-btn${tab === id ? ' is-active' : ''}" role="tab" aria-selected="${tab === id}" data-action="library-tab" data-tab="${id}">${label}</button>`).join('')}
      </div>
    </div>
    <div class="library-body" data-library-body="${esc(tab)}">${body}</div>
  </section>`;
}

function wantGridHtml(ids) {
  return `<div class="want-grid">${ids.map((id) => {
    const m = movieById(id);
    return `<article class="want-card">
      <button type="button" class="want-main" data-action="open-detail" data-movie="${esc(id)}">
        <div class="want-media">${mediaHtml(m, m.art, { alt: m.title, slot: 'card' })}</div>
        <div class="want-title">${esc(m.title)}</div>
        <div class="want-sub"><span class="want-meta">${esc([m.year ?? '年份未知', (m.genres || []).join(' / ')].filter(Boolean).join(' · '))}</span></div>
      </button>
      <button type="button" class="want-remove" data-action="remove-want" data-movie="${esc(id)}" aria-label="取消想看：${esc(m.title)}" title="取消想看">×</button>
    </article>`;
  }).join('')}</div>`;
}

function watchedCardHtml(r) {
  const m = movieById(r.movieId);
  return `<article class="watched-card">
    <button type="button" class="watched-main" data-action="open-detail" data-movie="${esc(r.movieId)}">
      <div class="watched-media">${mediaHtml(m, m.art, { alt: m.title, slot: 'card' })}</div>
      <div class="watched-line"><span class="watched-title">${esc(m.title)}</span><span class="watched-date">${esc(fmtDate(r.date))}</span></div>
    </button>
  </article>`;
}

function renderLibraryOverview() {
  const wantIds = state.local.want;
  const recent = diaryEntries().slice(0, 4);
  const wantSection = `<section class="section-block" data-section="want">
    <div class="section-head"><h2>想看<span class="count">${wantIds.length} 部</span></h2>${wantIds.length ? '<button type="button" class="link-btn" data-action="library-tab" data-tab="want">全部</button>' : ''}</div>
    ${wantIds.length ? wantGridHtml(wantIds) : '<div class="empty-state" data-empty="want">还没有想看的电影。<div class="empty-actions"><button type="button" class="btn-line" data-action="nav" data-nav="explore">去探索</button></div></div>'}
  </section>`;
  const watchedSection = `<section class="section-block" data-section="watched">
    <div class="section-head"><h2>最近看过<span class="count">${diaryEntries().length} 条记录</span></h2>${diaryEntries().length ? '<button type="button" class="link-btn" data-action="library-tab" data-tab="diary">查看全部</button>' : ''}</div>
    ${recent.length ? `<div class="watched-grid">${recent.map(watchedCardHtml).join('')}</div>` : '<div class="empty-state" data-empty="watched">还没有看过记录。<div class="empty-actions"><button type="button" class="btn-line" data-action="open-record">记录观影</button></div></div>'}
  </section>`;
  return wantSection + watchedSection;
}

function renderLibraryWant() {
  const ids = state.local.want;
  if (!ids.length) return `<div class="empty-state" data-empty="want">还没有想看的电影。<div class="empty-actions"><button type="button" class="btn-line" data-action="nav" data-nav="explore">去探索</button></div></div>`;
  return `<div class="section-head"><h2>想看<span class="count">${ids.length} 部</span></h2></div>${wantGridHtml(ids)}`;
}

function renderPlaylists() {
  if (state.playlistOpenId) {
    const pl = state.local.playlists.find((p) => p.id === state.playlistOpenId);
    if (!pl) {
      state.playlistOpenId = null;
    } else {
      const items = pl.movieIds.map((id) => {
        const m = movieById(id);
        return `<article class="playlist-movie-card">
          <button type="button" class="playlist-movie-main" data-action="open-detail" data-movie="${esc(id)}">
            <div class="playlist-movie-media">${mediaHtml(m, m.art, { alt: m.title, slot: 'card' })}</div>
            <div class="playlist-movie-row"><span class="want-title">${esc(m.title)}</span></div>
          </button>
          <div class="want-sub"><span class="want-meta">${esc(m.year ?? '年份未知')}</span><button type="button" class="text-btn" data-action="remove-from-playlist" data-playlist="${esc(pl.id)}" data-movie="${esc(id)}">移出片单</button></div>
        </article>`;
      }).join('');
      return `<div class="playlist-detail" data-playlist-detail="${esc(pl.id)}">
        <div class="playlist-detail-head">
          <button type="button" class="back-inline" data-action="playlist-back" aria-label="返回我的片单">←</button>
          <h2 class="playlist-detail-title">${esc(pl.name)}</h2>
          <span class="playlist-detail-count" data-playlist-count="${pl.movieIds.length}">${pl.movieIds.length} 部</span>
          <div class="playlist-detail-actions">
            <button type="button" class="pill" data-action="add-to-playlist-dialog" data-playlist="${esc(pl.id)}">添加影片</button>
            <button type="button" class="pill" data-action="playlist-manage" data-playlist="${esc(pl.id)}">更多</button>
          </div>
        </div>
        ${pl.movieIds.length ? `<div class="playlist-movies">${items}</div>` : '<div class="empty-state" style="margin-top:26px" data-empty="playlist">这个片单还没有影片。<div class="empty-actions"><button type="button" class="btn-line" data-action="add-to-playlist-dialog" data-playlist="' + esc(pl.id) + '">添加影片</button></div></div>'}
      </div>`;
    }
  }
  const lists = state.local.playlists;
  if (!lists.length) return `<div class="empty-state" data-empty="playlists">还没有片单。<div class="empty-actions"><button type="button" class="btn-line" data-action="open-new-playlist">新建片单</button></div></div>`;
  return `<div class="playlist-grid">${lists.map((pl) => `<article class="playlist-card" data-playlist-card="${esc(pl.id)}">
    <button type="button" class="playlist-main" data-action="open-playlist" data-playlist="${esc(pl.id)}">
      <div class="playlist-cover">${playlistCoverHtml(pl)}</div>
    </button>
    <div class="playlist-meta-row">
      <button type="button" class="playlist-name-btn" data-action="open-playlist" data-playlist="${esc(pl.id)}" style="text-align:left;color:inherit;flex:1;min-width:0">
        <div class="playlist-name">${esc(pl.name)}</div>
        <div class="playlist-count">${pl.movieIds.length} 部</div>
      </button>
      <button type="button" class="icon-more" data-action="playlist-manage" data-playlist="${esc(pl.id)}" aria-label="片单更多操作">⋯</button>
    </div>
  </article>`).join('')}</div>`;
}

/* ---------- dialogs ---------- */
function openModal(modal) {
  state.ui.modal = modal;
  state.ui.moreMovie = null;
  render();
  requestAnimationFrame(() => {
    const first = els.dialogRoot.querySelector('input:not([type="hidden"]), select, textarea');
    if (first) first.focus();
  });
}

function closeModal() {
  state.ui.modal = null;
  els.dialogRoot.innerHTML = '';
}

function renderDialog() {
  const modal = state.ui.modal;
  if (!modal) { els.dialogRoot.innerHTML = ''; return; }
  if (modal.kind === 'watched') {
    const m = modal.movieId ? movieById(modal.movieId) : null;
    const movieSelect = modal.allowMoviePick
      ? `<div class="form-row"><label for="modalMovie">影片</label><select id="modalMovie">
          <option value="">选择一部影片</option>
          ${(state.snapshot.movies || []).map((mv) => `<option value="${esc(mv.movieId)}"${modal.movieId === mv.movieId ? ' selected' : ''}>${esc(mv.title)}（${mv.year ?? '年份未知'}）</option>`).join('')}
        </select></div>`
      : (m ? `<div class="modal-movie"><div class="modal-thumb">${mediaHtml(m, m.art, { alt: m.title, showTitle: false, slot: 'card' })}</div><div><div>${esc(m.title)}</div><div style="color:var(--muted);margin-top:3px">${esc(mediaMeta(m))}</div></div></div>` : '');
    const starsHtml = [1, 2, 3, 4, 5].map((i) => `<button type="button" class="star-btn${i <= modal.rating ? ' is-on' : ''}" data-action="set-star" data-star="${i}" aria-label="${i} 星" aria-pressed="${i <= modal.rating}">★</button>`).join('');
    els.dialogRoot.innerHTML = `<div class="modal-backdrop" data-action="modal-backdrop">
      <div class="modal" role="dialog" aria-modal="true" aria-labelledby="modalTitle">
        <h2 id="modalTitle">${modal.editing ? '编辑观影记录' : '记录看过'}</h2>
        ${movieSelect}
        <div class="form-row"><label for="modalDate">观看日期</label><input id="modalDate" type="date" value="${esc(modal.date)}"></div>
        <div class="form-row"><label>星级</label><div class="star-picker" id="starPicker">${starsHtml}<span class="star-label" id="starLabel">${modal.rating ? modal.rating + ' 星' : '未选择'}</span></div></div>
        <div class="form-row"><label for="modalReview">短评</label><textarea id="modalReview" maxlength="200" placeholder="写一句短评（可选）">${esc(modal.review)}</textarea></div>
        <div class="form-error" id="modalError">${esc(modal.error || '')}</div>
        <div class="modal-actions">
          ${modal.editing && modal.movieId ? `<button type="button" class="btn-danger" data-action="remove-watched" data-movie="${esc(modal.movieId)}">移除看过</button>` : ''}
          <button type="button" class="btn-ghost" data-action="modal-close">取消</button>
          <button type="button" class="btn-primary" data-action="save-watched">保存</button>
        </div>
      </div>
    </div>`;
  } else if (modal.kind === 'playlist-new') {
    els.dialogRoot.innerHTML = `<div class="modal-backdrop" data-action="modal-backdrop">
      <div class="modal" role="dialog" aria-modal="true" aria-labelledby="modalTitle">
        <h2 id="modalTitle">新建片单</h2>
        ${modal.pendingMovieId ? `<div class="modal-movie"><div class="modal-thumb">${mediaHtml(movieById(modal.pendingMovieId), movieById(modal.pendingMovieId).art, { showTitle: false, slot: 'card' })}</div><div>保存后将加入《${esc(movieById(modal.pendingMovieId).title)}》</div></div>` : ''}
        <div class="form-row"><label for="modalName">片单名称</label><input id="modalName" type="text" maxlength="40" value="${esc(modal.name)}" placeholder="例如：周末重看"></div>
        <div class="form-error" id="modalError">${esc(modal.error || '')}</div>
        <div class="modal-actions">
          <button type="button" class="btn-ghost" data-action="modal-close">取消</button>
          <button type="button" class="btn-primary" data-action="save-playlist">创建片单</button>
        </div>
      </div>
    </div>`;
  } else if (modal.kind === 'playlist-add') {
    const pl = state.local.playlists.find((p) => p.id === modal.playlistId);
    const available = (state.snapshot.movies || []).filter((m) => pl && !pl.movieIds.includes(m.movieId));
    const opts = available.map((m) => `<option value="${esc(m.movieId)}"${modal.movieId === m.movieId ? ' selected' : ''}>${esc(m.title)}（${m.year ?? '年份未知'}）</option>`).join('');
    els.dialogRoot.innerHTML = `<div class="modal-backdrop" data-action="modal-backdrop">
      <div class="modal" role="dialog" aria-modal="true" aria-labelledby="modalTitle">
        <h2 id="modalTitle">添加影片到「${esc(pl?.name || '片单')}」</h2>
        ${available.length ? `<div class="form-row"><label for="modalMovie">选择影片</label><select id="modalMovie">${opts}</select></div>` : '<div class="form-row" style="color:var(--muted);font-size:13px">所有可用影片都已在这个片单中。</div>'}
        <div class="form-error" id="modalError">${esc(modal.error || '')}</div>
        <div class="modal-actions">
          <button type="button" class="btn-ghost" data-action="modal-close">取消</button>
          ${available.length ? '<button type="button" class="btn-primary" data-action="save-add-movie">加入片单</button>' : ''}
        </div>
      </div>
    </div>`;
  } else if (modal.kind === 'playlist-manage') {
    const pl = state.local.playlists.find((p) => p.id === modal.playlistId);
    els.dialogRoot.innerHTML = `<div class="modal-backdrop" data-action="modal-backdrop">
      <div class="modal" role="dialog" aria-modal="true" aria-labelledby="modalTitle">
        <h2 id="modalTitle">片单操作</h2>
        <div class="form-row"><label for="modalName">片单名称</label><input id="modalName" type="text" maxlength="40" value="${esc(pl?.name || '')}"></div>
        <div class="form-error" id="modalError">${esc(modal.error || '')}</div>
        <div class="modal-actions">
          <button type="button" class="btn-danger" data-action="delete-playlist" data-playlist="${esc(modal.playlistId)}">删除片单</button>
          <button type="button" class="btn-ghost" data-action="modal-close">取消</button>
          <button type="button" class="btn-primary" data-action="save-playlist-name" data-playlist="${esc(modal.playlistId)}">保存</button>
        </div>
      </div>
    </div>`;
  } else if (modal.kind === 'diary-menu') {
    const m = movieById(modal.movieId);
    els.dialogRoot.innerHTML = `<div class="modal-backdrop" data-action="modal-backdrop">
      <div class="modal" role="dialog" aria-modal="true" aria-labelledby="modalTitle">
        <h2 id="modalTitle">${esc(m.title)}</h2>
        <div class="modal-actions" style="justify-content:stretch;flex-direction:column">
          <button type="button" class="btn-primary" data-action="edit-diary-entry" data-movie="${esc(modal.movieId)}">编辑观影记录</button>
          <button type="button" class="btn-danger" data-action="delete-diary-entry" data-movie="${esc(modal.movieId)}">删除这条记录</button>
          <button type="button" class="btn-ghost" data-action="modal-close">取消</button>
        </div>
      </div>
    </div>`;
  }
}

function openWatchedModal(movieId, { editing = false, allowMoviePick = false } = {}) {
  const existing = movieId ? state.local.watched[movieId] : null;
  openModal({
    kind: 'watched',
    movieId: movieId || '',
    allowMoviePick,
    editing: editing || Boolean(existing),
    date: existing?.date || todayIso(),
    rating: existing?.rating || 0,
    review: existing?.review || '',
    error: '',
  });
}

/* ---------- click / input handlers ---------- */
function onClick(e) {
  if (!state.ready) return;
  const actionEl = e.target.closest('[data-action]');
  const ds = actionEl?.dataset || {};
  const action = ds.action;
  if (state.ui.moreMovie && !e.target.closest('.more-wrap') && action !== 'open-more') {
    state.ui.moreMovie = null;
  }
  if (!action) return;
  switch (action) {
    case 'nav': {
      const nav = ds.nav;
      if (nav === 'home') navigate({ page: 'home' });
      else if (nav === 'explore') navigate({ page: 'explore' });
      else if (nav === 'library') navigate({ page: 'library', tab: state.page === 'library' ? state.libraryTab : 'overview' });
      break;
    }
    case 'open-detail': {
      if (!ds.movie) break;
      navigate({ page: 'detail', movieId: ds.movie });
      break;
    }
    case 'go-back': {
      if (state.page === 'detail') goBack({ page: 'home' });
      else goBack({ page: 'home' });
      break;
    }
    case 'toggle-want': {
      if (!ds.movie) break;
      toggleWant(ds.movie);
      renderCurrent();
      break;
    }
    case 'remove-want': {
      removeWant(ds.movie);
      renderCurrent();
      break;
    }
    case 'open-watched': {
      if (!ds.movie) break;
      openWatchedModal(ds.movie);
      break;
    }
    case 'open-more': {
      state.ui.moreMovie = state.ui.moreMovie === ds.movie ? null : ds.movie;
      renderCurrent();
      break;
    }
    case 'more-add-playlist': {
      const pl = state.local.playlists.find((p) => p.id === ds.playlist);
      if (pl && !pl.movieIds.includes(ds.movie)) {
        pl.movieIds.push(ds.movie);
        saveLocal();
        showToast(`已加入片单「${pl.name}」`);
      } else if (pl) {
        showToast('该影片已在片单中');
      }
      state.ui.moreMovie = null;
      renderCurrent();
      break;
    }
    case 'more-new-playlist': {
      openModal({ kind: 'playlist-new', name: '', pendingMovieId: ds.movie, error: '' });
      break;
    }
    case 'open-new-playlist': {
      openModal({ kind: 'playlist-new', name: '', pendingMovieId: null, error: '' });
      break;
    }
    case 'library-tab': {
      navigate({ page: 'library', tab: ds.tab });
      break;
    }
    case 'clear-explore-filters': {
      state.explore.query = '';
      state.explore.genre = '';
      renderCurrent();
      break;
    }
    case 'search-focus': {
      navigate({ page: 'explore' });
      requestAnimationFrame(() => { const input = $('#exploreSearch'); if (input) { input.focus(); input.select(); } });
      break;
    }
    case 'avatar': {
      showToast(`当前观众：${state.viewerName} · 本地记录按观众隔离`);
      break;
    }
    case 'open-record': {
      const firstMovie = (state.snapshot.movies || []).find((m) => !isWatched(m.movieId)) || (state.snapshot.movies || [])[0];
      openModal({ kind: 'watched', movieId: firstMovie?.movieId || '', allowMoviePick: true, editing: false, date: todayIso(), rating: 0, review: '', error: '' });
      break;
    }
    case 'diary-more': {
      openModal({ kind: 'diary-menu', movieId: ds.movie });
      break;
    }
    case 'open-playlist': {
      navigate({ page: 'library', tab: 'playlists', playlistId: ds.playlist });
      break;
    }
    case 'playlist-back': {
      if (state.stack.length && state.stack[state.stack.length - 1].page === 'library' && state.stack[state.stack.length - 1].tab === 'playlists') {
        goBack();
      } else {
        state.playlistOpenId = null;
        renderCurrent();
      }
      break;
    }
    case 'playlist-manage': {
      openModal({ kind: 'playlist-manage', playlistId: ds.playlist, error: '' });
      break;
    }
    case 'add-to-playlist-dialog': {
      const pl = state.local.playlists.find((p) => p.id === ds.playlist);
      const avail = (state.snapshot.movies || []).find((m) => pl && !pl.movieIds.includes(m.movieId));
      openModal({ kind: 'playlist-add', playlistId: ds.playlist, movieId: avail?.movieId || '', error: '' });
      break;
    }
    case 'remove-from-playlist': {
      const pl = state.local.playlists.find((p) => p.id === ds.playlist);
      if (pl) {
        pl.movieIds = pl.movieIds.filter((id) => id !== ds.movie);
        saveLocal();
        showToast('已移出片单');
      }
      renderCurrent();
      break;
    }
    case 'modal-close': {
      closeModal();
      break;
    }
    case 'modal-backdrop': {
      if (e.target === actionEl) closeModal();
      break;
    }
    case 'set-star': {
      const modal = state.ui.modal;
      if (!modal || modal.kind !== 'watched') break;
      modal.rating = Number(ds.star);
      modal.error = '';
      els.dialogRoot.querySelectorAll('.star-btn').forEach((btn) => {
        const n = Number(btn.dataset.star);
        btn.classList.toggle('is-on', n <= modal.rating);
        btn.setAttribute('aria-pressed', String(n <= modal.rating));
      });
      const label = $('#starLabel');
      if (label) label.textContent = `${modal.rating} 星`;
      const err = $('#modalError'); if (err) err.textContent = '';
      break;
    }
    case 'save-watched': {
      const modal = state.ui.modal;
      if (!modal || modal.kind !== 'watched') break;
      const movieId = modal.allowMoviePick ? ($('#modalMovie')?.value || '') : modal.movieId;
      const date = $('#modalDate')?.value || '';
      const review = ($('#modalReview')?.value || '').trim().slice(0, 200);
      const errEl = $('#modalError');
      if (!movieId) { if (errEl) errEl.textContent = '请选择影片。'; modal.error = '请选择影片。'; break; }
      if (!/^\d{4}-\d{2}-\d{2}$/.test(date)) { if (errEl) errEl.textContent = '请选择有效的观看日期。'; modal.error = '请选择有效的观看日期。'; break; }
      if (!Number.isInteger(modal.rating) || modal.rating < 1 || modal.rating > 5) { if (errEl) errEl.textContent = '请选择 1–5 星。'; modal.error = '请选择 1–5 星。'; break; }
      state.local.watched[movieId] = { date, rating: modal.rating, review };
      saveLocal();
      closeModal();
      showToast('已记录看过');
      renderCurrent();
      break;
    }
    case 'remove-watched': {
      delete state.local.watched[ds.movie];
      saveLocal();
      closeModal();
      showToast('已移除看过记录');
      renderCurrent();
      break;
    }
    case 'edit-diary-entry': {
      const movieId = ds.movie;
      closeModal();
      openWatchedModal(movieId, { editing: true });
      break;
    }
    case 'delete-diary-entry': {
      delete state.local.watched[ds.movie];
      saveLocal();
      closeModal();
      showToast('已删除观影记录');
      renderCurrent();
      break;
    }
    case 'save-playlist': {
      const modal = state.ui.modal;
      if (!modal || modal.kind !== 'playlist-new') break;
      const name = ($('#modalName')?.value || '').trim().slice(0, 40);
      if (!name) { const err = $('#modalError'); if (err) err.textContent = '请输入片单名称。'; modal.error = '请输入片单名称。'; break; }
      const id = `p_${Date.now()}_${state.local.seq++}`;
      const movieIds = modal.pendingMovieId ? [String(modal.pendingMovieId)] : [];
      state.local.playlists.push({ id, name, movieIds });
      saveLocal();
      closeModal();
      showToast(modal.pendingMovieId ? '已新建片单并加入影片' : '已新建片单');
      renderCurrent();
      break;
    }
    case 'save-playlist-name': {
      const modal = state.ui.modal;
      const pl = state.local.playlists.find((p) => p.id === ds.playlist);
      const name = ($('#modalName')?.value || '').trim().slice(0, 40);
      const err = $('#modalError');
      if (!name) { if (err) err.textContent = '请输入片单名称。'; modal.error = '请输入片单名称。'; break; }
      if (pl) pl.name = name;
      saveLocal();
      closeModal();
      showToast('片单已更新');
      renderCurrent();
      break;
    }
    case 'delete-playlist': {
      const id = ds.playlist;
      state.local.playlists = state.local.playlists.filter((p) => p.id !== id);
      if (state.playlistOpenId === id) state.playlistOpenId = null;
      saveLocal();
      closeModal();
      showToast('已删除片单');
      renderCurrent();
      break;
    }
    case 'save-add-movie': {
      const modal = state.ui.modal;
      if (!modal || modal.kind !== 'playlist-add') break;
      const pl = state.local.playlists.find((p) => p.id === modal.playlistId);
      const movieId = $('#modalMovie')?.value || '';
      const err = $('#modalError');
      if (!pl || !movieId || !knownMovie(movieId)) { if (err) err.textContent = '请选择影片。'; modal.error = '请选择影片。'; break; }
      if (pl.movieIds.includes(movieId)) { if (err) err.textContent = '该影片已在片单中。'; modal.error = '该影片已在片单中。'; break; }
      pl.movieIds.push(movieId);
      saveLocal();
      closeModal();
      showToast('已加入片单');
      renderCurrent();
      break;
    }
    default:
      break;
  }
}

function onInput(e) {
  if (!state.ready) return;
  const target = e.target;
  if (!target) return;
  if (target.id === 'exploreSearch') {
    state.explore.query = target.value;
    updateExploreGrid();
  } else if (target.id === 'modalReview' && state.ui.modal) {
    state.ui.modal.review = target.value;
  } else if (target.id === 'modalName' && state.ui.modal) {
    state.ui.modal.name = target.value;
  } else if (target.id === 'modalMovie' && state.ui.modal) {
    state.ui.modal.movieId = target.value;
  } else if (target.id === 'modalDate' && state.ui.modal) {
    state.ui.modal.date = target.value;
  }
}

function onChange(e) {
  if (!state.ready) return;
  const target = e.target;
  if (!target) return;
  if (target.id === 'genreFilter') {
    state.explore.genre = target.value;
    updateExploreGrid();
  } else if (target.id === 'diaryMonth') {
    state.diaryMonth = target.value;
    const body = $('[data-library-body="diary"]');
    if (body) body.innerHTML = diaryListHtml();
  } else if (target.id === 'modalMovie' && state.ui.modal) {
    state.ui.modal.movieId = target.value;
  }
}

function onKeydown(e) {
  if (!state.ready) return;
  if (e.key === 'Escape') {
    if (state.ui.modal) closeModal();
    else if (state.ui.moreMovie) { state.ui.moreMovie = null; renderCurrent(); }
  }
}

/* ---------- boot ---------- */
function renderError(title, detail) {
  state.ready = false;
  state.ui.modal = null;
  state.ui.moreMovie = null;
  if (els.dialogRoot) els.dialogRoot.innerHTML = '';
  updateTopbar();
  els.view.innerHTML = `<div class="error-screen"><div class="error-card"><h1>${esc(title)}</h1><div>${esc(detail)}</div></div></div>`;
}

async function boot() {
  state.ready = false;
  els.view.innerHTML = '<div class="loading-screen">载入中…</div>';
  try {
    state.source = await createDataSource();
    state.snapshot = state.source.snapshot;
    state.synthetic = Boolean(state.source.synthetic);
    const defaults = state.snapshot.contextDefaults && typeof state.snapshot.contextDefaults === 'object'
      ? state.snapshot.contextDefaults : null;
    state.viewerId = String(state.snapshot.viewer ?? state.source.info?.viewerUid ?? defaults?.uid ?? '');
    const viewer = (state.snapshot.users || []).find((u) => String(u.uid) === state.viewerId);
    state.viewerName = viewer?.name || (state.viewerId ? `观众 ${state.viewerId}` : '未配置观众');
    rebuildMovieMap();
    if (!state.viewerId) {
      renderError('未配置观众', '请通过 frontend/serve.py 以 --uid 指定当前观众，或载入包含 viewer 的本机只读快照。');
      return;
    }
    const selector = {};
    if (defaults) {
      if (defaults.requestId) selector.requestId = String(defaults.requestId);
      if (defaults.uid) selector.uid = String(defaults.uid);
      if (defaults.window === 70 || defaults.window === 80) selector.window = defaults.window;
      if (defaults.edition) selector.edition = String(defaults.edition);
      if (defaults.source) selector.source = String(defaults.source);
    }
    if (!Object.keys(selector).length) selector.uid = state.viewerId;
    const conflict = initialBindingConflict(state.snapshot, selector, state.viewerId);
    if (conflict) {
      state.request = null;
      state.requestError = '当前观众与默认上下文的请求归属不一致，已拒绝展示与写入。';
      renderError('观众身份不一致', `默认上下文指向观众 ${conflict.uid} 的请求，当前观众为 ${state.viewerId}；已拒绝展示与写入，不会串用其他观众的推荐或本地状态。`);
      return;
    }
    try {
      // Read the explicitly bound request first; live projections may add movie
      // metadata while loading, so the map and local state are built afterwards.
      const rec = await state.source.loadRequest(selector);
      if (rec && String(rec.uid) !== String(state.viewerId)) {
        state.request = null;
        state.requestError = '返回请求不属于当前观众，已拒绝展示与写入。';
        renderError('观众身份不一致', `返回的请求属于观众 ${rec.uid}，当前观众为 ${state.viewerId}；已拒绝展示与写入，不会串用其他观众的推荐或本地状态。`);
        return;
      }
      if (rec) state.request = rec;
      else {
        state.request = null;
        state.requestError = '当前上下文没有匹配的请求（不会自动改用其他请求或数据源）。';
      }
    } catch (err) {
      state.request = null;
      state.requestError = `推荐读取失败：${err.message || 'request-failed'}（不会自动切换数据源）`;
    }
    rebuildMovieMap();
    state.local = loadLocal(state.viewerId);
    render();
    state.ready = true;
  } catch (err) {
    renderError('页面载入失败', err.message || '请通过 python3 frontend/serve.py 启动本地页面。');
  }
}

document.addEventListener('click', onClick);
document.addEventListener('input', onInput);
document.addEventListener('change', onChange);
document.addEventListener('keydown', onKeydown);
boot();
