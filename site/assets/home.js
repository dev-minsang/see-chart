import { getJSON, mountChrome, setMeta, fail, esc, dot, pct, rchip, regimeMove, tagHtml, patHtml, sparkline,
  REGIME, REGIME_ORDER, TAG, PATTERN } from './common.js';

mountChrome('home');
const app = document.getElementById('app');
const state = { regime: null, tag: null, pattern: null };

try {
  const [sum, idx] = await Promise.all([getJSON('summary.json'), getJSON('stocks/index.json')]);
  setMeta(sum);
  render(sum, idx.stocks);
} catch (e) { fail(app, e); }

function render(sum, all) {
  const total = sum.universe;
  const share = (k) => total ? Math.round((sum.regime_counts[k] || 0) / total * 100) : 0;
  const patTotal = (k) => Object.values(sum.pattern_counts[k] || {}).reduce((a, b) => a + b, 0);

  app.innerHTML = `
  <div class="page-head">
    <div class="eyebrow"><span>${dot(sum.asof)} 장 마감 기준 · 일봉</span>${sum.sample ? '<span class="badge-sample">샘플 데이터</span>' : ''}</div>
    <h1>오늘 국면이 바뀐 종목 ${sum.regime_changed}개</h1>
    <p>코스피 보통주 ${total.toLocaleString()}종목의 일봉을 국면·이벤트·패턴으로 분류했습니다.</p>
  </div>

  <section class="card" aria-labelledby="dist-h">
    <div class="card-head"><h2 id="dist-h">국면 분포</h2><span class="muted small">카드를 누르면 해당 국면 종목만 봅니다</span></div>
    <div class="dist">${REGIME_ORDER.map((k) => `
      <a href="#" data-regime="${k}" aria-pressed="false">
        ${rchip(k)}
        <div class="bar"><i style="width:${share(k)}%;background:${REGIME[k].color}"></i></div>
        <strong class="num">${(sum.regime_counts[k] || 0).toLocaleString()}</strong> <span class="muted small">종목 · ${share(k)}%</span>
      </a>`).join('')}
    </div>
  </section>

  <div class="grid-main" style="margin-top:20px">
    <div>
      <section class="card" aria-labelledby="list-h">
        <div class="card-head"><h2 id="list-h">오늘 국면 전환·이벤트 종목</h2><span id="list-n" class="muted small"></span></div>
        <div class="filters" style="margin-bottom:8px"><span class="lbl">이벤트</span>
          <button class="fbtn" data-tag="" aria-pressed="true">전체</button>
          ${Object.entries(TAG).map(([k, v]) => `<button class="fbtn" data-tag="${k}" aria-pressed="false">${v}<span class="n">${sum.tag_counts[k] || 0}</span></button>`).join('')}
        </div>
        <div class="filters" style="margin-bottom:14px"><span class="lbl">패턴</span>
          ${Object.entries(PATTERN).map(([k, v]) => `<button class="fbtn" data-pattern="${k}" aria-pressed="false">${v.ko}<span class="n">${patTotal(k)}</span></button>`).join('')}
          <a href="patterns.html" class="small" style="margin-left:6px">패턴 탐색 →</a>
        </div>
        <div class="tbl-wrap"><table class="t">
          <thead><tr><th>종목</th><th>국면</th><th>태그</th><th class="hide-sm">60일 흐름</th><th class="r">등락률</th><th class="hide-sm">한 줄 해설</th></tr></thead>
          <tbody id="rows"></tbody>
        </table></div>
      </section>
    </div>
    <aside class="side">
      ${sum.featured ? `
      <section class="card ai" aria-labelledby="ai-h">
        <div class="lbl">AI 해설 · ${esc(sum.featured.name)}</div>
        <h3 id="ai-h">${esc(sum.featured.title)}</h3>
        <p>${esc(sum.featured.body)}</p>
        <p style="margin-top:12px"><a href="stock.html?t=${sum.featured.ticker}">차트와 근거 지표 보기 →</a></p>
      </section>` : ''}
      <div class="ad ad-300x250" data-ad-slot="home-side">광고 영역<br>300 × 250</div>
    </aside>
  </div>`;

  const changes = sum.changes;
  const byTicker = new Map(changes.map((c) => [c.ticker, c]));
  const rowsEl = document.getElementById('rows'), nEl = document.getElementById('list-n');

  function rows() {
    let list;
    if (state.regime) {
      list = all.filter((s) => s.r === state.regime).map((s) => byTicker.get(s.t) || { ticker: s.t, name: s.n, regime: s.r, prev_regime: s.r, chg_pct: s.c, tags: [], patterns: [] });
    } else list = changes;
    if (state.tag) list = list.filter((c) => c.tags?.includes(state.tag));
    if (state.pattern) list = list.filter((c) => c.patterns?.some((p) => p.pattern === state.pattern));
    nEl.textContent = `${list.length}종목${state.regime ? ` · ${REGIME[state.regime].ko}` : ''}`;
    rowsEl.innerHTML = list.length ? list.map((c) => {
      const col = c.chg_pct > 0 ? '#D0222F' : c.chg_pct < 0 ? '#1D5FD1' : '#7A8494';
      return `<tr>
        <td class="nm"><a href="stock.html?t=${c.ticker}">${esc(c.name)}</a><small>${c.ticker}</small></td>
        <td class="rg">${regimeMove(c.prev_regime, c.regime)}</td>
        <td>${(c.tags || []).map(tagHtml).join('')}${(c.patterns || []).map(patHtml).join('')}</td>
        <td class="hide-sm">${sparkline(c.spark60, { color: col })}</td>
        <td class="r">${pct(c.chg_pct)}</td>
        <td class="hl hide-sm">${esc(c.headline || '')}</td></tr>`;
    }).join('') : '<tr><td colspan="6" class="empty">조건에 맞는 종목이 없습니다.</td></tr>';
  }

  app.querySelectorAll('[data-regime]').forEach((a) => a.addEventListener('click', (e) => {
    e.preventDefault();
    state.regime = state.regime === a.dataset.regime ? null : a.dataset.regime;
    app.querySelectorAll('[data-regime]').forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.regime === state.regime)));
    rows();
  }));
  const press = (attr, key) => app.querySelectorAll(`[data-${attr}]`).forEach((b) => b.addEventListener('click', () => {
    const v = b.dataset[attr] || null;
    state[key] = state[key] === v && attr === 'pattern' ? null : v;
    app.querySelectorAll(`[data-${attr}]`).forEach((x) => x.setAttribute('aria-pressed', String((x.dataset[attr] || null) === state[key])));
    rows();
  }));
  press('tag', 'tag'); press('pattern', 'pattern');
  rows();
}
