import { getJSON, mountChrome, setMeta, fail, esc, dot, md, won, pct, badge, tagHtml, sourceText, patternGlyph,
  daysText, starButton, bindStars, REGIME, REGIME_ORDER, PATTERN, STATUS } from './common.js';
import { CandleChart, MA } from './chart.js';

mountChrome('stock');
const app = document.getElementById('app');
const ticker = new URLSearchParams(location.search).get('t') || '';

async function init() {
if (!/^\d{6}$/.test(ticker)) {
  app.innerHTML = '<div class="card empty" style="margin-top:30px">종목 코드가 없습니다. 위 검색창에서 종목을 찾아 주세요.</div>';
} else {
  try {
    const s = await getJSON(`stocks/${ticker}.json`);
    setMeta(s);
    document.title = `${s.name} 국면 진단 · see-chart`;
    render(s);
  } catch (e) { fail(app, e); }
}
}

const f = (v, d = 1) => v == null ? '–' : Number(v).toFixed(d);
const sg = (v, d = 2) => v == null ? '–' : `${v > 0 ? '+' : v < 0 ? '−' : ''}${Math.abs(v).toFixed(d)}`;
const cls = (v) => v > 0 ? 'up' : v < 0 ? 'down' : '';

function render(s) {
  const r = s.regime, ind = s.indicators, c = s.last.close, pats = s.patterns || [];
  const gap = (a, b) => (a != null && b) ? (a / b - 1) * 100 : null;

  // 근거 지표: [표시명, 키, 값 html, fact 키]
  const rows = [
    ['종가', 'close', `${won(c)}원`, 'close'],
    ['등락률', 'chg_pct', pct(s.last.chg_pct), 'chg_pct'],
    ['20일 이동평균', 'ma20', `${won(ind.ma20)}원`],
    ['60일 이동평균', 'ma60', `${won(ind.ma60)}원`],
    ['120일 이동평균', 'ma120', `${won(ind.ma120)}원`],
    ['60일선 대비', 'ma60_gap', `<span class="${cls(gap(c, ind.ma60))}">${sg(gap(c, ind.ma60), 1)}%</span>`, 'ma60_gap_pct'],
    ['60일선 기울기', 'slope60', `${sg(ind.slope60)} ATR`, 'slope60'],
    ['ADX (14)', 'adx14', f(ind.adx14), 'adx'],
    ['ATR (14)', 'atr14', `${won(ind.atr14)}원 · ${f(ind.atr_pct, 2)}%`],
    ['거래량 (20일 평균 대비)', 'vol_ratio', `${f(ind.vol_ratio, 2)}배`, 'vol_ratio'],
    ['52주 고점 대비', 'from_high', `<span class="${cls(gap(c, ind.hi250))}">${sg(gap(c, ind.hi250), 1)}%</span>`],
    ['52주 저점 대비', 'from_low', `<span class="${cls(gap(c, ind.lo250))}">${sg(gap(c, ind.lo250), 1)}%</span>`],
  ];

  const tags = [
    ...(s.tags_today || []).map(tagHtml),
    ...pats.map((p) => `<span class="tag">패턴 · ${PATTERN[p.pattern].ko} ${STATUS[p.status]}</span>`),
    ...(r.candidate ? [`<span class="tag">${REGIME[r.candidate]?.ko} 전환 후보 확인 중</span>`] : []),
  ];
  const R = REGIME[r.code] || REGIME.NA;
  const runs = regimeRuns(s.series);
  const prevRun = runs.length > 1 ? runs.at(-2) : null;
  const since = r.changed_today
    ? `오늘 ${REGIME[r.prev]?.ko ?? ''}에서 전환`
    : [r.since ? `${longMd(r.since)}부터` : '', r.days ? daysText(r.days) : ''].filter(Boolean).join(' ');
  const prevText = prevRun ? `직전 ${REGIME[prevRun.regime]?.ko ?? ''} (${md(prevRun.start)} ~ ${md(prevRun.end)})` : '';
  // 국면이 바뀐 날마다 차트에 직접 붙이는 주석
  // 5거래일 미만으로 스친 국면은 띠로만 보여 주고 주석은 생략(라벨 겹침 방지). 지금 국면은 항상 표시.
  const NOTE_MIN_DAYS = 5;
  const notes = runs.slice(1)
    .filter((x, i, a) => x.n >= NOTE_MIN_DAYS || i === a.length - 1)
    .map((x) => ({ d: x.start, regime: x.regime, text: REGIME[x.regime]?.ko ?? '' }));

  app.innerHTML = `
  <a class="back-btn" href="index.html">← 오늘의 국면으로</a>
  <div class="detail-head">
    <div><h1>${esc(s.name)}</h1><div class="meta"><span>${s.ticker} · 코스피 보통주 · ${dot(s.asof)} 종가</span>${starButton(s.ticker, s.name, { label: true })}</div></div>
    <div class="detail-price"><div class="p num">${won(c)}원</div><div class="c">${pct(s.last.chg_pct)} <span class="small" style="color:var(--ink-3)">(전일 대비)</span></div></div>
  </div>

  <section class="verdict ph-${r.code}" aria-label="현재 국면 진단">
    <div class="v-main"><span class="v-label">현재 국면</span><span class="v-phase">${R.arrow} ${R.ko}</span>${since ? `<span class="v-since">${since}</span>` : ''}${prevText ? `<span class="v-prev">${prevText}</span>` : ''}</div>
    <p class="v-line">${R.read}</p>
    ${tags.length ? `<div class="v-tags">${tags.join('')}</div>` : ''}
  </section>

  <div class="detail-grid">
    <div>
      <section class="card panel" aria-label="일봉 차트">
        <div class="chart-tools">
          <div class="seg" role="group" aria-label="기간">
            ${[['60', '3개월'], ['120', '6개월'], ['250', '1년'], ['all', '전체']].map(([v, l]) => `<button type="button" data-range="${v}" aria-pressed="${v === '120'}">${l}</button>`).join('')}
          </div>
          <span class="chart-note">선 끝 이름표가 이동평균선(20·60·120일)이고, ▼ 표시는 국면이 바뀐 날이에요.${pats.length ? ' 점선은 패턴 넥라인입니다.' : ''}</span>
        </div>
        <div class="chart-box" id="chart"></div>
        <p class="src-line" style="margin-top:8px">${sourceText(s.data_source)} · 수정주가 일봉 · 휠·드래그로 확대·이동 · 차트: <a href="https://www.tradingview.com/" rel="noopener" target="_blank">TradingView</a> Lightweight Charts</p>
      </section>
      ${timeline(runs, s.series.d.length)}
      ${commentary(s)}
    </div>

    <aside class="side-stack">
      <section class="card panel">
        <h2>왜 ${R.ko}인가</h2>
        <div class="panel-sub">판정에 쓰인 규칙과 오늘 값 · 규칙 ${esc(s.rule_ver)}</div>
        <ul class="check-list">${checklist(r.code, c, ind).map(([ok, label, val]) => `<li><span class="mark ${ok ? 'yes' : 'no'}" aria-label="${ok ? '충족' : '미충족'}">${ok ? '✓' : '–'}</span><span>${label}</span><span class="val num">${val}</span></li>`).join('')}</ul>
        <p class="small" style="color:var(--ink-3);margin:12px 0 0">수치 규칙으로 판정하며 AI는 판정에 관여하지 않아요. <a href="guide.html">전체 판정 기준</a></p>
      </section>
      ${pats.length ? `<section class="card panel"><h2>패턴</h2><div class="panel-sub">3단 패턴 감지 결과</div>
        ${pats.map((p) => `<div class="pattern-block" style="margin-top:12px">
          <div style="display:flex;align-items:center;gap:8px"><strong>${PATTERN[p.pattern].ko}</strong><span class="st st-${p.status}">${STATUS[p.status]}</span></div>
          <div class="pattern-svg" style="padding:14px 18px;height:110px">${patternGlyph(p.pattern, { w: 260, h: 80, neck: true })}</div>
          <p class="pattern-state">${patternState(p)}<br>패턴은 형태가 감지됐다는 사실까지만 표시합니다. 이후 방향을 말하지 않아요.</p>
        </div>`).join('')}</section>` : ''}
      <details class="card panel facts" id="facts">
        <summary><h2>숫자 검증</h2><span class="panel-sub">해설이 인용할 수 있는 숫자는 이 표 안에만 있어요</span></summary>
        <table class="ind"><tbody>
          ${rows.map(([l, k, v, fk]) => `<tr${fk ? ` data-fact="${fk}"` : ''}><td>${l}<span class="ind-key">${k}</span></td><td class="num">${v}</td></tr>`).join('')}
        </tbody></table>
      </details>
    </aside>
  </div>`;

  // pattern-svg 안 svg 크기
  app.querySelectorAll('.pattern-svg svg').forEach((el) => { el.style.width = '100%'; el.style.height = '100%'; });

  bindStars(app.querySelector('.detail-head'));
  const chart = new CandleChart(document.getElementById('chart'), s.series, { patterns: pats, notes });
  app.querySelectorAll('[data-range]').forEach((b) => b.addEventListener('click', () => {
    app.querySelectorAll('[data-range]').forEach((x) => x.setAttribute('aria-pressed', String(x === b)));
    chart.setRange(b.dataset.range === 'all' ? 'all' : +b.dataset.range);
  }));
  app.querySelectorAll('.vnum').forEach((b) => b.addEventListener('click', () => {
    const on = !b.classList.contains('active');
    app.querySelectorAll('.vnum').forEach((x) => x.classList.remove('active'));
    app.querySelectorAll('table.ind tr').forEach((tr) => tr.classList.remove('hl'));
    if (!on) return;
    b.classList.add('active');
    document.getElementById('facts').open = true;
    const row = app.querySelector(`table.ind tr[data-fact="${b.dataset.fact}"]`);
    if (row) { row.classList.add('hl'); row.scrollIntoView({ block: 'nearest', behavior: 'smooth' }); }
  }));
}

