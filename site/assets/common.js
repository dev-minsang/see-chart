// 공통: 라벨, 색, 데이터 로딩, 머리글·바닥글, 작은 그림
export const DATA = './data';

export const REGIME = {
  UP_STRONG:   { ko: '대세 상승', arrow: '▲▲', v: '--ph-strong-up',   desc: '이동평균선이 위로 벌어진 상태', read: '이평선이 정배열이고 힘 있게 오르는 중입니다.' },
  UP_TURN:     { ko: '상승 전환', arrow: '▲',  v: '--ph-turn-up',     desc: '바닥을 지나 방향이 바뀐 상태', read: '하락이나 횡보를 벗어나 오르기 시작한 상태입니다. 장기 배열은 아직 완성 전이에요.' },
  RANGE:       { ko: '횡보',     arrow: '▶',  v: '--ph-flat',        desc: '방향 없이 박스권에서 움직이는 상태', read: '방향 없이 일정 범위를 오가고 있습니다.' },
  DOWN_TURN:   { ko: '하락 전환', arrow: '▼',  v: '--ph-turn-down',   desc: '고점을 지나 방향이 바뀐 상태', read: '상승이나 횡보에서 꺾여 내리기 시작한 상태입니다. 장기 배열은 아직 유지돼요.' },
  DOWN_STRONG: { ko: '대세 하락', arrow: '▼▼', v: '--ph-strong-down', desc: '이동평균선이 아래로 벌어진 상태', read: '이평선이 역배열이고 힘 있게 내리는 중입니다.' },
  NA:          { ko: '데이터 부족', arrow: '·', v: '--ink-3',          desc: '상장 120거래일 전', read: '판정에 필요한 기간이 모자라 국면을 정하지 않았습니다.' },
};
export const REGIME_ORDER = ['UP_STRONG', 'UP_TURN', 'RANGE', 'DOWN_TURN', 'DOWN_STRONG'];

export const TAG = {
  SURGE: '급등', PLUNGE: '급락', VOL_SPIKE: '거래량 폭증', HIGH_52W: '52주 신고가', LOW_52W: '52주 신저가',
  BOX_BREAK: '박스권 돌파', PULLBACK: '눌림목', REBOUND: '기술적 반등',
  GAP_UP: '상승 갭', GAP_DOWN: '하락 갭',
};
export const HOT_TAGS = new Set(['SURGE', 'VOL_SPIKE', 'HIGH_52W', 'BOX_BREAK']);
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
export const cssVar = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();

export function longDate(iso) {
  if (!iso) return '';
  const d = new Date(`${iso}T00:00:00`);
  return `${d.getFullYear()}년 ${d.getMonth() + 1}월 ${d.getDate()}일 ${'일월화수목금토'[d.getDay()]}요일`;
}
export function pct(v, digits = 2) {
  if (v == null) return '<span class="flat">–</span>';
  const cls = v > 0 ? 'up' : v < 0 ? 'down' : 'flat';
  return `<span class="${cls} num">${v > 0 ? '+' : v < 0 ? '−' : ''}${Math.abs(v).toFixed(digits)}%</span>`;
}
export const badge = (code) => `<span class="badge ph-${code}"><span class="dot"></span>${REGIME[code]?.arrow ?? ''} ${REGIME[code]?.ko ?? code}</span>`;
export function regimeMove(prev, cur) {
  if (!prev || prev === cur) return `<span class="move">${badge(cur)}<span class="keep">유지</span></span>`;
  return `<span class="move"><span class="from">${REGIME[prev]?.ko ?? prev} →</span>${badge(cur)}</span>`;
}
// 국면 지속 거래일: 1이면 "오늘 전환", 아니면 "n거래일째"
export const daysText = (d) => d == null ? '' : d <= 1 ? '전환 첫날' : `${d.toLocaleString()}거래일째`;
// 국면 순서(강세 → 약세). 전환 방향 판단에 쓴다
export const REGIME_RANK = { UP_STRONG: 0, UP_TURN: 1, RANGE: 2, DOWN_TURN: 3, DOWN_STRONG: 4 };

