// 국면 비중 흐름: 최근 N거래일 동안 국면별 종목 비중(100% 누적 영역).
// 아래부터 대세 상승 → 상승 전환 → 횡보 → 하락 전환 → 대세 하락 순으로 쌓아,
// 상승 전환 층의 윗선 높이가 곧 "상승 쪽 비중"이 되게 한다.
import { REGIME, esc, md } from './common.js';

const STACK = ['UP_STRONG', 'UP_TURN', 'RANGE', 'DOWN_TURN', 'DOWN_STRONG'];
const W = 600, H = 170;

export const upShare = (b) => { const t = STACK.reduce((a, k) => a + (b[k] || 0), 0); return t ? ((b.UP_STRONG || 0) + (b.UP_TURN || 0)) / t * 100 : null; };
export const downShare = (b) => { const t = STACK.reduce((a, k) => a + (b[k] || 0), 0); return t ? ((b.DOWN_STRONG || 0) + (b.DOWN_TURN || 0)) / t * 100 : null; };

export function breadthHtml(rows) {
  if (!rows?.length || rows.length < 2) return '<p class="small muted" style="margin:10px 0 0">흐름을 그릴 만큼 쌓인 날짜가 아직 없어요.</p>';
  const n = rows.length, x = (i) => (i / (n - 1)) * W;
  const tot = rows.map((b) => STACK.reduce((a, k) => a + (b[k] || 0), 0) || 1);
  // 층별 누적 경계(0~1)
  const cum = rows.map((b, i) => { let acc = 0; return STACK.map((k) => (acc += (b[k] || 0) / tot[i])); });
  const yv = (v) => (H - v * H).toFixed(2);
  const layers = STACK.map((k, li) => {
    const top = rows.map((_, i) => `${x(i).toFixed(2)},${yv(cum[i][li])}`);
    const bot = rows.map((_, i) => `${x(i).toFixed(2)},${yv(li ? cum[i][li - 1] : 0)}`).reverse();
    return `<polygon class="ph-${k}" points="${[...top, ...bot].join(' ')}" fill="var(--bc)"/>`;
  }).join('');
  const upLine = rows.map((_, i) => `${x(i).toFixed(2)},${yv(cum[i][1])}`).join(' ');
  // 월이 바뀌는 첫날에 날짜 눈금
  const ticks = rows.map((b, i) => ({ i, m: b.d.slice(5, 7) })).filter((t, k, a) => k === 0 || t.m !== a[k - 1].m);
  return `
  <div class="br-plot" data-n="${n}">
    <svg viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" role="img" aria-label="최근 ${n}거래일 국면 비중 흐름. 상승 쪽 비중 ${upShare(rows[0]).toFixed(0)}%에서 ${upShare(rows[n - 1]).toFixed(0)}%로">
      <g class="br-layers">${layers}</g>
      <line x1="0" x2="${W}" y1="${H / 2}" y2="${H / 2}" class="br-mid" vector-effect="non-scaling-stroke"/>
      <polyline points="${upLine}" class="br-up" vector-effect="non-scaling-stroke"/>
    </svg>
    <div class="br-y"><span style="top:0">100%</span><span style="top:50%">50%</span><span style="top:100%">0%</span></div>
    <div class="br-hover" hidden><i></i><div class="br-tip"></div></div>
  </div>
  <div class="br-x">${ticks.map((t) => `<span style="left:${(t.i / (n - 1)) * 100}%">${Number(t.m)}월</span>`).join('')}</div>`;
}

export function bindBreadth(root, rows) {
  const plot = root.querySelector('.br-plot');
  if (!plot) return;
  const hov = plot.querySelector('.br-hover'), tip = plot.querySelector('.br-tip'), n = rows.length;
  const show = (clientX) => {
    const r = plot.getBoundingClientRect();
    const i = Math.max(0, Math.min(n - 1, Math.round(((clientX - r.left) / r.width) * (n - 1))));
    const b = rows[i], t = STACK.reduce((a, k) => a + (b[k] || 0), 0) || 1;
    hov.hidden = false;
    hov.style.left = `${(i / (n - 1)) * 100}%`;
    tip.innerHTML = `<b>${esc(md(b.d))}</b> · 상승 쪽 ${upShare(b).toFixed(0)}%<br>${[...STACK].map((k) => `<span class="ph-${k}"><i></i>${REGIME[k].ko} ${((b[k] || 0) / t * 100).toFixed(0)}%</span>`).join('<br>')}`;
    tip.classList.toggle('left', i > n * 0.6);
  };
  plot.addEventListener('pointermove', (e) => show(e.clientX));
  plot.addEventListener('pointerdown', (e) => show(e.clientX));
  plot.addEventListener('pointerleave', () => { hov.hidden = true; });
}
