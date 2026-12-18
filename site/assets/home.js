// 홈: 결론(어제·지난주 대비 변화) → 국면 분포 → 국면 비중 흐름 → 국면이 바뀐 종목 → 오늘의 이벤트
import { getJSON, mountChrome, setMeta, fail, esc, won, pct, badge, regimeMove, tagHtml, patHtml, sparkline, sparkVar,
  daysText, asofLine, getWatch, starButton, bindStars, REGIME, REGIME_ORDER, REGIME_RANK, TAG, HOT_TAGS, PATTERN, STATUS } from './common.js';
import { breadthHtml, bindBreadth, upShare } from './breadth.js';

mountChrome('home');
const app = document.getElementById('app');
const WEEK = 5; // "지난주" = 5거래일 전

try {
  const [sum, idx] = await Promise.all([getJSON('summary.json'), getJSON('stocks/index.json')]);
  setMeta(sum);
  render(sum, idx.stocks);
} catch (e) { fail(app, e); }

// 결론 문장: 상승 쪽(대세 상승 + 상승 전환) 비중의 주간 변화가 2%p 이상이면 그 변화를, 아니면 비슷하다고 말한다.
// 숫자만 바꿔 끼우는 고정 틀이라 LLM을 거치지 않는다. 과거 사실만 말하고 앞날은 말하지 않는다.
export function headline(sum) {
  const b = sum.breadth || [];
  const now = b.at(-1), ago = b.length > WEEK ? b.at(-1 - WEEK) : null;
  const total = sum.universe || 0;
  const up = now ? upShare(now) : total ? ((sum.regime_counts.UP_STRONG || 0) + (sum.regime_counts.UP_TURN || 0)) / total * 100 : 0;
  if (ago) {
    const diff = up - upShare(ago);
    if (Math.abs(diff) >= 2) return `상승 쪽 국면 종목이 ${up.toFixed(0)}%로, 지난주보다 ${Math.abs(diff).toFixed(0)}%p ${diff > 0 ? '늘었어요' : '줄었어요'}.`;
    return `상승 쪽 국면 종목은 ${up.toFixed(0)}%로, 지난주와 비슷해요.`;
  }
  return `상승 쪽 국면 종목은 ${up.toFixed(0)}%예요.`;
}

