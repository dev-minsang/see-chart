// 전체 종목: 코스피 보통주 전체를 국면·이벤트·국면 기간으로 거르는 목록과 국면 지도.
// 기본 정렬은 시가총액 큰 순(규모 순이라 추천·순위로 읽히지 않음). 등락률 순위는 두지 않는다.
import { getJSON, mountChrome, setMeta, fail, esc, won, pct, badge, tagHtml, daysText, getWatch, starButton, bindStars,
  REGIME, REGIME_ORDER, TAG } from './common.js';

mountChrome('stocks');
const app = document.getElementById('app');
const PAGE = 100;
const qs = new URLSearchParams(location.search);
const pick = (v, ok, d) => (ok.includes(v) ? v : d);
const state = {
  regime: pick(qs.get('regime'), REGIME_ORDER, ''),
  ev: qs.get('ev') || '',
  days: pick(qs.get('days'), ['', '1', '5', '20', '60+'], ''),
  sort: pick(qs.get('sort'), ['cap', 'new', 'old', 'name', 'p52'], 'cap'),
  view: pick(qs.get('view'), ['list', 'map'], 'list'),
  mine: qs.get('mine') === '1',
  shown: PAGE,
};

function syncUrl() {
  const p = new URLSearchParams();
  if (state.regime) p.set('regime', state.regime);
  if (state.ev) p.set('ev', state.ev);
  if (state.days) p.set('days', state.days);
  if (state.sort !== 'cap') p.set('sort', state.sort);
  if (state.view !== 'list') p.set('view', state.view);
  if (state.mine) p.set('mine', '1');
  history.replaceState(null, '', `${location.pathname}${p.toString() ? `?${p}` : ''}`);
}

// 시가총액(억 원) → "523.4조", "8,412억"
const capText = (v) => v == null ? '' : v >= 1e6 ? `${Math.round(v / 1e4).toLocaleString()}조`
  : v >= 1e4 ? `${(v / 1e4).toFixed(1)}조` : `${v.toLocaleString()}억`;

// 52주 저점~고점 사이 현재 위치를 가로 막대 하나로 그린다(유닛 차트)
const p52bar = (v) => v == null ? '<span class="flat">–</span>'
  : `<span class="p52" title="52주 저점 0 ~ 고점 100 중 ${v.toFixed(0)}"><i style="left:${v}%"></i></span><span class="p52-n num">${v.toFixed(0)}</span>`;