// 내 종목: 로그인 없이 이 브라우저에만 저장(localStorage). 서버로 보내지 않는다
const WATCH_KEY = 'watch';
export function getWatch() {
  try { const v = JSON.parse(localStorage.getItem(WATCH_KEY) || '[]'); return Array.isArray(v) ? v.filter((t) => /^\d{6}$/.test(t)) : []; } catch { return []; }
}
export function toggleWatch(t) {
  const cur = getWatch(), on = !cur.includes(t);
  const next = on ? [...cur, t] : cur.filter((x) => x !== t);
  try { localStorage.setItem(WATCH_KEY, JSON.stringify(next)); } catch { /* 저장 불가: 무시 */ }
  return on;
}
const STAR = (on) => `<svg width="17" height="17" viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3.6l2.6 5.3 5.8.8-4.2 4.1 1 5.8L12 16.9l-5.2 2.7 1-5.8-4.2-4.1 5.8-.8z" fill="${on ? 'currentColor' : 'none'}" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round"/></svg>`;
export function starButton(t, name, { label = false } = {}) {
  const on = getWatch().includes(t);
  return `<button type="button" class="star${label ? ' with-label' : ''}" data-star="${t}" aria-pressed="${on}" aria-label="${esc(name)} 내 종목${on ? '에서 빼기' : '에 담기'}" title="내 종목${on ? '에서 빼기' : '에 담기'}">${STAR(on)}${label ? `<span>${on ? '내 종목' : '내 종목에 담기'}</span>` : ''}</button>`;
}
// 별 버튼 위임 처리. 링크 안에 있어도 이동하지 않게 막는다
export function bindStars(root, onChange) {
  root.addEventListener('click', (e) => {
    const b = e.target.closest('[data-star]');
    if (!b) return;
    e.preventDefault(); e.stopPropagation();
    const on = toggleWatch(b.dataset.star);
    const name = b.getAttribute('aria-label').replace(/ 내 종목.*$/, '');
    b.setAttribute('aria-pressed', String(on));
    b.setAttribute('aria-label', `${name} 내 종목${on ? '에서 빼기' : '에 담기'}`);
    b.title = `내 종목${on ? '에서 빼기' : '에 담기'}`;
    b.innerHTML = STAR(on) + (b.classList.contains('with-label') ? `<span>${on ? '내 종목' : '내 종목에 담기'}</span>` : '');
    onChange?.(b.dataset.star, on);
  });
}

// 기준 시각: "12월 15일 장 마감 기준 · 12월 16일 업데이트"
export function asofLine(d) {
  const m = (iso) => { const x = new Date(`${iso.slice(0, 10)}T00:00:00`); return `${x.getMonth() + 1}월 ${x.getDate()}일`; };
  const upd = d.generated_at ? ` · ${m(d.generated_at)} ${d.generated_at.slice(11, 16)} 업데이트` : '';
  return `${longDate(d.asof)} 장 마감 기준${upd}`;
}

export const tagHtml = (t) => `<span class="tag${HOT_TAGS.has(t) ? ' hot' : ''}">${TAG[t] ?? t}</span>`;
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

export function sparkline(values, { w = 92, h = 30, v = '--ink-3' } = {}) {
  if (!values?.length) return '';
  const n = values.length, step = w / Math.max(1, n - 1), y = (x) => (h - 3 - (x / 100) * (h - 6)).toFixed(1);
  const pts = values.map((x, i) => `${(i * step).toFixed(1)},${y(x)}`).join(' ');
  return `<svg class="spark" width="${w}" height="${h}" viewBox="0 0 ${w} ${h}" aria-hidden="true" style="color:var(${v})"><polyline fill="none" stroke="currentColor" stroke-width="1.6" stroke-linejoin="round" points="${pts}"/><circle cx="${((n - 1) * step).toFixed(1)}" cy="${y(values[n - 1])}" r="2.4" fill="currentColor"/></svg>`;
}
export const sparkVar = (code, chg) => REGIME[code] && code !== 'NA' ? REGIME[code].v : chg > 0 ? '--up' : chg < 0 ? '--down' : '--ink-3';

