import { mountChrome, badge, patternGlyph, getJSON, setMeta, esc, REGIME_ORDER, TAG, HOT_TAGS, PATTERN } from './common.js';

mountChrome('guide');
const app = document.getElementById('app');

const RULE = {
  UP_STRONG: ['이평선이 정배열이고 힘 있게 오르는 중', '종가 > 60일선 > 120일선, 60일선 기울기 +1.0 ATR 이상, ADX 25 이상'],
  UP_TURN: ['하락이나 횡보를 벗어나 오르기 시작', '종가와 20일선이 60일선 위, 60일선 기울기 양(+), 직전 60일 안에 하락 계열 또는 횡보'],
  RANGE: ['방향 없이 일정 범위를 오감', '위 네 국면에 해당하지 않음 (기본값). 대표 조건: 60일선 기울기 절댓값 0.5 미만, ADX 20 미만'],
  DOWN_TURN: ['상승이나 횡보에서 꺾여 내리기 시작', '종가와 20일선이 60일선 아래, 60일선 기울기 음(−), 직전 60일 안에 상승 계열 또는 횡보'],
  DOWN_STRONG: ['이평선이 역배열이고 힘 있게 내리는 중', '종가 < 60일선 < 120일선, 60일선 기울기 −1.0 ATR 이하, ADX 25 이상'],
};
const ORDER_NOTE = '검사 순서는 대세 상승 → 대세 하락 → 상승 전환 → 하락 전환 → 횡보이고, 처음 맞는 국면을 줍니다.';
const TAGS = {
  SURGE: ['하루 상승폭이 2.5 ATR 이상이고 +5% 이상', '모든 국면'],
  PLUNGE: ['하루 하락폭이 2.5 ATR 이상이고 −5% 이하', '모든 국면'],
  VOL_SPIKE: ['거래량이 20일 평균의 5배 이상, 거래대금 10억 원 이상', '모든 국면'],
  HIGH_52W: ['종가가 직전 250거래일 최고가 위', '모든 국면'],
  LOW_52W: ['종가가 직전 250거래일 최저가 아래', '모든 국면'],
  BOX_BREAK: ['횡보 중 종가가 60일 최고가 위, 거래량 2배 이상', '횡보'],
  PULLBACK: ['최근 고점에서 1.5 ATR 이상 내려와 20일선 근처, 거래량 감소', '대세 상승, 상승 전환'],
  REBOUND: ['최근 20일 저점에서 2 ATR 이상 올랐지만 60일선 아래', '대세 하락, 하락 전환'],
  GAP_UP: ['시가가 전일 고가보다 0.5 ATR 이상 높고, 그날 저가가 전일 고가 위(갭을 메우지 않음)', '모든 국면'],
  GAP_DOWN: ['시가가 전일 저가보다 0.5 ATR 이상 낮고, 그날 고가가 전일 저가 아래(갭을 메우지 않음)', '모든 국면'],
};
const PAT = {
  DOUBLE_BOTTOM: '비슷한 저점 두 개 뒤 넥라인을 넘으면 완성',
  DOUBLE_TOP: '비슷한 고점 두 개 뒤 넥라인을 깨면 완성',
  HEAD_SHOULDERS: '어깨·머리·어깨 뒤 넥라인을 깨면 완성',
  TRIANGLE: '고점은 낮아지고 저점은 높아지다 한쪽으로 벗어나면 완성',
};

// 규칙 변경 이력(최신순): [버전, 날짜, 바뀐 점, 검증]
const CHANGELOG = [
  ['v0.2', '2026.12.16', '대세 국면에 들어갈 때 200일선 방향과 52주 가격 위치도 함께 보도록 했습니다. 국면은 최소 10거래일 유지하고, 하루 ±10% 움직인 날은 바로 바꿉니다. 전환 국면이 60거래일 이어지면 대세 국면으로 올립니다. 이벤트 태그에 상승 갭·하락 갭을 더했습니다.',
    '코스피 보통주 780종목을 2020년부터 다시 분류. 무작위 50종목을 차트와 눈으로 대조해 47종목이 납득할 만하다고 판단'],
  ['v0.1', '2026.12.15', '첫 규칙. 이동평균선 배열·기울기와 ADX로 5개 국면, 8개 이벤트 태그, 4개 패턴을 정했습니다.', '샘플 차트로 모양 확인'],
];

