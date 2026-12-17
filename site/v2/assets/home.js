// 디자인 v2 홈: A안(결론 먼저) 뼈대 + 목록/지도 토글(B안) + 고밀도 표(D안, 데스크톱) + 카드 피드(E안, 모바일)
import { getJSON, mountChrome, setMeta, fail, esc, longDate, dot, won, pct, badge, regimeMove, tagHtml, patHtml, sparkline, sparkVar,
  REGIME, REGIME_ORDER, TAG, HOT_TAGS, PATTERN, ICON_SEARCH } from './common.js';

mountChrome('home');
const app = document.getElementById('app');
const VIEW_KEY = 'v2.homeView', HEAT_KEY = 'v2.heatColor';
const saved = (k, ok, d) => { try { const v = localStorage.getItem(k); return ok.includes(v) ? v : d; } catch { return d; } };
const state = {
  regime: null, tag: null, pattern: null, q: '', sort: 'default',
  view: saved(VIEW_KEY, ['list', 'map'], 'list'),
  heat: saved(HEAT_KEY, ['phase', 'chg'], 'phase'),
};

try {
  const [sum, idx] = await Promise.all([getJSON('summary.json'), getJSON('stocks/index.json')]);
  setMeta(sum);
  render(sum, idx.stocks);
} catch (e) { fail(app, e); }

// E안 카드의 "쉬운 말 한 줄". 예측처럼 들리지 않게 현재 상태만 말한다
function plainLine(c) {
  if (c.headline) return c.headline;
  if (c.prev_regime && c.prev_regime !== c.regime) return `${REGIME[c.prev_regime]?.ko ?? ''}에서 ${REGIME[c.regime]?.ko ?? ''} 국면으로 바뀌었어요.`;
  return REGIME[c.regime]?.desc ? `${REGIME[c.regime].desc}예요.` : '';
}