// 패턴 모양 아이콘 (카드·상세용). currentColor로 그린다
export function patternGlyph(code, { w = 120, h = 40, neck = false } = {}) {
  const P = {
    DOUBLE_BOTTOM: [[0, 5], [25, 35], [50, 15], [75, 35], [100, 5]],
    DOUBLE_TOP: [[0, 35], [25, 5], [50, 25], [75, 5], [100, 35]],
    HEAD_SHOULDERS: [[0, 35], [17, 15], [33, 26], [50, 3], [67, 26], [83, 15], [100, 37]],
    TRIANGLE: [[0, 3], [15, 37], [32, 9], [48, 31], [63, 14], [77, 26], [90, 19], [100, 4]],
    CUP_HANDLE: [[0, 6], [10, 15], [22, 29], [38, 35], [55, 32], [70, 19], [82, 7], [88, 13], [94, 17], [100, 4]],
  }[code] || [];
  const pts = P.map(([x, y]) => `${(x / 100) * w},${(y / 40) * h}`).join(' ');
  const ny = { DOUBLE_BOTTOM: 15, DOUBLE_TOP: 25, HEAD_SHOULDERS: 26 }[code];
  const nl = neck && ny ? `<line x1="0" x2="${w}" y1="${(ny / 40) * h}" y2="${(ny / 40) * h}" stroke="var(--warn)" stroke-width="1.5" stroke-dasharray="5 4"/>` : '';
  return `<svg viewBox="0 0 ${w} ${h}" preserveAspectRatio="none" aria-hidden="true">${nl}<polyline fill="none" stroke="currentColor" stroke-width="2.4" stroke-linejoin="round" stroke-linecap="round" vector-effect="non-scaling-stroke" points="${pts}"/></svg>`;
}

const ICON_SEARCH = '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" aria-hidden="true"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/></svg>';
export { ICON_SEARCH };
const ICON_THEME = '<svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M12 3a9 9 0 0 0 0 18z" fill="currentColor"/></svg>';

export function mountChrome(active, { search = true } = {}) {
  // 메뉴는 로고(→첫 화면)·검색·전체 종목만. 판정 기준·패턴 탐색은 바닥글과 종목 화면 링크로 연결한다.
  const nav = [['/stocks', '전체 종목', 'stocks']];
  const head = document.createElement('header');
  head.className = 'topbar';
  head.innerHTML = `<div class="topbar-in">
    <a class="wordmark" href="index.html" aria-label="see-chart 첫 화면"><span class="bars" aria-hidden="true"><i></i><i></i><i></i><i></i><i></i></span>see-chart</a>
    <span class="sample-chip" id="sample-chip" hidden>샘플 데이터</span>
    <nav class="nav" aria-label="주 메뉴">${nav.map(([href, label, key]) => `<a href="${href}"${key === active ? ' aria-current="page"' : ''}>${label}</a>`).join('')}</nav>
    <div class="gsearch" role="search"${search ? '' : ' hidden'}>
      <label for="q" class="sr">종목 검색</label>${ICON_SEARCH}
      <input id="q" type="search" placeholder="종목명·코드" autocomplete="off" aria-controls="qres">
      <ul id="qres" hidden></ul>
    </div>
    <button type="button" class="icon-btn" id="theme-toggle" aria-label="다크 모드 전환" title="다크 모드 전환">${ICON_THEME}</button>
  </div>`;
  document.body.prepend(head);

  const foot = document.createElement('footer');
  foot.className = 'site';
  foot.innerHTML = `<div><b>see-chart</b> · 코스피 보통주 일봉 국면 진단 · 예측·추천 아님</div>
    <div id="foot-src"></div>
    <div>과거 일봉을 공개된 규칙으로 분류한 결과이며 투자 권유·예측·추천이 아닙니다. 해설은 AI가 계산된 지표만 인용해 쓰고, 투자 판단과 책임은 이용자에게 있습니다.</div>
    <div id="foot-meta"></div>
    <div><a href="/guide.html">판정 기준</a> · <a href="/patterns.html">패턴 탐색</a> · <a href="/s/">종목 색인</a> · <a href="/disclaimer.html">투자 유의 고지</a> · <a href="/privacy.html">개인정보처리방침</a></div>`;
  document.body.append(foot);
  setupTheme();
  bindSearch(document.getElementById('q'), document.getElementById('qres'), '.gsearch');
}

