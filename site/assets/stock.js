import { getJSON, mountChrome, setMeta, fail, esc, dot, md, won, pct, rchip, tagHtml, REGIME, TAG, PATTERN, STATUS } from './common.js';
import { CandleChart } from './chart.js';

mountChrome('stock');
const app = document.getElementById('app');
const ticker = new URLSearchParams(location.search).get('t') || '';

if (!/^\d{6}$/.test(ticker)) {
  app.innerHTML = '<div class="card empty">종목 코드가 없습니다. 위 검색창에서 종목을 찾아 주세요.</div>';
} else {
  try {
    const s = await getJSON(`stocks/${ticker}.json`);
    setMeta(s);
    document.title = `${s.name} 국면 진단 · 차트결`;
    render(s);
  } catch (e) { fail(app, e); }
}

function render(s) {
  const r = s.regime, ind = s.indicators;
  const pats = s.patterns || [];
  const fmt = (v, d = 1) => v == null ? '–' : Number(v).toFixed(d);
  const sign = (v, d = 2) => v == null ? '–' : `${v > 0 ? '+' : ''}${Number(v).toFixed(d)}`;

  const evidence = [
    ['이동평균 배열', maOrder(s.last.close, ind), maNote(s.last.close, ind)],
    ['60일선 기울기', `${sign(ind.slope60)} ATR / 20일`, ind.slope60 >= 1 ? '대세 상승 진입 기준(+1.0) 이상' : ind.slope60 <= -1 ? '대세 하락 진입 기준(−1.0) 이하' : '대세 국면 기준(±1.0) 안쪽'],
    ['ADX(14)', fmt(ind.adx14), ind.adx14 >= 25 ? '추세 강함 (진입 기준 25 이상)' : ind.adx14 < 20 ? '추세 약함 (20 미만)' : '중간 (20~25)'],
    ['ATR(14)', `${won(ind.atr14)}원 (${fmt(ind.atr_pct, 2)}%)`, '임계값의 기본 단위'],
    ['거래량비', `${fmt(ind.vol_ratio, 2)}배`, ind.vol_ratio >= 5 ? '거래량 폭증 기준(5배) 이상' : ind.vol_ratio < 0.8 ? '평소보다 적음' : '평소 수준'],
    ['52주 범위', `${won(ind.lo250)} ~ ${won(ind.hi250)}`, '직전 250거래일 저가·고가 (오늘 제외)'],
    ...pats.filter((p) => p.neck_dist_pct != null).map((p) => [`${PATTERN[p.pattern].ko} 넥라인까지`, `${sign(p.neck_dist_pct, 1)}%`, `넥라인 ${won(p.neckline)}원 · ${STATUS[p.status]}`]),
    ['현재 국면 시작', r.since ? dot(r.since) : '–', r.candidate ? `${REGIME[r.candidate]?.ko} 전환 후보 확인 중` : '3거래일 연속 충족으로 확정'],
  ];

  app.innerHTML = `
  <p class="small" style="margin:0 0 12px"><a href="index.html">← 오늘의 국면</a></p>
  <div class="stock-head">
    <div><h1>${esc(s.name)}</h1><div class="code small">${s.ticker} · 코스피</div></div>
    <div class="price num">${won(s.last.close)}원</div>
    <div style="font-size:18px;font-weight:600">${pct(s.last.chg_pct, 2)}</div>
    ${s.sample ? '<span class="badge-sample">샘플 데이터</span>' : ''}
  </div>
  <div class="chips">
    <span class="muted small" style="align-self:center">국면</span>${rchip(r.code)}
    ${r.changed_today ? `<span class="tag">오늘 ${REGIME[r.prev]?.ko}에서 전환</span>` : r.since ? `<span class="tag">${dot(r.since)}부터</span>` : ''}
    ${r.candidate ? `<span class="tag">${REGIME[r.candidate]?.ko} 전환 후보</span>` : ''}
    ${(s.tags_today || []).map(tagHtml).join('')}
    ${pats.map((p) => `<span class="tag pat">${PATTERN[p.pattern].ko} ${STATUS[p.status]}</span>`).join('')}
  </div>

  <div class="grid-main">
    <div>
      <section class="card" aria-labelledby="ch-h">
        <div class="card-head"><h2 id="ch-h">일봉 차트</h2>
          <div class="seg" role="group" aria-label="기간">
            ${[['60', '3개월'], ['120', '6개월'], ['250', '1년'], ['all', '전체']].map(([v, l]) => `<button data-range="${v}" aria-pressed="${v === '120'}">${l}</button>`).join('')}
          </div></div>
        <div class="chart-box" id="chart"></div>
        <div class="legend">
          <span><i style="background:#F0A020"></i>20일선</span><span><i style="background:#2E9E6A"></i>60일선</span><span><i style="background:#8B5CF6"></i>120일선</span>
          ${pats.length ? '<span><i style="background:#5B3FA8"></i>패턴·넥라인</span>' : ''}
          <span class="muted">배경색과 아래 띠: 그날의 국면</span>
          ${Object.entries(REGIME).filter(([k]) => k !== 'NA').map(([k, v]) => `<span><i class="box" style="background:${v.color}"></i>${v.ko}</span>`).join('')}
        </div>
      </section>

      ${s.commentary ? `
      <section class="card ai" aria-labelledby="ai-h">
        <div class="lbl">AI 해설 · ${md(s.commentary.date)} 장 마감 기준${s.commentary.source === 'template' ? ' · 샘플 문장' : ''}</div>
        <h3 id="ai-h">${esc(s.commentary.title)}</h3>
        <p>${esc(s.commentary.body)}</p>
        <div class="facts">${factChips(s.commentary.facts)}</div>
      </section>` : `
      <section class="card ai"><div class="lbl">AI 해설</div><p class="muted" style="margin-top:8px">오늘은 국면 전환이나 패턴 완성이 없어 새 해설을 만들지 않았습니다.</p></section>`}

      <section class="card" aria-labelledby="ev-h">
        <div class="card-head"><h2 id="ev-h">판정 근거 지표</h2><a class="small" href="guide.html">분류 기준 보기</a></div>
        <div class="tbl-wrap"><table class="t">
          <thead><tr><th>지표</th><th>값</th><th>판정</th></tr></thead>
          <tbody>${evidence.map(([a, b, c]) => `<tr><td style="font-weight:500">${a}</td><td class="num">${b}</td><td class="muted">${c}</td></tr>`).join('')}</tbody>
        </table></div>
      </section>
    </div>

    <aside class="side">
      <section class="card" aria-labelledby="hist-h">
        <h2 id="hist-h">국면 이력</h2>
        <ul class="hist">${(s.regime_history || []).map((h) => `<li>${rchip(h.regime)}<span class="muted num">${md(h.start)} ~ ${h.end ? md(h.end) : '현재'}</span></li>`).join('')}</ul>
      </section>
      <div class="ad ad-300x250" data-ad-slot="stock-side">광고 영역<br>300 × 250</div>
    </aside>
  </div>`;

  const chart = new CandleChart(document.getElementById('chart'), s.series, { patterns: pats });
  app.querySelectorAll('[data-range]').forEach((b) => b.addEventListener('click', () => {
    app.querySelectorAll('[data-range]').forEach((x) => x.setAttribute('aria-pressed', String(x === b)));
    chart.setRange(b.dataset.range === 'all' ? 'all' : +b.dataset.range);
  }));
}

function maOrder(c, i) {
  const items = [['종가', c], ['MA20', i.ma20], ['MA60', i.ma60], ['MA120', i.ma120]].filter(([, v]) => v != null);
  return items.sort((a, b) => b[1] - a[1]).map(([k]) => k).join(' > ');
}
function maNote(c, i) {
  if (c > i.ma60 && i.ma60 > i.ma120) return '정배열 (종가 > MA60 > MA120)';
  if (c < i.ma60 && i.ma60 < i.ma120) return '역배열 (종가 < MA60 < MA120)';
  return '혼조';
}
function factChips(f = {}) {
  const L = { close: ['종가', (v) => `${won(v)}원`], chg_pct: ['등락률', (v) => `${v}%`], vol_ratio: ['거래량비', (v) => `${v}배`],
    adx: ['ADX', (v) => v], slope60: ['기울기60', (v) => `${v} ATR`], ma60_gap_pct: ['60일선 대비', (v) => `${v}%`] };
  return Object.entries(f).filter(([k]) => L[k]).map(([k, v]) => `<span>${L[k][0]} ${L[k][1](v)}</span>`).join('');
}