function commentary(s) {
  const cm = s.commentary;
  if (!cm) return `<section class="card panel commentary"><div class="c-head"><h2>해설</h2><span class="c-sub">AI가 계산된 지표만 인용해 쓴 글</span></div>
    <p style="color:var(--ink-2);font-size:15px">이 국면에 대한 해설이 아직 없어요. 해설은 국면이 바뀐 날 새로 씁니다.</p></section>`;
  const when = cm.today === false ? `${longMd(cm.date)} 국면이 바뀐 날 쓴 해설` : `${md(cm.date)} 장 마감 기준`;
  const facts = Object.entries(cm.facts || {}).filter(([, v]) => typeof v === 'number');
  let n = 0;
  const body = esc(cm.body).replace(/[+\-−]?\d[\d,]*(?:\.\d+)?(?:%|배|원)?/g, (tok) => {
    const v = Math.abs(parseFloat(tok.replace(/[,−+%배원]/g, '').replace('-', '')));
    const hit = facts.find(([, fv]) => Math.abs(Math.abs(fv) - v) < 0.051);
    if (!hit) return tok;
    n += 1;
    return `<button type="button" class="vnum" data-fact="${hit[0]}" title="입력 지표 ${hit[0]}와 일치">${tok}</button>`;
  });
  return `<section class="card panel commentary">
    <div class="c-head"><h2>해설</h2><span class="c-sub">${cm.source === 'template' ? '템플릿 문장 · ' : ''}${when}</span>
      ${cm.verified ? `<span class="verified-chip">✓ 숫자 ${n}개 검증 완료</span>` : ''}</div>
    <h3>${esc(cm.title)}</h3>
    <p>${body}</p>
    ${n ? `<div class="verify-bar"><span class="tick" aria-hidden="true">✓</span><span>해설 속 <b>파란 숫자</b>를 눌러 보세요. 어떤 입력 지표와 대조해 검증했는지 숫자 검증 표에서 보여 줍니다.</span></div>` : ''}
    <p class="c-foot">판정은 수치 규칙이 하고, LLM은 판정에 관여하지 않습니다. 해설의 모든 숫자는 입력 지표와 대조해 일치할 때만 게시합니다.</p>
  </section>`;
}