function setupTheme() {
  const root = document.documentElement;
  const saved = localStorage.getItem('theme');
  if (saved === 'dark' || saved === 'light') root.setAttribute('data-theme', saved);
  const mq = matchMedia('(prefers-color-scheme: dark)');
  const notify = () => window.dispatchEvent(new Event('themechange'));
  document.getElementById('theme-toggle').addEventListener('click', () => {
    const cur = root.getAttribute('data-theme');
    const isDark = cur ? cur === 'dark' : mq.matches;
    const next = isDark ? 'light' : 'dark';
    root.setAttribute('data-theme', next);
    localStorage.setItem('theme', next);
    notify();
  });
  mq.addEventListener('change', notify);
}

// 데이터 출처 표기: data_source = {name, url?, note?} (배치가 JSON에 넣는다)
export function sourceText(src) {
  if (!src?.name) return '출처: 표기 준비 중';
  const name = src.url ? `<a href="${esc(src.url)}" rel="noopener" target="_blank">${esc(src.name)}</a>` : esc(src.name);
  return `출처: ${name}${src.note ? ` · ${esc(src.note)}` : ''}`;
}

export function setMeta(d) {
  if (!d) return;
  const src = document.getElementById('foot-src');
  if (src) src.innerHTML = `${sourceText(d.data_source)}. 분류·지표·해설은 see-chart가 원 시세로 계산한 값입니다.`;
  const el = document.getElementById('foot-meta');
  if (el) el.textContent = `기준일 ${dot(d.asof)} 장 마감 · 규칙 ${d.rule_ver}${d.generated_at ? ` · 생성 ${d.generated_at.slice(0, 16).replace('T', ' ')}` : ''}`;
  if (d.sample) document.getElementById('sample-chip').hidden = false;
}

// 종목 검색 상자(머리글·첫 화면 공용): input 에 입력하면 list 에 후보를 띄운다
export function bindSearch(input, list, boxSel) {
  let items = null, sel = -1;
  const load = async () => { if (!items) items = (await getJSON('stocks/index.json')).stocks; };
  const render = (q) => {
    if (!q) { list.hidden = true; return; }
    const hits = items.filter((s) => s.n.includes(q) || s.t.startsWith(q)).slice(0, 12);
    sel = -1;
    list.innerHTML = hits.length
      ? hits.map((s) => `<li><a href="stock.html?t=${s.t}"><span><b>${esc(s.n)}</b> <span class="small" style="color:var(--ink-3)">${s.t}</span></span>${badge(s.r)}</a></li>`).join('')
      : '<li class="empty small" style="padding:14px">결과 없음</li>';
    list.hidden = false;
  };
  input.addEventListener('focus', load);
  input.addEventListener('input', async () => { await load(); render(input.value.trim()); });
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
  document.addEventListener('click', (e) => { if (!e.target.closest(boxSel)) list.hidden = true; });
}

export function fail(el, err) {
  console.error(err);
  el.innerHTML = `<div class="card empty" style="margin-top:30px">데이터를 불러오지 못했습니다. 잠시 뒤 다시 열어 주세요.<br><span class="small">${esc(err.message)}</span></div>`;
}