function render(sum, all) {
  const tagKeys = Object.keys(TAG).filter((k) => all.some((s) => s.tg?.includes(k)));
  const count = (k) => all.filter((s) => s.r === k).length;

  app.innerHTML = `
  <section class="page-head">
    <h1>전체 종목</h1>
    <p>코스피 보통주 ${all.length.toLocaleString()}종목의 현재 국면입니다. 기본 정렬은 시가총액 큰 순이고, 추천 순서가 아닙니다.</p>
  </section>

  <div class="regime-tabs" role="group" aria-label="국면">
    <button type="button" data-regime="" aria-pressed="${!state.regime}">전체<span class="num">${all.length}</span></button>
    ${REGIME_ORDER.map((k) => `<button type="button" class="ph-${k}" data-regime="${k}" aria-pressed="${state.regime === k}"><i></i>${REGIME[k].ko}<span class="num">${count(k)}</span></button>`).join('')}
  </div>

  <div class="filters">
    <label><span>이벤트</span><select id="f-ev"><option value="">전체</option><option value="any">이벤트 있는 종목</option>${tagKeys.map((k) => `<option value="${k}">${TAG[k]}</option>`).join('')}</select></label>
    <label><span>국면 기간</span><select id="f-days"><option value="">전체</option><option value="1">전환 첫날</option><option value="5">5거래일 이내</option><option value="20">20거래일 이내</option><option value="60+">60거래일 넘게</option></select></label>
    <label><span>정렬</span><select id="f-sort"><option value="cap">시가총액 큰 순</option><option value="new">국면이 막 바뀐 순</option><option value="old">국면이 오래된 순</option><option value="p52">52주 위치 높은 순</option><option value="name">이름 순</option></select></label>
    <label class="chk"><input type="checkbox" id="f-mine"${state.mine ? ' checked' : ''}><span>내 종목만</span></label>
    <div class="seg" role="group" aria-label="보기 방식" style="margin-left:auto">
      <button type="button" data-view="list" aria-pressed="${state.view === 'list'}">목록</button>
      <button type="button" data-view="map" aria-pressed="${state.view === 'map'}">국면 지도</button>
    </div>
  </div>
  <div id="out"></div>
  <p class="list-foot" id="foot"></p>`;

  document.getElementById('f-ev').value = state.ev;
  document.getElementById('f-days').value = state.days;
  document.getElementById('f-sort').value = state.sort;
  const out = document.getElementById('out');

  function filtered() {
    const watch = new Set(getWatch());
    let list = all;
    if (state.regime) list = list.filter((s) => s.r === state.regime);
    if (state.ev === 'any') list = list.filter((s) => s.tg?.length);
    else if (state.ev) list = list.filter((s) => s.tg?.includes(state.ev));
    if (state.days === '1') list = list.filter((s) => s.d != null && s.d <= 1);
    if (state.days === '5') list = list.filter((s) => s.d != null && s.d <= 5);
    if (state.days === '20') list = list.filter((s) => s.d != null && s.d <= 20);
    if (state.days === '60+') list = list.filter((s) => s.d != null && s.d > 60);
    if (state.mine) list = list.filter((s) => watch.has(s.t));
    const S = {
      cap: (a, b) => (b.mc ?? -1) - (a.mc ?? -1) || a.n.localeCompare(b.n, 'ko'),
      new: (a, b) => (a.d ?? 1e9) - (b.d ?? 1e9) || a.n.localeCompare(b.n, 'ko'),
      old: (a, b) => (b.d ?? -1) - (a.d ?? -1) || a.n.localeCompare(b.n, 'ko'),
      p52: (a, b) => (b.p52 ?? -1) - (a.p52 ?? -1),
      name: (a, b) => a.n.localeCompare(b.n, 'ko'),
    }[state.sort];
    return [...list].sort(S);
  }

  function listView(list) {
    const rows = list.slice(0, state.shown);
    out.innerHTML = list.length ? `<div class="card stock-list all-list">
      <div class="all-head"><span>종목</span><span>국면</span><span class="r">국면 기간</span><span class="r">시가총액</span><span class="r">종가</span><span class="r">등락률</span><span>52주 위치</span><span>이벤트</span><span></span></div>
      ${rows.map((s) => `<a class="all-row" href="stock.html?t=${s.t}">
        <span class="c-name s-name">${esc(s.n)}<span class="code">${s.t}</span></span>
        <span class="c-badge">${badge(s.r)}</span>
        <span class="c-days r num${s.d === 1 ? ' fresh' : ''}">${daysText(s.d)}</span>
        <span class="c-cap r num">${capText(s.mc)}</span>
        <span class="c-price s-price num">${s.cl != null ? `${won(s.cl)}원` : ''}</span>
        <span class="c-chg s-chg">${pct(s.c)}</span>
        <span class="c-p52">${p52bar(s.p52)}</span>
        <span class="c-tags s-tags">${(s.tg || []).map(tagHtml).join('')}</span>
        <span class="c-star">${starButton(s.t, s.n)}</span>
      </a>`).join('')}
    </div>${list.length > state.shown ? `<button type="button" class="more-btn" id="more">${(list.length - state.shown).toLocaleString()}종목 더 보기</button>` : ''}`
      : `<div class="card empty">${state.mine && !getWatch().length ? '아직 담은 종목이 없습니다. 목록의 별을 누르면 내 종목에 담깁니다.' : '조건에 맞는 종목이 없습니다. 거르는 조건을 줄여 보십시오.'}</div>`;
    document.getElementById('foot').textContent = '국면 기간은 지금 국면이 이어진 거래일 수입니다. 52주 위치는 최근 1년 저점을 0, 고점을 100으로 둔 현재 종가 위치입니다.';
    document.getElementById('more')?.addEventListener('click', () => { state.shown += PAGE * 3; draw(); });
  }

  // 국면 지도: 국면별 블록 너비가 종목 수에 비례, 타일 하나가 한 종목. 막 바뀐 종목(5거래일 이내)은 진하게
  function mapView(list) {
    const blocks = REGIME_ORDER.map((k) => ({ k, items: list.filter((s) => s.r === k) })).filter((b) => b.items.length);
    out.innerHTML = blocks.length ? `<div class="card heat">
      <div class="heat-map">${blocks.map((b) => `
        <section class="heat-block ph-${b.k}" style="flex-grow:${b.items.length}" aria-label="${REGIME[b.k].ko} ${b.items.length}종목">
          <h3 class="heat-head"><span>${REGIME[b.k].arrow} ${REGIME[b.k].ko}</span><span class="num">${b.items.length}</span></h3>
          <div class="heat-tiles">${b.items.map((s) => {
            const title = `${s.n} ${s.t} · ${REGIME[s.r].ko} ${daysText(s.d)}`;
            return `<a class="tile${s.d != null && s.d <= 5 ? ' fresh' : ''}" href="stock.html?t=${s.t}" title="${esc(title)}" aria-label="${esc(title)}"></a>`;
          }).join('')}</div>
        </section>`).join('')}
      </div>
      <div class="heat-legend"><span><i class="lg-fresh"></i>국면이 바뀐 지 5거래일 이내</span><span><i class="lg-old"></i>그보다 오래됨</span><span class="hl-note">블록 너비 = 종목 수(시가총액 아님) · 타일을 누르면 종목 진단</span></div>
    </div>` : '<div class="card empty">조건에 맞는 종목이 없습니다.</div>';
    document.getElementById('foot').textContent = '';
  }

  function draw() {
    syncUrl();
    app.querySelectorAll('[data-regime]').forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.regime === state.regime)));
    app.querySelectorAll('[data-view]').forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.view === state.view)));
    document.getElementById('f-sort').disabled = state.view === 'map';
    const list = filtered();
    (state.view === 'map' ? mapView : listView)(list);
  }

  const reset = () => { state.shown = PAGE; draw(); };
  app.querySelectorAll('[data-regime]').forEach((b) => b.addEventListener('click', () => { state.regime = b.dataset.regime; reset(); }));
  app.querySelectorAll('[data-view]').forEach((b) => b.addEventListener('click', () => { state.view = b.dataset.view; reset(); }));
  document.getElementById('f-ev').addEventListener('change', (e) => { state.ev = e.target.value; reset(); });
  document.getElementById('f-days').addEventListener('change', (e) => { state.days = e.target.value; reset(); });
  document.getElementById('f-sort').addEventListener('change', (e) => { state.sort = e.target.value; reset(); });
  document.getElementById('f-mine').addEventListener('change', (e) => { state.mine = e.target.checked; reset(); });
  bindStars(out, () => { if (state.mine) draw(); });
  draw();
}

try {
  const [sum, idx] = await Promise.all([getJSON('summary.json'), getJSON('stocks/index.json')]);
  setMeta(sum);
  render(sum, idx.stocks.filter((s) => s.r !== 'NA'));
} catch (e) { fail(app, e); }
