import { mountChrome, rchip, patternGlyph, getJSON, setMeta } from './common.js';

mountChrome('guide');
const app = document.getElementById('app');
app.classList.add('guide');

const regimes = [
  ['UP_STRONG', '이평선이 정배열이고 힘 있게 오르는 중', '종가 > 60일선 > 120일선, 60일선 기울기 +1.0 ATR 이상, ADX 25 이상'],
  ['DOWN_STRONG', '이평선이 역배열이고 힘 있게 내리는 중', '대세 상승의 반대'],
  ['UP_TURN', '하락이나 횡보를 벗어나 오르기 시작', '종가와 20일선이 60일선 위, 60일선이 올라가기 시작, 직전 60일 안에 하락 계열 또는 횡보'],
  ['DOWN_TURN', '상승이나 횡보에서 꺾여 내리기 시작', '상승 전환의 반대'],
  ['RANGE', '방향 없이 일정 범위를 오감', '위 네 국면에 해당하지 않음 (기본값)'],
];
const tags = [
  ['급등', '하루 상승폭이 2.5 ATR 이상이고 +5% 이상', '모든 국면'],
  ['급락', '하루 하락폭이 2.5 ATR 이상이고 −5% 이하', '모든 국면'],
  ['거래량 폭증', '거래량이 20일 평균의 5배 이상, 거래대금 10억 원 이상', '모든 국면'],
  ['52주 신고가', '종가가 직전 250거래일 최고가 위', '모든 국면'],
  ['52주 신저가', '종가가 직전 250거래일 최저가 아래', '모든 국면'],
  ['박스권 돌파', '횡보 중 종가가 60일 최고가 위, 거래량 2배 이상', '횡보'],
  ['눌림목', '최근 고점에서 1.5 ATR 이상 내려와 20일선 근처, 거래량 감소', '대세 상승, 상승 전환'],
  ['기술적 반등', '최근 20일 저점에서 2 ATR 이상 올랐지만 60일선 아래', '대세 하락, 하락 전환'],
];
const pats = [
  ['DOUBLE_BOTTOM', '쌍바닥', '비슷한 저점 두 개 뒤 넥라인을 넘으면 완성'],
  ['DOUBLE_TOP', '쌍봉', '비슷한 고점 두 개 뒤 넥라인을 깨면 완성'],
  ['HEAD_SHOULDERS', '헤드앤숄더', '어깨·머리·어깨 뒤 넥라인을 깨면 완성'],
  ['TRIANGLE', '삼각수렴', '고점은 낮아지고 저점은 높아지다 한쪽으로 벗어나면 완성'],
];

app.innerHTML = `
<div class="page-head">
  <div class="eyebrow"><span id="ver">규칙 버전 v0.1</span><span>· 코스피 보통주 · 일봉 · 수정주가</span></div>
  <h1>차트를 이렇게 분류합니다</h1>
  <p>모든 분류는 공개된 수치 규칙으로 정해지고, AI는 계산된 값을 읽어 설명만 합니다. 결과는 현재 차트 상태에 대한 진단이며 앞으로의 주가를 예측하지 않습니다.</p>
</div>
<div class="tiers">
  <div class="card"><div class="k">1단</div><h3>추세 국면</h3><p class="muted" style="margin:0">종목마다 항상 하나. 큰 흐름이 어느 쪽인지 답합니다.</p></div>
  <div class="card"><div class="k">2단</div><h3>이벤트 태그</h3><p class="muted" style="margin:0">오늘 눈에 띄는 일. 여러 개가 붙을 수 있습니다.</p></div>
  <div class="card"><div class="k">3단</div><h3>차트 패턴</h3><p class="muted" style="margin:0">형성 중, 완성, 무효 세 상태로 추적합니다.</p></div>
</div>
<div class="grid-main">
<div>
<section class="card" id="regimes">
  <h2>1단 · 추세 국면 5가지</h2>
  <p class="muted" style="margin:-6px 0 14px">위에서부터 차례로 검사해 처음 맞는 국면을 줍니다. 새 국면은 3거래일 연속 조건을 채워야 확정되고, 급등·급락이 난 날은 바로 바뀝니다.</p>
  <div class="tbl-wrap"><table class="t"><thead><tr><th>국면</th><th>뜻</th><th>판정 조건</th></tr></thead>
  <tbody>${regimes.map(([k, a, b]) => `<tr><td>${rchip(k)}</td><td>${a}</td><td class="muted">${b}</td></tr>`).join('')}</tbody></table></div>
</section>
<section class="card" id="tags">
  <h2>2단 · 이벤트 태그 8가지</h2>
  <div class="tbl-wrap"><table class="t"><thead><tr><th>태그</th><th>판정 조건</th><th>붙는 국면</th></tr></thead>
  <tbody>${tags.map(([a, b, c]) => `<tr><td><span class="tag">${a}</span></td><td>${b}</td><td class="muted">${c}</td></tr>`).join('')}</tbody></table></div>
</section>
<section class="card" id="patterns">
  <h2>3단 · 차트 패턴 4가지</h2>
  <div class="pcards" style="margin:0">${pats.map(([k, a, b]) => `<a class="pcard" href="patterns.html#${k}" style="text-decoration:none"><strong>${a}</strong>${patternGlyph(k)}<span class="muted">${b}</span></a>`).join('')}</div>
</section>
<section class="card">
  <h2>AI 해설 원칙</h2>
  <ul class="rules">
    <li>국면이 바뀌었거나 패턴이 완성된 종목만 해설합니다.</li>
    <li>해설에 나오는 숫자는 모두 계산된 지표에서 가져오고, 자동으로 대조해 검증합니다.</li>
    <li>매수·매도 의견이나 목표가는 쓰지 않습니다.</li>
  </ul>
</section>
<p class="muted small">ATR은 최근 14일 평균 변동폭으로, 종목마다 다른 변동성을 같은 잣대로 비교하기 위해 씁니다.</p>
</div>
<aside class="side"><div class="ad ad-300x250" data-ad-slot="guide-side">광고 영역<br>300 × 250</div></aside>
</div>`;

getJSON('summary.json').then((s) => { setMeta(s); document.getElementById('ver').textContent = `규칙 버전 ${s.rule_ver}`; }).catch(() => {});