function render(sum) {
  const src = sum?.data_source?.name ? esc(sum.data_source.name) : '공공 시세 데이터';
  app.innerHTML = `
  <section class="page-head">
    <div class="eyebrow">방법론 · 규칙 ${esc(sum?.rule_ver || 'v0.1')}</div>
    <h1>판정은 규칙이, 설명은 LLM이</h1>
    <p>see-chart는 가격을 예측하거나 종목을 추천하지 않습니다. 지금 차트가 어떤 국면에 있는지를 공개된 수치 규칙으로 진단하고, 그 근거를 사람이 읽을 수 있게 풀어 줄 뿐이에요.</p>
  </section>

  <div class="steps">
    <div class="card step"><div class="s-no">1</div><h3>추세 국면</h3><p>이동평균선 배열·기울기·ADX 같은 수치 조건으로 5개 국면 중 하나로 분류합니다. 종목마다 항상 하나예요.</p>
      <div class="s-ex">${REGIME_ORDER.map(badge).join('')}</div></div>
    <div class="card step"><div class="s-no">2</div><h3>이벤트 태그</h3><p>오늘 하루 일어난 일을 태그로 붙입니다. 국면과 별개로 여러 개가 겹칠 수 있어요.</p>
      <div class="s-ex">${Object.entries(TAG).map(([k, v]) => `<span class="tag${HOT_TAGS.has(k) ? ' hot' : ''}">${v}</span>`).join('')}</div></div>
    <div class="card step"><div class="s-no">3</div><h3>차트 패턴</h3><p>쌍바닥·헤드앤숄더 같은 형태를 감지해 형성 중, 완성, 무효로 추적합니다. 목표가는 표시하지 않아요.</p>
      <div class="s-ex">${Object.values(PATTERN).map((p) => `<span class="tag pat">${p.ko}</span>`).join('')}</div></div>
  </div>

  <h2 class="sec-title" id="regimes">1단 · 추세 국면 5가지</h2>
  <p class="sec-sub">${ORDER_NOTE} 새 국면은 3거래일 연속 조건을 채워야 확정되고, 급등·급락이 난 날은 바로 바뀝니다.</p>
  <div class="card ptable">
    <div class="pt-row head"><span>국면</span><span>읽는 법</span><span>판정 조건</span></div>
    ${REGIME_ORDER.map((k) => `<div class="pt-row"><span>${badge(k)}</span><p>${RULE[k][0]}</p><span class="rule">${RULE[k][1]}</span></div>`).join('')}
  </div>

  <h2 class="sec-title" id="tags">2단 · 이벤트 태그 ${Object.keys(TAGS).length}가지</h2>
  <p class="sec-sub">앞의 다섯 개는 그날에만 붙고, 눌림목과 기술적 반등은 조건이 이어지는 동안 유지됩니다.</p>
  <div class="card ptable">
    <div class="pt-row head"><span>태그</span><span>판정 조건</span><span>붙는 국면</span></div>
    ${Object.entries(TAGS).map(([k, [rule, on]]) => `<div class="pt-row"><span><span class="tag${HOT_TAGS.has(k) ? ' hot' : ''}">${TAG[k]}</span></span><p>${rule}</p><span class="rule">${on}</span></div>`).join('')}
  </div>

  <h2 class="sec-title" id="patterns">3단 · 차트 패턴 4가지</h2>
  <p class="sec-sub">스윙 고점·저점을 이어 찾고, 넥라인을 0.25 ATR 넘게 벗어나면 완성으로 봅니다.</p>
  <div class="pgl">${Object.entries(PATTERN).map(([k, p]) => `<a class="pcard" href="patterns.html#${k}"><strong>${p.ko}</strong><span class="sub">${p.sub}</span>${patternGlyph(k)}<span class="sub" style="color:var(--ink-2)">${PAT[k]}</span></a>`).join('')}</div>

  <h2 class="sec-title">AI 해설 원칙</h2>
  <div class="card panel" style="margin-top:12px">
    <ul class="principle">
      <li><b>1</b><p><strong>국면이 바뀌었거나 패턴이 완성된 종목만</strong> 해설합니다.</p></li>
      <li><b>2</b><p>해설에 나오는 <strong>숫자는 모두 계산된 지표에서 가져오고</strong>, 입력값과 자동으로 대조해 일치할 때만 게시합니다.</p></li>
      <li><b>3</b><p>매수·매도 의견, 목표가, 전망은 쓰지 않습니다.</p></li>
    </ul>
  </div>

  <h2 class="sec-title">매일 이렇게 만들어요</h2>
  <div class="card pipeline">
    ${[['일봉 수집', src], ['수정주가 반영', '액면분할·배당 등 이벤트 반영'], ['규칙 판정', '국면 · 태그 · 패턴<br>지표 계산'], ['LLM 해설', '계산된 지표만 인용<br>숫자 대조 검증'], ['정적 배포', '배치가 만든 JSON을<br>Cloudflare Pages로']]
      .map(([t, d], i, a) => `<div class="pipe"><div class="p-no">${i + 1}</div><strong>${t}</strong><span>${d}</span></div>${i < a.length - 1 ? '<span class="pipe-arrow" aria-hidden="true">→</span>' : ''}`).join('')}
  </div>
  <div class="card exclude"><span aria-hidden="true" style="font-weight:800;color:var(--up)">⊘</span><span><strong>대상에서 빼는 종목</strong> · 우선주, 스팩, ETF·ETN, 리츠, 상장 120거래일 미만, 판정일 기준 거래정지 종목은 분류하지 않습니다. 차트 길이가 짧으면 이동평균선 자체가 의미를 잃기 때문이에요.</span></div>
  <h2 class="sec-title" id="changelog">규칙이 바뀐 기록</h2>
  <p class="sec-sub">규칙을 바꾸면 전체 기간을 새 규칙으로 다시 분류하고 여기에 남깁니다. 화면의 국면은 모두 현재 규칙 기준이에요.</p>
  <div class="card ptable">
    <div class="pt-row head"><span>버전</span><span>바뀐 점</span><span>검증</span></div>
    ${CHANGELOG.map(([v, d, what, check]) => `<div class="pt-row"><span><b>${v}</b><br><span class="small" style="color:var(--ink-3)">${d}</span></span><p>${what}</p><span class="rule">${check}</span></div>`).join('')}
  </div>

  <p class="small" style="color:var(--ink-3);margin-top:14px">ATR은 최근 14일 평균 변동폭입니다. 종목마다 다른 변동성을 같은 잣대로 보려고 모든 임계값을 ATR 배수로 적습니다.</p>`;
}

render(null);
getJSON('summary.json').then((s) => { setMeta(s); render(s); }).catch(() => {});