const longMd = (iso) => iso ? `${Number(iso.slice(5, 7))}월 ${Number(iso.slice(8, 10))}일` : '';

// 차트 기간(series) 안의 국면 구간: [{regime, start, end, n}] 오래된 순
function regimeRuns(se) {
  const out = [];
  se.regime.forEach((g, i) => {
    if (!g) return;
    const last = out.at(-1);
    if (last && last.regime === g && last.endIdx === i - 1) { last.end = se.d[i]; last.endIdx = i; last.n += 1; }
    else out.push({ regime: g, start: se.d[i], end: se.d[i], endIdx: i, n: 1 });
  });
  return out;
}

// 국면 이력 타임라인: 구간 길이(거래일)에 비례한 가로 띠 + 최근 구간 목록
function timeline(runs, total) {
  if (!runs.length) return '';
  const recent = [...runs].reverse().slice(0, 6);
  return `<section class="card panel tl">
    <div class="c-head"><h2>국면 이력</h2><span class="c-sub">최근 ${total.toLocaleString()}거래일 · 띠 길이 = 국면이 이어진 거래일 수</span></div>
    <div class="tl-bar" role="img" aria-label="국면 이력 띠">${runs.map((x) => `<span class="ph-${x.regime}" style="flex-grow:${x.n}" title="${REGIME[x.regime]?.ko} ${dot(x.start)} ~ ${dot(x.end)} · ${x.n}거래일"></span>`).join('')}</div>
    <div class="tl-ends"><span>${dot(runs[0].start)}</span><span>${dot(runs.at(-1).end)}</span></div>
    <ul class="tl-list">${recent.map((x, i) => `<li>${badge(x.regime)}<span class="num">${md(x.start)} ~ ${i === 0 ? '현재' : md(x.end)}</span><span class="num tl-n">${x.n}거래일${i === recent.length - 1 && x === runs[0] ? '+' : ''}</span></li>`).join('')}</ul>
  </section>`;
}