function render(sum, all) {
  const total = sum.universe;
  const cnt = (k) => sum.regime_counts[k] || 0;
  const share = (k) => total ? (cnt(k) / total * 100) : 0;
  const day = `${Number(sum.asof.slice(5, 7))}월 ${Number(sum.asof.slice(8, 10))}일`; // 화면은 늘 전 거래일 기준이라 '오늘' 대신 기준일
  const changed = sum.changes.filter((c) => c.changed ?? (c.prev_regime && c.prev_regime !== c.regime));
  const events = sum.changes.filter((c) => c.tags?.length || c.patterns?.length);
  const toUp = changed.filter((c) => REGIME_RANK[c.regime] < REGIME_RANK[c.prev_regime]).length;
  const toDown = changed.length - toUp;
  const patToday = (k) => events.filter((c) => c.patterns?.some((p) => p.pattern === k)).length;
  const tagKeys = Object.keys(TAG).filter((k) => sum.tag_counts[k] > 0).sort((a, b) => sum.tag_counts[b] - sum.tag_counts[a]);
  const patKeys = Object.keys(PATTERN).filter((k) => patToday(k) > 0);
  const state = { ev: null };

  app.innerHTML = `
  <section class="hero">
    <div class="date-line"><span>${asofLine(sum)}</span><span class="tag">예측·추천 아님 · 국면 진단만</span></div>
    <h1>${esc(headline(sum))}</h1>
    <p class="lede">코스피 보통주 ${total.toLocaleString()}종목의 일봉을 공개된 수치 규칙으로 분류했어요. ${day}에 국면이 바뀐 종목은 ${sum.regime_changed}개예요.</p>
  </section>

  <div id="watch"></div>

  <div class="card dist">
    <div class="dist-head"><strong>${day} 국면 분포</strong><span>보통주 ${total.toLocaleString()}종목 · 우선주·스팩·ETF·상장 120일 미만 제외</span></div>
    <div class="dist-bar" role="group" aria-label="국면 분포">
      ${REGIME_ORDER.filter((k) => cnt(k)).map((k) => `<a class="ph-${k}" href="stocks.html?regime=${k}" style="width:${share(k)}%" title="${REGIME[k].ko} ${cnt(k)}종목 보기"><span class="dl">${REGIME[k].ko}</span> ${cnt(k)}</a>`).join('')}
    </div>
    <div class="phase-grid">
      ${REGIME_ORDER.map((k) => `
      <a class="phase-card ph-${k}" href="stocks.html?regime=${k}">
        <div class="pc-name">${REGIME[k].arrow} ${REGIME[k].ko}</div>
        <div class="pc-count num">${cnt(k).toLocaleString()}<small>종목 · ${share(k).toFixed(1)}%</small></div>
        <div class="pc-desc">${REGIME[k].desc}</div>
      </a>`).join('')}
    </div>
  </div>

  <section class="card breadth">
    <div class="dist-head"><strong>최근 ${(sum.breadth || []).length}거래일 국면 비중</strong><span>굵은 선 아래가 상승 쪽(대세 상승 + 상승 전환) 비중이에요</span></div>
    ${breadthHtml(sum.breadth)}
    <div class="dist-legend">${REGIME_ORDER.map((k) => `<span class="ph-${k}"><i></i>${REGIME[k].ko}</span>`).join('')}</div>
  </section>

  <div class="list-tools">
    <h2>국면이 바뀐 종목 <span class="num">${changed.length}</span></h2>
    ${changed.length ? `<span class="small muted">상승 쪽으로 ${toUp} · 하락 쪽으로 ${toDown}</span>` : ''}
  </div>
  <div class="card stock-list">
    ${changed.length ? `<div class="stock-head"><span>종목</span><span>이전 → 지금</span><span class="r">종가</span><span class="r">등락률</span><span>이벤트 · 패턴</span><span>해설</span><span class="r">최근 60일</span></div>
    ${changed.map(row).join('')}` : `<div class="empty">${day}에는 국면이 바뀐 종목이 없어요. 아래 이벤트나 <a href="stocks.html">전체 종목</a>을 둘러보세요.</div>`}
  </div>
  <p class="list-foot">해설은 국면이 바뀐 날에만 새로 써요. 종목을 누르면 판정 근거와 해설 전문을 볼 수 있어요.</p>

  <div class="list-tools">
    <h2>${day} 이벤트 <span class="num" id="ev-n"></span></h2>
  </div>
  <div class="chips" style="margin:-4px 0 12px">
    <button type="button" class="tag" data-ev="" aria-pressed="true">전체<span class="cnt">${events.length}</span></button>
    ${tagKeys.map((k) => `<button type="button" class="tag${HOT_TAGS.has(k) ? ' hot' : ''}" data-ev="t:${k}" aria-pressed="false">${TAG[k]}<span class="cnt">${sum.tag_counts[k]}</span></button>`).join('')}
    ${patKeys.map((k) => `<button type="button" class="tag pat" data-ev="p:${k}" aria-pressed="false">${PATTERN[k].ko}<span class="cnt">${patToday(k)}</span></button>`).join('')}
  </div>
  <div class="card stock-list" id="ev-list"></div>
  <p class="list-foot">급등·신고가 같은 이벤트는 그날 일봉에서 확인된 사실이에요. 이후 방향을 뜻하지 않아요. <a href="patterns.html">패턴 탐색</a></p>`;

  function row(c) {
    return `
      <a class="stock-row" href="stock.html?t=${c.ticker}">
        <span class="c-name s-name">${esc(c.name)}<span class="code">${c.ticker}</span></span>
        <span class="c-badge">${c.changed ? regimeMove(c.prev_regime, c.regime) : `<span class="move">${badge(c.regime)}<span class="keep">${daysText(c.days)}</span></span>`}</span>
        <span class="c-price s-price num">${c.close != null ? `${won(c.close)}원` : ''}</span>
        <span class="c-chg s-chg">${pct(c.chg_pct)}</span>
        <span class="c-tags s-tags">${(c.tags || []).map(tagHtml).join('')}${(c.patterns || []).map(patHtml).join('')}${!(c.tags?.length || c.patterns?.length) ? '<span class="flat">—</span>' : ''}</span>
        <span class="c-hl s-hl">${esc(c.headline || '')}</span>
        <span class="c-spark">${sparkline(c.spark60, { v: sparkVar(c.regime, c.chg_pct) })}</span>
      </a>`;
  }

  function evRows() {
    let list = events;
    if (state.ev?.startsWith('t:')) list = list.filter((c) => c.tags?.includes(state.ev.slice(2)));
    if (state.ev?.startsWith('p:')) list = list.filter((c) => c.patterns?.some((p) => p.pattern === state.ev.slice(2)));
    document.getElementById('ev-n').textContent = list.length;
    document.getElementById('ev-list').innerHTML = list.length
      ? `<div class="stock-head"><span>종목</span><span>현재 국면</span><span class="r">종가</span><span class="r">등락률</span><span>이벤트 · 패턴</span><span>해설</span><span class="r">최근 60일</span></div>${list.map(row).join('')}`
      : `<div class="empty">${day}에는 이벤트가 붙은 종목이 없어요.</div>`;
  }
  app.querySelectorAll('[data-ev]').forEach((b) => b.addEventListener('click', () => {
    state.ev = b.dataset.ev || null;
    app.querySelectorAll('[data-ev]').forEach((x) => x.setAttribute('aria-pressed', String(x === b)));
    evRows();
  }));
  evRows();
  bindBreadth(app, sum.breadth || []);

  // 내 종목: 담아 둔 종목이 있을 때만 맨 위에 보인다
  const byT = new Map(all.map((s) => [s.t, s]));
  const drawWatch = () => {
    const mine = getWatch().map((t) => byT.get(t)).filter(Boolean);
    const box = document.getElementById('watch');
    if (!mine.length) { box.innerHTML = ''; return; }
    const moved = mine.filter((s) => s.d === 1).length;
    box.innerHTML = `<section class="card watch">
      <div class="dist-head"><strong>내 종목 ${mine.length}개${moved ? ` 중 ${moved}개는 ${day}에 국면이 바뀌었어요` : ''}</strong><span>이 브라우저에만 저장돼요</span></div>
      <div class="watch-row">${mine.map((s) => `<a class="watch-item${s.d === 1 ? ' moved' : ''}" href="stock.html?t=${s.t}"><span class="w-name">${esc(s.n)}</span>${badge(s.r)}<span class="w-days">${daysText(s.d)}</span>${starButton(s.t, s.n)}</a>`).join('')}</div>
    </section>`;
  };
  drawWatch();
  bindStars(document.getElementById('watch'), drawWatch);
}
