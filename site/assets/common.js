// 공통: 라벨, 색, 데이터 로딩, 머리글·바닥글, 작은 그림
export const DATA = './data';

export const REGIME = {
  UP_STRONG:   { ko: '대세 상승', color: '#C21D2B', band: 'rgba(208,34,47,.10)' },
  UP_TURN:     { ko: '상승 전환', color: '#E2626C', band: 'rgba(226,98,108,.07)' },
  RANGE:       { ko: '횡보',     color: '#8A93A3', band: 'rgba(138,147,163,.06)' },
  DOWN_TURN:   { ko: '하락 전환', color: '#5A86DB', band: 'rgba(90,134,219,.07)' },
  DOWN_STRONG: { ko: '대세 하락', color: '#1A4FB8', band: 'rgba(29,95,209,.10)' },
  NA:          { ko: '데이터 부족', color: '#B0B6C0', band: 'rgba(0,0,0,0)' },
};
export const REGIME_ORDER = ['UP_STRONG', 'UP_TURN', 'RANGE', 'DOWN_TURN', 'DOWN_STRONG'];

export const TAG = {
  SURGE: '급등', PLUNGE: '급락', VOL_SPIKE: '거래량 폭증', HIGH_52W: '52주 신고가', LOW_52W: '52주 신저가',
  BOX_BREAK: '박스권 돌파', PULLBACK: '눌림목', REBOUND: '기술적 반등',
};
export const PATTERN = {
  DOUBLE_BOTTOM:  { ko: '쌍바닥',     sub: '하락 뒤 바닥 확인' },
  DOUBLE_TOP:     { ko: '쌍봉',       sub: '상승 뒤 천장 확인' },
  HEAD_SHOULDERS: { ko: '헤드앤숄더', sub: '상승 추세의 끝자락' },
  TRIANGLE:       { ko: '삼각수렴',   sub: '변동폭이 좁아지는 중' },
};
export const STATUS = { FORMING: '형성 중', CONFIRMED: '완성', INVALID: '무효' };

export const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
export const won = (n) => n == null ? '–' : Math.round(n).toLocaleString('ko-KR');
export const dot = (iso) => iso ? iso.replaceAll('-', '.') : '';
export const md = (iso) => iso ? iso.slice(5).replace('-', '.') : '';

export function pct(v, digits = 1) {
  if (v == null) return '<span class="flat">–</span>';
  const cls = v > 0 ? 'up' : v < 0 ? 'down' : 'flat';
  const sign = v > 0 ? '▲ ' : v < 0 ? '▼ ' : '';
  return `<span class="${cls} num">${sign}${Math.abs(v).toFixed(digits)}%</span>`;
}
export const rchip = (code) => `<span class="rchip r-${code}">${REGIME[code]?.ko ?? code}</span>`;
export function regimeMove(prev, cur) {
  if (!prev || prev === cur) return `${rchip(cur)} <span class="muted small">유지</span>`;
  return `<span class="muted small">${REGIME[prev]?.ko ?? prev}</span><span class="arrow" aria-label="에서">→</span>${rchip(cur)}`;
}
export const tagHtml = (t) => `<span class="tag">${TAG[t] ?? t}</span>`;
export const patHtml = (p) => `<span class="tag pat">${PATTERN[p.pattern]?.ko ?? p.pattern} ${STATUS[p.status] ?? ''}</span>`;

const cache = new Map();
export async function getJSON(path) {
  if (!cache.has(path)) {
    cache.set(path, fetch(`${DATA}/${path}`, { cache: 'no-cache' }).then((r) => {
      if (!r.ok) throw new Error(`${path}: HTTP ${r.status}`);
      return r.json();
    }));
  }
  return cache.get(path);
}

export function sparkline(values, { w = 120, h = 32, color = '#566070' } = {}) {
  if (!values?.length) return '';
  const n = values.length, step = w / Math.max(1, n - 1);
  const pts = values.map((v, i) => `${(i * step).toFixed(1)},${(h - 2 - (v / 100) * (h - 4)).toFixed(1)}`).join(' ');
  return `<svg width="${w}" height="${h}" viewBox="0 0 ${w} ${h}" aria-hidden="true"><polyline fill="none" stroke="${color}" stroke-width="1.6" stroke-linejoin="round" points="${pts}"/></svg>`;
}

// 패턴 모양 아이콘 (카드·표용)
export function patternGlyph(code, { w = 120, h = 40, color = '#5B3FA8' } = {}) {
  const P = {
    DOUBLE_BOTTOM: [[0, 5], [25, 35], [50, 15], [75, 35], [100, 5]],
    DOUBLE_TOP: [[0, 35], [25, 5], [50, 25], [75, 5], [100, 35]],
    HEAD_SHOULDERS: [[0, 35], [17, 15], [33, 26], [50, 3], [67, 26], [83, 15], [100, 37]],
    TRIANGLE: [[0, 3], [15, 37], [32, 9], [48, 31], [63, 14], [77, 26], [90, 19], [100, 4]],
  }[code] || [];
  const pts = P.map(([x, y]) => `${(x / 100) * w},${(y / 40) * h}`).join(' ');
  return `<svg width="${w}" height="${h}" viewBox="0 0 ${w} ${h}" aria-hidden="true"><polyline fill="none" stroke="${color}" stroke-width="2" stroke-linejoin="round" stroke-linecap="round" points="${pts}"/></svg>`;
}

