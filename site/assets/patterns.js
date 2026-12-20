import { getJSON, mountChrome, setMeta, fail, esc, longDate, sparkline, patternGlyph, regimeMove, pct, won, PATTERN, STATUS } from './common.js';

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
  const [data, idx] = await Promise.all([getJSON('patterns.json'), getJSON('stocks/index.json').catch(() => null)]);
  setMeta(data);
  render(data, new Map((idx?.stocks || []).map((s) => [s.t, s])));   // 현재가·전일 대비는 전체 종목 색인에서 붙인다
} catch (e) { fail(app, e); }

function render(data, quotes) {
  const P = data.patterns;
  const cnt = (k, s) => (P[k] || []).filter((x) => x.status === s && (s === 'FORMING' || x.today)).length;

  app.innerHTML = `
  <section class="hero">
    <div class="date-line"><span>${longDate(data.asof)} · 장 마감 기준</span></div>
    <h1>차트 패턴 탐색</h1>
  </section>
  <div class="pcards" role="group" aria-label="패턴 선택">
    ${Object.entries(PATTERN).map(([k, v]) => `
    <button type="button" class="pcard" data-p="${k}" aria-pressed="${k === state.pattern}">
      <strong>${v.ko}</strong>
      ${patternGlyph(k)}
      <span class="cnt"><span>형성 중 <b>${cnt(k, 'FORMING')}</b></span><span>새로 완성 <b>${cnt(k, 'CONFIRMED')}</b></span><span>새로 무효 <b>${cnt(k, 'INVALID')}</b></span></span>
    </button>`).join('')}
  </div>
  <div class="p-wide">
    <div class="list-tools" style="margin-top:6px">
      <h2 id="pl-h"></h2>
      <div class="seg" role="group" aria-label="상태">
        ${[['', '전체'], ['FORMING', '형성 중'], ['CONFIRMED', '완성'], ['INVALID', '무효']].map(([v, l]) => `<button type="button" data-s="${v}" aria-pressed="${v === state.status}">${l}</button>`).join('')}
      </div>
    </div>
    <div class="card stock-list">
      <div class="phead"><span>종목</span><span class="r">현재가</span><span>상태</span><span>차트</span><span class="r">넥라인까지</span><span class="r">형성 기간</span><span>현재 국면</span></div>
      <div id="rows"></div>
    </div>
  </div>
  <section class="card panel p-about" aria-labelledby="about-h">
    <h2 id="about-h">패턴 보는 법</h2>
    <p>패턴이 만들어지고 있거나 기준일에 완성·무효가 된 종목을 모았습니다. 완성은 모양이 확정됐다는 뜻일 뿐, 이후 주가 방향을 보장하지 않습니다. 목표가는 표시하지 않고 형태가 감지됐다는 사실만 보여 줍니다.</p>
    <ul class="p-kinds">${Object.values(PATTERN).map((v) => `<li><b>${v.ko}</b> ${v.sub}</li>`).join('')}</ul>
    <h3 id="rule-h"></h3><div class="panel-sub">수치 규칙 · ATR 단위</div>
    <ol class="rules" id="rules"></ol>
    <p class="small" style="margin:12px 0 0"><a href="guide.html#patterns">전체 판정 기준 보기</a></p>
  </section>`;


  // 기본 필터: 오늘 완성된 종목이 있으면 "완성", 없으면 "전체". 무효는 늘 맨 아래
  const autoStatus = () => {
    state.status = (P[state.pattern] || []).some((x) => x.today && x.status === 'CONFIRMED') ? 'CONFIRMED' : '';
    app.querySelectorAll('[data-s]').forEach((x) => x.setAttribute('aria-pressed', String(x.dataset.s === state.status)));
  };
  const draw = () => {
    const name = PATTERN[state.pattern].ko;
    let list = P[state.pattern] || [];
    if (state.status) list = list.filter((x) => x.status === state.status);
    const ord = { CONFIRMED: 0, FORMING: 1, INVALID: 2 };
    list = [...list].sort((a, b) => (ord[a.status] === 2) - (ord[b.status] === 2) || (b.today - a.today) || ord[a.status] - ord[b.status]);
    document.getElementById('pl-h').textContent = `${name} 종목 (${list.length})`;
    document.getElementById('rule-h').textContent = `${name} 판정 기준`;
    document.getElementById('rules').innerHTML = RULES[state.pattern].map((r) => `<li>${r}</li>`).join('');
    document.getElementById('rows').innerHTML = list.length ? list.map((x) => {
      const dist = x.neck_dist_pct == null ? (x.status === 'CONFIRMED' ? '돌파' : '–')
        : x.status === 'INVALID' ? '무효' : `${x.status === 'CONFIRMED' ? '돌파 ' : ''}${x.neck_dist_pct > 0 ? '+' : '−'}${Math.abs(x.neck_dist_pct).toFixed(1)}%`;
      const q = quotes.get(x.ticker);
      return `<a class="prow" href="stock.html?t=${x.ticker}">
        <span class="c-name s-name">${esc(x.name)}<span class="code">${x.ticker}</span></span>
        <span class="c-quote r num">${q?.cl != null ? `<b>${won(q.cl)}원</b>${pct(q.c, 2)}` : '–'}</span>
        <span class="c-st"><span class="st st-${x.status}">${x.today && x.status !== 'FORMING' ? '새로 ' : ''}${STATUS[x.status]}</span></span>
        <span class="c-spark">${sparkline(x.spark, { w: 260, h: 64, v: '--pattern' })}</span>
        <span class="c-dist r num">${dist}</span>
        <span class="c-days r num" style="color:var(--ink-2)">${x.days}일</span>
        <span class="c-badge">${regimeMove(x.prev_regime, x.regime)}</span></a>`;
    }).join('') : '<div class="empty">해당하는 종목이 없습니다.</div>';
  };

  app.querySelectorAll('[data-p]').forEach((b) => b.addEventListener('click', () => {
    state.pattern = b.dataset.p; history.replaceState(null, '', `#${state.pattern}`);
    app.querySelectorAll('[data-p]').forEach((x) => x.setAttribute('aria-pressed', String(x === b)));
    autoStatus();
    draw();
  }));
  app.querySelectorAll('[data-s]').forEach((b) => b.addEventListener('click', () => {
    state.status = b.dataset.s;
    app.querySelectorAll('[data-s]').forEach((x) => x.setAttribute('aria-pressed', String(x === b)));
    draw();
  }));
  autoStatus();
  draw();
}