function checklist(code, c, i) {
  const g = (a, b) => (a != null && b) ? `${sg((a / b - 1) * 100, 1)}%` : '–';
  const s60 = i.slope60, adx = i.adx14;
  const L = {
    UP_STRONG: [[c > i.ma60, '종가가 60일선 위', g(c, i.ma60)], [i.ma60 > i.ma120, '60일선이 120일선 위', g(i.ma60, i.ma120)],
      [s60 >= 1, '60일선 기울기 +1.0 ATR 이상', sg(s60)], [adx >= 25, 'ADX 25 이상', f(adx)]],
    DOWN_STRONG: [[c < i.ma60, '종가가 60일선 아래', g(c, i.ma60)], [i.ma60 < i.ma120, '60일선이 120일선 아래', g(i.ma60, i.ma120)],
      [s60 <= -1, '60일선 기울기 −1.0 ATR 이하', sg(s60)], [adx >= 25, 'ADX 25 이상', f(adx)]],
    UP_TURN: [[c > i.ma60, '종가가 60일선 위', g(c, i.ma60)], [i.ma20 > i.ma60, '20일선이 60일선 위', g(i.ma20, i.ma60)],
      [s60 > 0, '60일선이 오르는 중', sg(s60)]],
    DOWN_TURN: [[c < i.ma60, '종가가 60일선 아래', g(c, i.ma60)], [i.ma20 < i.ma60, '20일선이 60일선 아래', g(i.ma20, i.ma60)],
      [s60 < 0, '60일선이 내리는 중', sg(s60)]],
    RANGE: [[Math.abs(s60) < 1 || adx < 25, '대세 국면 조건(기울기 ±1.0, ADX 25) 미충족', `${sg(s60)} · ${f(adx)}`],
      [Math.abs(s60) < 0.5, '60일선 기울기 절댓값 0.5 미만', sg(s60)], [adx < 20, 'ADX 20 미만', f(adx)]],
  };
  return L[code] || [];
}

function patternState(p) {
  if (p.status === 'INVALID') return '현재 상태: <b>무효</b> (조건을 벗어남)';
  if (p.pattern === 'TRIANGLE') return p.status === 'CONFIRMED' ? `현재 상태: <b>${p.breakout === 'DOWN' ? '하방 이탈' : '상방 돌파'}</b>` : '현재 상태: <b>수렴 중</b>';
  const where = p.neck_dist_pct == null ? '' : p.neck_dist_pct >= 0 ? `넥라인 위 ${sg(p.neck_dist_pct, 1)}%` : `넥라인 아래 ${sg(p.neck_dist_pct, 1)}%`;
  return `점선은 넥라인(${won(p.neckline)}원)입니다. 현재 상태: <b>${STATUS[p.status]}</b>${where ? ` · ${where}` : ''}`;
}

init();