const LOGO = `<svg width="26" height="26" viewBox="0 0 26 26" aria-hidden="true"><rect width="26" height="26" rx="7" fill="#14171F"/><path d="M5 17 L10 11 L14 14 L21 7" fill="none" stroke="#fff" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"/><circle cx="21" cy="7" r="2" fill="#E2626C"/></svg>`;

export function mountChrome(active) {
  const nav = [['index.html', '오늘의 국면', 'home'], ['patterns.html', '패턴 탐색', 'patterns'], ['guide.html', '분류 기준', 'guide']];
  const head = document.createElement('header');
  head.className = 'site-head';
  head.innerHTML = `<div class="wrap">
    <a class="logo" href="index.html">${LOGO}<span>차트결</span></a>
    <nav class="nav" aria-label="주 메뉴">${nav.map(([href, label, key]) => `<a href="${href}"${key === active ? ' aria-current="page"' : ''}>${label}</a>`).join('')}</nav>
    <div class="search" role="search">
      <label for="q" class="sr" style="position:absolute;left:-9999px">종목 검색</label>
      <input id="q" type="search" placeholder="종목명 또는 코드" autocomplete="off" aria-controls="qres">
      <ul id="qres" hidden></ul>
    </div></div>`;
  document.body.prepend(head);

  const foot = document.createElement('footer');
  foot.className = 'disclaimer';
  foot.innerHTML = `<div class="wrap">
    <p>본 서비스는 과거 일봉 데이터를 공개된 규칙에 따라 분류한 결과이며 투자 권유나 종목 추천이 아닙니다. 해설은 AI가 계산된 지표만 인용해 작성하며, 투자 판단과 책임은 이용자에게 있습니다.</p>
    <p id="foot-src" class="small"></p>
    <p id="foot-meta" class="small"></p>
    <p class="small"><a href="guide.html">분류 기준 보기</a></p></div>`;
  document.body.append(foot);
  setupSearch();
}

// 데이터 출처 표기: data_source = {name, url?, note?} (배치가 JSON에 넣는다)
export function sourceText(src) {
  if (!src?.name) return '시세 출처: 표기 준비 중';
  const name = src.url ? `<a href="${esc(src.url)}" rel="noopener" target="_blank">${esc(src.name)}</a>` : esc(src.name);
  return `시세 출처: ${name}${src.note ? ` · ${esc(src.note)}` : ''}`;
}

export function setMeta(d) {
  const src = document.getElementById('foot-src');
  if (src && d) src.innerHTML = `${sourceText(d.data_source)}. 분류·지표·해설은 차트결이 원 시세로 계산한 값입니다.`;
  const el = document.getElementById('foot-meta');
  if (el && d) el.textContent = `기준일 ${dot(d.asof)} 장 마감 · 규칙 ${d.rule_ver}${d.generated_at ? ` · 생성 ${d.generated_at.slice(0, 16).replace('T', ' ')}` : ''}${d.sample ? ' · 샘플 데이터' : ''}`;
}

function setupSearch() {
  const input = document.getElementById('q'), list = document.getElementById('qres');
  let items = null, sel = -1;
  const render = (q) => {
    if (!q) { list.hidden = true; return; }
    const hits = items.filter((s) => s.n.includes(q) || s.t.startsWith(q)).slice(0, 12);
    sel = -1;
    list.innerHTML = hits.length
      ? hits.map((s) => `<li><a href="stock.html?t=${s.t}"><span><b>${esc(s.n)}</b> <span class="muted small">${s.t}</span></span>${rchip(s.r)}</a></li>`).join('')
      : '<li class="empty small">결과 없음</li>';
    list.hidden = false;
  };
  input.addEventListener('focus', async () => { if (!items) items = (await getJSON('stocks/index.json')).stocks; });
  input.addEventListener('input', async () => { if (!items) items = (await getJSON('stocks/index.json')).stocks; render(input.value.trim()); });
  input.addEventListener('keydown', (e) => {
    const links = [...list.querySelectorAll('a')];
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault();
      sel = Math.max(0, Math.min(links.length - 1, sel + (e.key === 'ArrowDown' ? 1 : -1)));
      links.forEach((a, i) => a.classList.toggle('active', i === sel));
    } else if (e.key === 'Enter' && links.length) {
      location.href = links[Math.max(0, sel)].href;
    } else if (e.key === 'Escape') list.hidden = true;
  });
  document.addEventListener('click', (e) => { if (!e.target.closest('.search')) list.hidden = true; });
}

export function fail(el, err) {
  console.error(err);
  el.innerHTML = `<div class="card empty">데이터를 불러오지 못했습니다. 잠시 뒤 다시 열어 주세요.<br><span class="small">${esc(err.message)}</span></div>`;
}
