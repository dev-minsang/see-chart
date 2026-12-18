// 첫 화면: 무엇을 하는 사이트인지 보여 주고 종목 검색으로 보낸다.
// 둘러보기(국면별 목록·바뀐 종목·이벤트)는 전체 종목 화면이 맡는다.
import { getJSON, mountChrome, setMeta, fail, esc, badge, daysText, bindSearch, ICON_SEARCH,
  REGIME, REGIME_ORDER, patternGlyph } from './common.js';

// 차트 패턴 유형 소개. 컵앤핸들은 아직 감지하지 않아 '준비 중'으로만 보여 준다
const PATTERN_INTRO = [
  ['DOUBLE_BOTTOM', '쌍바닥', '하락한 뒤 비슷한 저점을 두 번 찍고 올라서려는 모양이에요.'],
  ['DOUBLE_TOP', '쌍봉', '오른 뒤 비슷한 고점을 두 번 찍고 내려서려는 모양이에요.'],
  ['HEAD_SHOULDERS', '헤드앤숄더', '가운데 고점(머리)이 양옆 고점(어깨)보다 높은 세 봉우리 모양이에요.'],
  ['TRIANGLE', '삼각수렴', '고점은 낮아지고 저점은 높아지며 변동폭이 좁아지는 모양이에요.'],
  ['CUP_HANDLE', '컵앤핸들', '둥근 컵 모양으로 바닥을 다진 뒤 작게 쉬어 가는 손잡이가 붙는 모양이에요.', true],
];

mountChrome('home', { search: false });
const app = document.getElementById('app');

function render(sum, all) {
  const total = sum.universe || all.length;
  const cnt = (k) => sum.regime_counts[k] || 0;
  const share = (k) => (total ? (cnt(k) / total) * 100 : 0);
  const day = `${Number(sum.asof.slice(5, 7))}월 ${Number(sum.asof.slice(8, 10))}일`;
  const upShare = share('UP_STRONG') + share('UP_TURN');
  const fx = sum.featured;
  const fs = fx && all.find((s) => s.t === fx.ticker);

  app.innerHTML = `
  <section class="land-hero">
    <h1>이 종목,<br>지금 어떤 상황일까요?</h1>
    <p class="lede">코스피 ${total.toLocaleString()}종목의 차트를 5가지 국면으로 나눠서<br>지금 어디쯤인지 쉽게 알려 드려요. ${day} 장 마감 기준이에요.</p>
    <div class="land-search" role="search">
      <label for="lq" class="sr">종목 검색</label>${ICON_SEARCH}
      <input id="lq" type="search" placeholder="종목명이나 코드로 찾기" autocomplete="off" aria-controls="lqres">
      <ul id="lqres" hidden></ul>
    </div>
    <p class="land-stat">${day} 기준 상승 쪽 국면(대세 상승·상승 전환) 종목은 ${upShare.toFixed(0)}%이고, 국면이 바뀐 종목은 ${sum.regime_changed.toLocaleString()}개예요. <a href="/stocks?days=1">바뀐 종목 보기</a></p>
  </section>

  <section class="land-regimes" aria-labelledby="rg-h">
    <h2 id="rg-h">오늘 코스피는요</h2>
    <div class="land-ribbon" aria-hidden="true">${REGIME_ORDER.filter((k) => cnt(k)).map((k) => `<span class="ph-${k}" style="flex-grow:${cnt(k)}"></span>`).join('')}</div>
    <ul class="land-rg-list">${REGIME_ORDER.map((k) => `<li class="ph-${k}">
      <a href="/stocks?regime=${k}"><span class="rg-name">${REGIME[k].arrow} ${REGIME[k].ko}</span><span class="rg-desc">${REGIME[k].desc}</span><span class="rg-n num">${cnt(k).toLocaleString()}종목</span></a>
    </li>`).join('')}</ul>
  </section>

  <section class="land-patterns" aria-labelledby="pt-h">
    <h2 id="pt-h">차트 패턴 유형</h2>
    <p class="small muted">차트에 나타나는 대표 모양이에요. 모양이 보인다는 사실만 알려 드리고, 이후 방향은 말하지 않아요.</p>
    <ul class="pt-list">${PATTERN_INTRO.map(([k, ko, d, soon]) => `<li>${soon ? '<div class="pt-item">' : `<a class="pt-item" href="patterns.html#${k}">`}
      <span class="pt-glyph" aria-hidden="true">${patternGlyph(k, { w: 72, h: 40 })}</span>
      <span class="pt-text"><span class="pt-name">${ko}${soon ? '<span class="tag">준비 중</span>' : ''}</span><span class="pt-desc">${d}</span></span>
    ${soon ? '</div>' : '</a>'}</li>`).join('')}</ul>
    <a class="pt-more" href="patterns.html">패턴이 보이는 종목 찾아보기</a>
  </section>

  ${fx && fs ? `<section class="land-example card" aria-labelledby="ex-h">
    <p class="ex-note small muted">해설 예시 · 시가총액 상위 종목 중 하나이고 추천 종목이 아니에요</p>
    <div class="ex-head"><h2 id="ex-h">${esc(fx.name)}</h2>${badge(fs.r)}<span class="small muted">${daysText(fs.d)}</span></div>
    <h3>${esc(fx.title)}</h3>
    <p>${esc(fx.body)}</p>
    <a class="ex-link" href="stock.html?t=${fx.ticker}">${esc(fx.name)} 차트와 판정 근거 보기</a>
  </section>` : ''}

  <section class="land-trust" aria-label="진단 방식">
    <div><h3>수치 규칙으로 정해요</h3><p>이동평균선 배열과 기울기, ADX 같은 조건으로 국면을 정하고, 기준은 모두 공개해요. <a href="guide.html">판정 기준</a></p></div>
    <div><h3>해설 숫자는 한 번 더 확인해요</h3><p>AI 해설에 나오는 숫자는 계산된 지표와 일치할 때만 게시해요.</p></div>
    <div><h3>예측이나 추천은 하지 않아요</h3><p>지금 차트 상태를 진단할 뿐, 앞으로의 주가나 매매 시점은 말하지 않아요. <a href="/disclaimer.html">투자 유의 고지</a></p></div>
  </section>

  <p class="land-cta"><a class="btn-primary" href="/stocks">전체 종목 보기</a></p>`;

  bindSearch(document.getElementById('lq'), document.getElementById('lqres'), '.land-search');
}

try {
  const [sum, idx] = await Promise.all([getJSON('summary.json'), getJSON('stocks/index.json')]);
  setMeta(sum);
  render(sum, idx.stocks.filter((s) => s.r !== 'NA'));
} catch (e) { fail(app, e); }
