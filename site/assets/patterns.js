import { getJSON, mountChrome, setMeta, fail, esc, dot, sparkline, patternGlyph, regimeMove, PATTERN, STATUS } from './common.js';

mountChrome('patterns');
const app = document.getElementById('app');

const RULES = {
  DOUBLE_BOTTOM: ['앞서 5 ATR 이상 하락했을 것', '두 저점 높이 차이 1 ATR 이내, 간격 15~120거래일', '종가가 넥라인을 0.25 ATR 넘으면 완성', '낮은 저점을 0.5 ATR 넘게 이탈하거나 60거래일 안에 완성되지 않으면 무효'],
  DOUBLE_TOP: ['앞서 5 ATR 이상 상승했을 것', '두 고점 높이 차이 1 ATR 이내, 간격 15~120거래일', '종가가 넥라인을 0.25 ATR 밑돌면 완성', '높은 고점을 0.5 ATR 넘게 돌파하면 무효'],
  HEAD_SHOULDERS: ['왼쪽 어깨 전 상승 추세(60일선 기울기 > 0)', '머리가 두 어깨보다 1 ATR 이상 높고, 두 어깨 차이 1.5 ATR 이내', '종가가 넥라인을 0.25 ATR 밑돌면 완성', '종가가 머리 고점을 넘거나 40거래일 안에 완성되지 않으면 무효'],
  TRIANGLE: ['20~120거래일 동안 고점선은 내려가고 저점선은 올라감', '시작 폭 4 ATR 이상, 현재 폭은 시작의 50% 이하', '어느 한쪽 선을 0.25 ATR 넘게 벗어나면 완성(돌파·이탈)', '꼭짓점까지 75%를 지나도록 돌파가 없으면 무효'],
};
const hash = location.hash.slice(1);
const state = { pattern: PATTERN[hash] ? hash : 'DOUBLE_BOTTOM', status: '' };

try {
  const data = await getJSON('patterns.json');
  setMeta(data);
  render(data);
} catch (e) { fail(app, e); }

function render(data) {
  const P = data.patterns;
  const cnt = (k, s) => (P[k] || []).filter((x) => x.status === s && (s === 'FORMING' || x.today)).length;

  app.innerHTML = `
  <div class="page-head">
    <div class="eyebrow"><span>${dot(data.asof)} 장 마감 기준 · 일봉</span>${data.sample ? '<span class="badge-sample">샘플 데이터</span>' : ''}</div>
    <h1>패턴 탐색</h1>
    <p>차트 패턴이 만들어지고 있거나 오늘 완성·무효가 된 종목을 패턴별로 모았습니다.</p>
  </div>
  <div class="pcards" role="group" aria-label="패턴 선택">
    ${Object.entries(PATTERN).map(([k, v]) => `
    <button class="pcard" data-p="${k}" aria-pressed="${k === state.pattern}">
      <strong>${v.ko}</strong><span class="muted">${v.sub}</span>
      ${patternGlyph(k)}
      <span class="cnt"><span>형성 중 <b>${cnt(k, 'FORMING')}</b></span><span>오늘 완성 <b>${cnt(k, 'CONFIRMED')}</b></span><span>오늘 무효 <b>${cnt(k, 'INVALID')}</b></span></span>
    </button>`).join('')}
  </div>
  <div class="grid-main">
    <section class="card" aria-labelledby="pl-h">
      <div class="card-head"><h2 id="pl-h"></h2>
        <div class="filters" role="group" aria-label="상태">
          ${[['', '전체'], ['FORMING', '형성 중'], ['CONFIRMED', '완성'], ['INVALID', '무효']].map(([v, l]) => `<button class="fbtn" data-s="${v}" aria-pressed="${v === state.status}">${l}</button>`).join('')}
        </div></div>
      <div class="tbl-wrap"><table class="t">
        <thead><tr><th>종목</th><th>상태</th><th class="hide-sm">모양</th><th class="r">넥라인까지</th><th class="r">형성 기간</th><th>현재 국면</th></tr></thead>
        <tbody id="rows"></tbody></table></div>
    </section>
    <aside class="side">
      <section class="card"><h2 id="rule-h"></h2><ul class="rules" id="rules"></ul>
        <p class="small" style="margin:12px 0 0"><a href="guide.html#patterns">전체 분류 기준 보기</a></p></section>
      <div class="ad ad-300x250" data-ad-slot="patterns-side">광고 영역<br>300 × 250</div>
    </aside>
  </div>
  <p class="muted small" style="margin-top:16px">패턴의 완성은 모양이 확정됐다는 뜻이며 이후 주가 방향을 보장하지 않습니다. 목표가는 표시하지 않습니다.</p>`;

  const draw = () => {
    const name = PATTERN[state.pattern].ko;
    let list = P[state.pattern] || [];
    if (state.status) list = list.filter((x) => x.status === state.status);
    list = [...list].sort((a, b) => (b.today - a.today) || a.status.localeCompare(b.status));
    document.getElementById('pl-h').textContent = `${name} 종목 ${list.length}개`;
    document.getElementById('rule-h').textContent = `${name} 판정 기준`;
    document.getElementById('rules').innerHTML = RULES[state.pattern].map((r) => `<li>${r}</li>`).join('');
    document.getElementById('rows').innerHTML = list.length ? list.map((x) => {
      const dist = x.neck_dist_pct == null ? (x.status === 'CONFIRMED' ? '돌파' : '–')
        : x.status === 'INVALID' ? '무효' : `${x.status === 'CONFIRMED' ? '돌파 ' : ''}${x.neck_dist_pct > 0 ? '+' : ''}${x.neck_dist_pct.toFixed(1)}%`;
      return `<tr>
        <td class="nm"><a href="stock.html?t=${x.ticker}">${esc(x.name)}</a><small>${x.ticker}</small></td>
        <td><span class="st st-${x.status}">${x.today && x.status !== 'FORMING' ? '오늘 ' : ''}${STATUS[x.status]}</span></td>
        <td class="hide-sm">${sparkline(x.spark, { w: 110, h: 30, color: '#5B3FA8' })}</td>
        <td class="r num">${dist}</td>
        <td class="r num">${x.days}일</td>
        <td class="rg">${regimeMove(x.prev_regime, x.regime)}</td></tr>`;
    }).join('') : '<tr><td colspan="6" class="empty">해당하는 종목이 없습니다.</td></tr>';
  };

  app.querySelectorAll('[data-p]').forEach((b) => b.addEventListener('click', () => {
    state.pattern = b.dataset.p; history.replaceState(null, '', `#${state.pattern}`);
    app.querySelectorAll('[data-p]').forEach((x) => x.setAttribute('aria-pressed', String(x === b)));
    draw();
  }));
  app.querySelectorAll('[data-s]').forEach((b) => b.addEventListener('click', () => {
    state.status = b.dataset.s;
    app.querySelectorAll('[data-s]').forEach((x) => x.setAttribute('aria-pressed', String(x === b)));
    draw();
  }));
  draw();
}