function render(sum, all) {
  const total = sum.universe;
  const cnt = (k) => sum.regime_counts[k] || 0;
  const share = (k) => total ? (cnt(k) / total * 100) : 0;
  const top = [...REGIME_ORDER].sort((a, b) => cnt(b) - cnt(a))[0];
  const patTotal = (k) => Object.values(sum.pattern_counts[k] || {}).reduce((a, b) => a + b, 0);
  const tagKeys = Object.keys(TAG).filter((k) => sum.tag_counts[k] > 0).sort((a, b) => sum.tag_counts[b] - sum.tag_counts[a]);
  const patKeys = Object.keys(PATTERN).filter((k) => patTotal(k) > 0);
  const fresh = `기준 ${dot(sum.asof)} 장 마감 · 일봉 · 규칙 ${esc(sum.rule_ver)}${sum.generated_at ? ` · 생성 ${sum.generated_at.slice(11, 16)}` : ''}`;

  app.innerHTML = `
  <section class="hero">
    <div class="date-line"><span>${longDate(sum.asof)} · 장 마감 기준</span><span class="tag">예측·추천 아님 · 국면 진단만</span></div>
    <h1>오늘 코스피는 <span class="hl" style="--hl:var(${REGIME[top].v})">${REGIME[top].ko}</span> 종목이 가장 많아요.</h1>
    <p class="lede">보통주 ${total.toLocaleString()}종목의 일봉을 수치 규칙으로 분류했습니다. 오늘 국면이 바뀐 종목은 ${sum.regime_changed}개예요.</p>
  </section>

  <div class="card dist v2-dist">
    <div class="dist-head"><strong>국면 분포</strong><span>보통주 ${total.toLocaleString()}종목 · 우선주·스팩·ETF·상장 120일 미만 제외</span></div>
    <div class="dist-bar" role="group" aria-label="국면 분포">
      ${REGIME_ORDER.filter((k) => cnt(k)).map((k) => `<button type="button" class="ph-${k}" data-regime="${k}" style="width:${share(k)}%" aria-label="${REGIME[k].ko} ${cnt(k)}종목" title="${REGIME[k].ko} ${cnt(k)}종목"><span class="dl">${REGIME[k].ko}</span> ${cnt(k)}</button>`).join('')}
    </div>
    <div class="v2-phase-row">
      ${REGIME_ORDER.map((k) => `
      <button type="button" class="v2-phase ph-${k}" data-regime="${k}" aria-pressed="false">
        <span class="vp-name">${REGIME[k].arrow} ${REGIME[k].ko}</span>
        <span class="vp-count num">${cnt(k).toLocaleString()}<small>종목</small></span>
        <span class="vp-pct num">${share(k).toFixed(1)}%</span>
      </button>`).join('')}
    </div>
  </div>

  <div class="chips" style="margin:18px 0 4px">
    <span class="lbl">오늘의 이벤트</span>
    ${tagKeys.map((k) => `<button type="button" class="tag${HOT_TAGS.has(k) ? ' hot' : ''}" data-tag="${k}" aria-pressed="false">${TAG[k]}<span class="cnt">${sum.tag_counts[k]}</span></button>`).join('') || '<span class="small muted">오늘은 이벤트 태그가 없어요</span>'}
  </div>
  ${patKeys.length ? `<div class="chips" style="margin:8px 0 4px">
    <span class="lbl">패턴</span>
    ${patKeys.map((k) => `<button type="button" class="tag pat" data-pattern="${k}" aria-pressed="false">${PATTERN[k].ko}<span class="cnt">${patTotal(k)}</span></button>`).join('')}
    <a href="patterns.html" class="small" style="margin-left:4px">패턴 탐색 →</a>
  </div>` : ''}

  <div class="list-tools v2-tools">
    <div class="v2-title"><h2 id="list-h"></h2><span class="fresh num">${fresh}</span></div>
    <div class="seg" role="group" aria-label="보기 방식">
      <button type="button" data-view="list" aria-pressed="false">목록</button>
      <button type="button" data-view="map" aria-pressed="false">지도</button>
    </div>
    <div class="lsearch">${ICON_SEARCH}<label for="lq" class="sr">목록에서 종목 찾기</label><input id="lq" type="search" placeholder="종목명·코드" autocomplete="off"></div>
    <label for="sort" class="sr">정렬</label>
    <select id="sort" data-for="list"><option value="default">국면 전환 먼저</option><option value="regime">국면 순</option><option value="chg_desc">등락률 높은 순</option><option value="chg_asc">등락률 낮은 순</option><option value="name">이름 순</option></select>
    <div class="seg" role="group" aria-label="지도 색 기준" data-for="map">
      <button type="button" data-heat="phase" aria-pressed="false">색 = 국면</button>
      <button type="button" data-heat="chg" aria-pressed="false">색 = 등락률</button>
    </div>
  </div>
  <div id="list-box"></div>
  <p class="list-foot" id="list-foot"></p>`;

  const byTicker = new Map(sum.changes.map((c) => [c.ticker, c]));
  const box = document.getElementById('list-box');
  const order = Object.fromEntries(REGIME_ORDER.map((k, i) => [k, i]));
  const asRow = (s) => byTicker.get(s.t) || { ticker: s.t, name: s.n, regime: s.r, prev_regime: s.r, chg_pct: s.c, close: null, tags: [], patterns: [] };
  const matchQ = (name, t) => !state.q || name.includes(state.q) || t.startsWith(state.q);
  const matchTP = (c) => (!state.tag || c.tags?.includes(state.tag)) && (!state.pattern || c.patterns?.some((p) => p.pattern === state.pattern));

  const SORTS = {
    regime: (a, b) => order[a.regime] - order[b.regime] || (b.chg_pct ?? 0) - (a.chg_pct ?? 0),
    chg_desc: (a, b) => (b.chg_pct ?? -1e9) - (a.chg_pct ?? -1e9),
    chg_asc: (a, b) => (a.chg_pct ?? 1e9) - (b.chg_pct ?? 1e9),
    name: (a, b) => a.name.localeCompare(b.name, 'ko'),
    close_desc: (a, b) => (b.close ?? -1) - (a.close ?? -1),
  };

  // ---------- 목록: 데스크톱 고밀도 표(D) + 모바일 카드(E). 같은 데이터로 둘 다 그리고 CSS로 하나만 보인다
  function listView() {
    let list = state.regime ? all.filter((s) => s.r === state.regime).map(asRow) : sum.changes;
    list = list.filter((c) => matchTP(c) && matchQ(c.name, c.ticker));
    if (SORTS[state.sort]) list = [...list].sort(SORTS[state.sort]);
    const label = state.regime ? `${REGIME[state.regime].ko} 종목` : '오늘 국면 전환·이벤트 종목';
    document.getElementById('list-h').textContent = `${label} (${list.length})`;
    document.getElementById('list-foot').textContent = state.regime
      ? '국면별 목록에는 오늘 이벤트가 없는 종목도 들어 있습니다. 행을 누르면 상세 진단으로 이동해요.'
      : '오늘 국면이 바뀌었거나 이벤트·패턴 상태가 바뀐 종목입니다. 열 제목을 누르면 정렬돼요.';
    if (!list.length) { box.innerHTML = '<div class="card empty">조건에 맞는 종목이 없습니다.</div>'; return; }

    const th = (key, label, cls = '') => {
      const on = state.sort === key || (key === 'chg_desc' && state.sort === 'chg_asc');
      const arrow = state.sort === 'chg_asc' && key === 'chg_desc' ? ' ↑' : on ? ' ↓' : '';
      return `<th class="${cls}" scope="col"${on ? ' aria-sort="descending"' : ''}>${key ? `<button type="button" data-sortkey="${key}">${label}${arrow}</button>` : label}</th>`;
    };
    const tags = (c) => `${(c.tags || []).map(tagHtml).join('')}${(c.patterns || []).map(patHtml).join('')}`;
    box.innerHTML = `
    <div class="card dtable-wrap">
      <table class="dtable">
        <thead><tr>${th('name', '종목')}${th('', '코드')}${th('regime', '국면')}${th('close_desc', '종가', 'r')}${th('chg_desc', '등락률', 'r')}${th('', '이벤트 · 패턴')}${th('', '한 줄')}${th('', '최근 60일', 'r')}</tr></thead>
        <tbody>${list.map((c) => `
          <tr data-href="stock.html?t=${c.ticker}">
            <td class="t-name"><a href="stock.html?t=${c.ticker}">${esc(c.name)}</a></td>
            <td class="t-code num">${c.ticker}</td>
            <td>${regimeMove(c.prev_regime, c.regime)}</td>
            <td class="r num t-price">${c.close != null ? won(c.close) : '–'}</td>
            <td class="r t-chg">${pct(c.chg_pct)}</td>
            <td class="t-tags">${tags(c) || '<span class="flat">—</span>'}</td>
            <td class="t-hl">${esc(c.headline || '')}</td>
            <td class="r">${sparkline(c.spark60, { w: 84, h: 24, v: sparkVar(c.regime, c.chg_pct) })}</td>
          </tr>`).join('')}</tbody>
      </table>
    </div>
    <div class="feed" role="list">${list.map((c) => `
      <a class="feed-card ph-${c.regime}" role="listitem" href="stock.html?t=${c.ticker}">
        <span class="feed-main">
          <span class="feed-name">${esc(c.name)}<span class="code num">${c.ticker}</span></span>
          <span class="feed-badge">${regimeMove(c.prev_regime, c.regime)}</span>
          <span class="feed-sentence">${esc(plainLine(c))}</span>
          ${tags(c) ? `<span class="feed-tags">${tags(c)}</span>` : ''}
        </span>
        <span class="feed-right">
          ${c.close != null ? `<span class="feed-price num">${won(c.close)}원</span>` : ''}
          <span class="feed-chg">${pct(c.chg_pct)}</span>
          ${sparkline(c.spark60, { w: 64, h: 24, v: sparkVar(c.regime, c.chg_pct) })}
        </span>
      </a>`).join('')}</div>`;
    box.querySelectorAll('[data-sortkey]').forEach((b) => b.addEventListener('click', () => {
      const k = b.dataset.sortkey;
      state.sort = k === 'chg_desc' && state.sort === 'chg_desc' ? 'chg_asc' : k;
      const sel = document.getElementById('sort');
      if ([...sel.options].some((o) => o.value === state.sort)) sel.value = state.sort;
      listView();
    }));
    box.querySelectorAll('tr[data-href]').forEach((tr) => tr.addEventListener('click', (e) => {
      if (!e.target.closest('a')) location.href = tr.dataset.href;
    }));
  }

  // ---------- 지도(B): 국면별 블록, 블록 너비 ∝ 종목 수. 오늘 바뀐 종목은 큰 타일, 나머지는 작은 타일
  function heatColor(c) {
    if (state.heat === 'phase') return { bg: `var(${REGIME[c.regime]?.v ?? '--ink-3'})`, dark: true };
    const v = c.chg_pct ?? 0, k = Math.min(1, Math.abs(v) / 5);
    const base = v > 0 ? '--up' : v < 0 ? '--down' : '--ink-3';
    const p = Math.round(18 + k * 82);
    return { bg: `color-mix(in srgb, var(${base}) ${p}%, var(--surface-2))`, dark: p >= 55 };
  }
  function mapView() {
    const rows = all.map(asRow);
    const shown = rows.filter((c) => matchQ(c.name, c.ticker));
    const dim = (c) => (state.tag || state.pattern) && !matchTP(c);
    const blocks = REGIME_ORDER.map((k) => ({ k, items: shown.filter((c) => c.regime === k) })).filter((b) => b.items.length && (!state.regime || b.k === state.regime));
    document.getElementById('list-h').textContent = `국면 지도 (${shown.length})`;
    document.getElementById('list-foot').textContent = '블록 너비는 국면별 종목 수에 비례합니다(시가총액 아님). 큰 타일은 오늘 국면 전환·이벤트가 있는 종목이고, 타일을 누르면 상세 진단으로 이동해요.';
    if (!blocks.length) { box.innerHTML = '<div class="card empty">조건에 맞는 종목이 없습니다.</div>'; return; }
    const sortIn = (a, b) => (byTicker.has(b.ticker) - byTicker.has(a.ticker)) || Math.abs(b.chg_pct ?? 0) - Math.abs(a.chg_pct ?? 0);
    box.innerHTML = `
    <div class="heat card">
      <div class="heat-map">${blocks.map((b) => `
        <section class="heat-block ph-${b.k}" style="flex-grow:${b.items.length}" aria-label="${REGIME[b.k].ko} ${b.items.length}종목">
          <h3 class="heat-head"><span>${REGIME[b.k].arrow} ${REGIME[b.k].ko}</span><span class="num">${b.items.length}</span></h3>
          <div class="heat-tiles">${[...b.items].sort(sortIn).map((c) => {
            const big = byTicker.has(c.ticker), col = heatColor(c);
            const title = `${c.name} ${c.ticker} · ${REGIME[c.regime]?.ko} · ${c.chg_pct == null ? '' : `${c.chg_pct > 0 ? '+' : ''}${c.chg_pct.toFixed(2)}%`}`;
            return `<a class="tile${big ? ' big' : ''}${col.dark ? ' on-dark' : ''}${dim(c) ? ' dim' : ''}" href="stock.html?t=${c.ticker}" style="background:${col.bg}" title="${esc(title)}" aria-label="${esc(title)}">${big ? `<span class="t-n">${esc(c.name)}</span><span class="t-c num">${c.chg_pct == null ? '' : `${c.chg_pct > 0 ? '+' : c.chg_pct < 0 ? '−' : ''}${Math.abs(c.chg_pct).toFixed(2)}%`}</span>` : ''}</a>`;
          }).join('')}</div>
        </section>`).join('')}
      </div>
      <div class="heat-legend">${state.heat === 'phase'
        ? REGIME_ORDER.map((k) => `<span class="ph-${k}"><i></i>${REGIME[k].ko}</span>`).join('')
        : '<span><i style="background:var(--down)"></i>−5% 이하</span><span><i style="background:var(--surface-2);border:1px solid var(--line)"></i>0%</span><span><i style="background:var(--up)"></i>+5% 이상</span>'}
        <span class="hl-note">면적 = 종목 수 · 큰 타일 = 오늘 바뀐 종목</span></div>
    </div>`;
  }

  function rows() {
    app.querySelectorAll('[data-view]').forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.view === state.view)));
    app.querySelectorAll('[data-heat]').forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.heat === state.heat)));
    app.querySelectorAll('[data-for]').forEach((el) => { el.hidden = el.dataset.for !== state.view; });
    box.dataset.view = state.view;
    (state.view === 'map' ? mapView : listView)();
  }

  const syncPressed = () => {
    app.querySelectorAll('.v2-phase').forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.regime === state.regime)));
    app.querySelectorAll('.dist-bar button').forEach((b) => b.classList.toggle('dim', !!state.regime && b.dataset.regime !== state.regime));
    app.querySelectorAll('[data-tag]').forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.tag === state.tag)));
    app.querySelectorAll('[data-pattern]').forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.pattern === state.pattern)));
  };
  const toggle = (key, val) => { state[key] = state[key] === val ? null : val; syncPressed(); rows(); };
  app.querySelectorAll('[data-regime]').forEach((b) => b.addEventListener('click', () => toggle('regime', b.dataset.regime)));
  app.querySelectorAll('[data-tag]').forEach((b) => b.addEventListener('click', () => toggle('tag', b.dataset.tag)));
  app.querySelectorAll('[data-pattern]').forEach((b) => b.addEventListener('click', () => toggle('pattern', b.dataset.pattern)));
  app.querySelectorAll('[data-view]').forEach((b) => b.addEventListener('click', () => {
    state.view = b.dataset.view; try { localStorage.setItem(VIEW_KEY, state.view); } catch {} rows();
  }));
  app.querySelectorAll('[data-heat]').forEach((b) => b.addEventListener('click', () => {
    state.heat = b.dataset.heat; try { localStorage.setItem(HEAT_KEY, state.heat); } catch {} rows();
  }));
  document.getElementById('lq').addEventListener('input', (e) => { state.q = e.target.value.trim(); rows(); });
  document.getElementById('sort').addEventListener('change', (e) => { state.sort = e.target.value; rows(); });
  if (new URLSearchParams(location.search).get('view') === 'map') state.view = 'map';
  rows();
}
