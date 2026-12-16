import { getJSON, mountChrome, setMeta, fail, esc, longDate, won, pct, badge, regimeMove, tagHtml, patHtml, sparkline, sparkVar,
  REGIME, REGIME_ORDER, TAG, HOT_TAGS, PATTERN, ICON_SEARCH } from './common.js';

mountChrome('home');
const app = document.getElementById('app');
const state = { regime: null, tag: null, pattern: null, q: '', sort: 'default' };

try {
  const [sum, idx] = await Promise.all([getJSON('summary.json'), getJSON('stocks/index.json')]);
  setMeta(sum);
  render(sum, idx.stocks);
} catch (e) { fail(app, e); }

function render(sum, all) {
  const total = sum.universe;
  const cnt = (k) => sum.regime_counts[k] || 0;
  const share = (k) => total ? (cnt(k) / total * 100) : 0;
  const top = [...REGIME_ORDER].sort((a, b) => cnt(b) - cnt(a))[0];
  const patTotal = (k) => Object.values(sum.pattern_counts[k] || {}).reduce((a, b) => a + b, 0);
  const tagKeys = Object.keys(TAG).filter((k) => sum.tag_counts[k] > 0).sort((a, b) => sum.tag_counts[b] - sum.tag_counts[a]);
  const patKeys = Object.keys(PATTERN).filter((k) => patTotal(k) > 0);

  app.innerHTML = `
  <section class="hero">
    <div class="date-line"><span>${longDate(sum.asof)} · 장 마감 기준</span><span class="tag">예측·추천 아님 · 국면 진단만</span></div>
    <h1>오늘 코스피는 <span class="hl" style="--hl:var(${REGIME[top].v})">${REGIME[top].ko}</span> 종목이 가장 많아요.</h1>
    <p class="lede">보통주 ${total.toLocaleString()}종목의 일봉을 수치 규칙으로 분류했습니다. 오늘 국면이 바뀐 종목은 ${sum.regime_changed}개예요. 국면을 누르면 그 국면의 종목만 모아 볼 수 있고, 종목을 누르면 판정 근거와 해설을 볼 수 있어요.</p>
  </section>

  <div class="card dist">
    <div class="dist-head"><strong>국면 분포</strong><span>보통주 ${total.toLocaleString()}종목 · 우선주·스팩·ETF·상장 120일 미만 제외</span></div>
    <div class="dist-bar" role="group" aria-label="국면 분포">
      ${REGIME_ORDER.filter((k) => cnt(k)).map((k) => `<button type="button" class="ph-${k}" data-regime="${k}" style="width:${share(k)}%" aria-label="${REGIME[k].ko} ${cnt(k)}종목" title="${REGIME[k].ko} ${cnt(k)}종목"><span class="dl">${REGIME[k].ko}</span> ${cnt(k)}</button>`).join('')}
    </div>
    <div class="dist-legend">${REGIME_ORDER.map((k) => `<span class="ph-${k}"><i></i>${REGIME[k].ko} <b class="num">${share(k).toFixed(1)}%</b></span>`).join('')}</div>
  </div>

  <div class="phase-grid">
    ${REGIME_ORDER.map((k) => `
    <button type="button" class="phase-card ph-${k}" data-regime="${k}" aria-pressed="false">
      <div class="pc-name">${REGIME[k].arrow} ${REGIME[k].ko}</div>
      <div class="pc-count num">${cnt(k).toLocaleString()}<small>종목 · ${share(k).toFixed(1)}%</small></div>
      <div class="pc-desc">${REGIME[k].desc}</div>
    </button>`).join('')}
  </div>

  <div class="chips" style="margin:20px 0 4px">
    <span class="lbl">오늘의 이벤트</span>
    ${tagKeys.map((k) => `<button type="button" class="tag${HOT_TAGS.has(k) ? ' hot' : ''}" data-tag="${k}" aria-pressed="false">${TAG[k]}<span class="cnt">${sum.tag_counts[k]}</span></button>`).join('') || '<span class="small muted">오늘은 이벤트 태그가 없어요</span>'}
  </div>
  ${patKeys.length ? `<div class="chips" style="margin:8px 0 4px">
    <span class="lbl">패턴</span>
    ${patKeys.map((k) => `<button type="button" class="tag pat" data-pattern="${k}" aria-pressed="false">${PATTERN[k].ko}<span class="cnt">${patTotal(k)}</span></button>`).join('')}
    <a href="patterns.html" class="small" style="margin-left:4px">패턴 탐색 →</a>
  </div>` : ''}

  <div class="list-tools">
    <h2 id="list-h"></h2>
    <div class="lsearch">${ICON_SEARCH}<label for="lq" class="sr">목록에서 종목 찾기</label><input id="lq" type="search" placeholder="종목명 검색" autocomplete="off"></div>
    <label for="sort" class="sr">정렬</label>
    <select id="sort"><option value="default">국면 전환 먼저</option><option value="regime">국면 순</option><option value="chg_desc">등락률 높은 순</option><option value="chg_asc">등락률 낮은 순</option><option value="name">이름 순</option></select>
  </div>
  <div class="card stock-list">
    <div class="stock-head"><span>종목</span><span>국면</span><span class="r">종가</span><span class="r">등락률</span><span>이벤트 · 패턴</span><span>한 줄 해설</span><span class="r">최근 60일</span></div>
    <div id="rows"></div>
  </div>
  <p class="list-foot" id="list-foot"></p>`;

  const byTicker = new Map(sum.changes.map((c) => [c.ticker, c]));
  const rowsEl = document.getElementById('rows');
  const order = Object.fromEntries(REGIME_ORDER.map((k, i) => [k, i]));

  function rows() {
    let list = state.regime
      ? all.filter((s) => s.r === state.regime).map((s) => byTicker.get(s.t) || { ticker: s.t, name: s.n, regime: s.r, prev_regime: s.r, chg_pct: s.c, close: null, tags: [], patterns: [] })
      : sum.changes;
    if (state.tag) list = list.filter((c) => c.tags?.includes(state.tag));
    if (state.pattern) list = list.filter((c) => c.patterns?.some((p) => p.pattern === state.pattern));
    if (state.q) list = list.filter((c) => c.name.includes(state.q) || c.ticker.startsWith(state.q));
    const S = {
      regime: (a, b) => order[a.regime] - order[b.regime] || (b.chg_pct ?? 0) - (a.chg_pct ?? 0),
      chg_desc: (a, b) => (b.chg_pct ?? -1e9) - (a.chg_pct ?? -1e9),
      chg_asc: (a, b) => (a.chg_pct ?? 1e9) - (b.chg_pct ?? 1e9),
      name: (a, b) => a.name.localeCompare(b.name, 'ko'),
    }[state.sort];
    if (S) list = [...list].sort(S);

    const label = state.regime ? `${REGIME[state.regime].ko} 종목` : '오늘 국면 전환·이벤트 종목';
    document.getElementById('list-h').textContent = `${label} (${list.length})`;
    document.getElementById('list-foot').textContent = state.regime
      ? '국면별 목록에는 오늘 이벤트가 없는 종목도 들어 있습니다. 행을 누르면 상세 진단으로 이동해요.'
      : '오늘 국면이 바뀌었거나 이벤트·패턴 상태가 바뀐 종목입니다. 위의 국면 카드를 누르면 그 국면 전체를 볼 수 있어요.';
    rowsEl.innerHTML = list.length ? list.map((c) => `
      <a class="stock-row" href="stock.html?t=${c.ticker}">
        <span class="c-name s-name">${esc(c.name)}<span class="code">${c.ticker}</span></span>
        <span class="c-badge">${regimeMove(c.prev_regime, c.regime)}</span>
        <span class="c-price s-price num">${c.close != null ? `${won(c.close)}원` : ''}</span>
        <span class="c-chg s-chg">${pct(c.chg_pct)}</span>
        <span class="c-tags s-tags">${(c.tags || []).map(tagHtml).join('')}${(c.patterns || []).map(patHtml).join('')}${!(c.tags?.length || c.patterns?.length) ? '<span class="flat">—</span>' : ''}</span>
        <span class="c-hl s-hl">${esc(c.headline || '')}</span>
        <span class="c-spark">${sparkline(c.spark60, { v: sparkVar(c.regime, c.chg_pct) })}</span>
      </a>`).join('') : '<div class="empty">조건에 맞는 종목이 없습니다.</div>';
  }

  const syncPressed = () => {
    app.querySelectorAll('.phase-card').forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.regime === state.regime)));
    app.querySelectorAll('.dist-bar button').forEach((b) => b.classList.toggle('dim', !!state.regime && b.dataset.regime !== state.regime));
    app.querySelectorAll('[data-tag]').forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.tag === state.tag)));
    app.querySelectorAll('[data-pattern]').forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.pattern === state.pattern)));
  };
  const toggle = (key, val) => { state[key] = state[key] === val ? null : val; syncPressed(); rows(); };
  app.querySelectorAll('[data-regime]').forEach((b) => b.addEventListener('click', () => toggle('regime', b.dataset.regime)));
  app.querySelectorAll('[data-tag]').forEach((b) => b.addEventListener('click', () => toggle('tag', b.dataset.tag)));
  app.querySelectorAll('[data-pattern]').forEach((b) => b.addEventListener('click', () => toggle('pattern', b.dataset.pattern)));
  document.getElementById('lq').addEventListener('input', (e) => { state.q = e.target.value.trim(); rows(); });
  document.getElementById('sort').addEventListener('change', (e) => { state.sort = e.target.value; rows(); });
  rows();
}
