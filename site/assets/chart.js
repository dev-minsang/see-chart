// 일봉 캔들 차트 (의존성 없음, canvas)
// series: {d,o,h,l,c,v,ma20,ma60,ma120,regime} 열 단위 배열
import { REGIME, won } from './common.js';

const UP = '#D0222F', DOWN = '#1D5FD1', GRID = '#EEF0F3', AXIS = '#7A8494';
const MA = { ma20: '#F0A020', ma60: '#2E9E6A', ma120: '#8B5CF6' };
const PAD = { l: 8, r: 64, t: 12, b: 24 };

export class CandleChart {
  constructor(box, series, { patterns = [] } = {}) {
    this.box = box; this.s = series; this.patterns = patterns;
    this.canvas = document.createElement('canvas');
    this.canvas.setAttribute('role', 'img');
    this.tip = document.createElement('div'); this.tip.className = 'tip';
    box.append(this.canvas, this.tip);
    this.dateIdx = new Map(series.d.map((d, i) => [d, i]));
    this.setRange(120);
    this.hover = -1;
    new ResizeObserver(() => this.draw()).observe(box);
    this.canvas.addEventListener('pointermove', (e) => this.onMove(e));
    this.canvas.addEventListener('pointerleave', () => { this.hover = -1; this.tip.style.display = 'none'; this.draw(); });
  }

  setRange(n) {
    const len = this.s.d.length;
    this.end = len; this.start = Math.max(0, len - (n === 'all' ? len : n));
    this.canvas.setAttribute('aria-label', `일봉 차트, ${this.s.d[this.start]}부터 ${this.s.d[len - 1]}까지`);
    this.draw();
  }

  geom() {
    const w = this.box.clientWidth, h = this.box.clientHeight;
    const plotW = w - PAD.l - PAD.r;
    const strip = 10, volH = Math.round((h - PAD.t - PAD.b) * 0.18);
    const priceH = h - PAD.t - PAD.b - volH - strip - 12;
    return { w, h, plotW, priceTop: PAD.t, priceH, volTop: PAD.t + priceH + 6, volH, stripTop: PAD.t + priceH + 6 + volH + 6, strip };
  }

  draw() {
    const g = this.geom(); if (g.w <= 0) return;
    const dpr = window.devicePixelRatio || 1;
    const c = this.canvas; c.width = g.w * dpr; c.height = g.h * dpr;
    const ctx = c.getContext('2d'); ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, g.w, g.h);
    const { s, start, end } = this;
    const n = end - start, bw = g.plotW / n;
    const x = (i) => PAD.l + (i - start + 0.5) * bw;
    this.x = x; this.bw = bw; this.g = g;

    // 가격 범위
    let lo = Infinity, hi = -Infinity, vmax = 0;
    for (let i = start; i < end; i++) {
      lo = Math.min(lo, s.l[i]); hi = Math.max(hi, s.h[i]); vmax = Math.max(vmax, s.v[i]);
      for (const k of ['ma20', 'ma60', 'ma120']) if (s[k][i] != null) { lo = Math.min(lo, s[k][i]); hi = Math.max(hi, s[k][i]); }
    }
    const padP = (hi - lo) * 0.06; lo -= padP; hi += padP;
    const y = (p) => g.priceTop + (1 - (p - lo) / (hi - lo)) * g.priceH;
    this.y = y; this.lo = lo; this.hi = hi;

    // 국면 배경과 아래 띠
    let runStart = start;
    for (let i = start + 1; i <= end; i++) {
      if (i === end || s.regime[i] !== s.regime[runStart]) {
        const R = REGIME[s.regime[runStart]] || REGIME.NA;
        const x0 = PAD.l + (runStart - start) * bw, x1 = PAD.l + (i - start) * bw;
        ctx.fillStyle = R.band; ctx.fillRect(x0, g.priceTop, x1 - x0, g.priceH);
        ctx.fillStyle = R.color; ctx.fillRect(x0, g.stripTop, x1 - x0, g.strip);
        runStart = i;
      }
    }

    // 격자와 가격축
    ctx.font = '11px system-ui, sans-serif'; ctx.textBaseline = 'middle';
    const ticks = niceTicks(lo, hi, 5);
    for (const t of ticks) {
      const yy = Math.round(y(t)) + 0.5;
      ctx.strokeStyle = GRID; ctx.lineWidth = 1; ctx.beginPath(); ctx.moveTo(PAD.l, yy); ctx.lineTo(PAD.l + g.plotW, yy); ctx.stroke();
      ctx.fillStyle = AXIS; ctx.textAlign = 'left'; ctx.fillText(won(t), PAD.l + g.plotW + 8, yy);
    }
    // 월 눈금
    ctx.textAlign = 'center'; ctx.textBaseline = 'top';
    let lastM = null, lastX = -99;
    for (let i = start; i < end; i++) {
      const m = s.d[i].slice(0, 7);
      if (m !== lastM) {
        const xx = x(i);
        if (lastM !== null && xx - lastX > 44) {
          ctx.strokeStyle = GRID; ctx.beginPath(); ctx.moveTo(Math.round(xx) + 0.5, g.priceTop); ctx.lineTo(Math.round(xx) + 0.5, g.priceTop + g.priceH); ctx.stroke();
          const mm = +m.slice(5);
          ctx.fillStyle = AXIS; ctx.fillText(mm === 1 ? `${m.slice(0, 4)}년` : `${mm}월`, xx, g.h - PAD.b + 6);
          lastX = xx;
        }
        lastM = m;
      }
    }

    // 거래량
    for (let i = start; i < end; i++) {
      const up = s.c[i] >= s.o[i];
      const vh = (s.v[i] / vmax) * g.volH;
      ctx.fillStyle = up ? 'rgba(208,34,47,.35)' : 'rgba(29,95,209,.35)';
      ctx.fillRect(x(i) - Math.max(1, bw * 0.35), g.volTop + g.volH - vh, Math.max(1, bw * 0.7), vh);
    }

    // 이동평균
    for (const [k, col] of Object.entries(MA)) {
      ctx.strokeStyle = col; ctx.lineWidth = 1.4; ctx.beginPath(); let on = false;
      for (let i = start; i < end; i++) {
        const v = s[k][i]; if (v == null) { on = false; continue; }
        on ? ctx.lineTo(x(i), y(v)) : ctx.moveTo(x(i), y(v)); on = true;
      }
      ctx.stroke();
    }

    // 캔들
    const cw = Math.max(1, Math.min(14, bw * 0.7));
    for (let i = start; i < end; i++) {
      const up = s.c[i] >= s.o[i], col = up ? UP : DOWN, xx = Math.round(x(i)) + 0.5;
      ctx.strokeStyle = col; ctx.fillStyle = col; ctx.lineWidth = 1;
      ctx.beginPath(); ctx.moveTo(xx, y(s.h[i])); ctx.lineTo(xx, y(s.l[i])); ctx.stroke();
      const top = y(Math.max(s.o[i], s.c[i])), bot = y(Math.min(s.o[i], s.c[i]));
      ctx.fillRect(xx - cw / 2, top, cw, Math.max(1, bot - top));
    }

    this.drawPatterns(ctx);

    // 십자선
    if (this.hover >= start && this.hover < end) {
      const xx = Math.round(x(this.hover)) + 0.5;
      ctx.strokeStyle = 'rgba(20,23,31,.35)'; ctx.setLineDash([3, 3]);
      ctx.beginPath(); ctx.moveTo(xx, g.priceTop); ctx.lineTo(xx, g.stripTop + g.strip); ctx.stroke();
      ctx.setLineDash([]);
    }
  }

  drawPatterns(ctx) {
    const { start, end } = this;
    const xi = (d) => { const i = this.dateIdx.get(d); return i == null ? null : i; };
    for (const p of this.patterns) {
      const col = p.status === 'INVALID' ? '#9AA1AD' : '#5B3FA8';
      ctx.strokeStyle = col; ctx.fillStyle = col; ctx.lineWidth = 1.6;
      for (const ln of p.lines || []) {
        const a = xi(ln.from.d), b = xi(ln.to.d); if (a == null || b == null || b < start) continue;
        ctx.setLineDash(ln.name === 'neckline' ? [6, 4] : []);
        ctx.beginPath(); ctx.moveTo(this.x(Math.max(a, start)), this.y(interp(ln, a, b, Math.max(a, start)))); ctx.lineTo(this.x(b), this.y(ln.to.p)); ctx.stroke();
        ctx.setLineDash([]);
        if (ln.name === 'neckline') {
          ctx.font = '600 11px system-ui, sans-serif'; ctx.textAlign = 'right'; ctx.textBaseline = 'bottom';
          ctx.fillText(`넥라인 ${won(ln.to.p)}`, this.x(b) - 4, this.y(ln.to.p) - 4);
        }
      }
      // 꼭짓점 연결선
      const pts = (p.points || []).map((q) => ({ ...q, i: xi(q.d) })).filter((q) => q.i != null && q.i >= start && q.i < end);
      if (p.pattern !== 'TRIANGLE' && pts.length > 1) {
        ctx.globalAlpha = 0.5; ctx.beginPath();
        pts.forEach((q, k) => k ? ctx.lineTo(this.x(q.i), this.y(q.p)) : ctx.moveTo(this.x(q.i), this.y(q.p)));
        ctx.stroke(); ctx.globalAlpha = 1;
      }
      ctx.font = '600 11px system-ui, sans-serif'; ctx.textAlign = 'center';
      for (const q of pts) {
        const xx = this.x(q.i), yy = this.y(q.p);
        ctx.beginPath(); ctx.arc(xx, yy, 3.5, 0, Math.PI * 2); ctx.fill();
        if (q.label) {
          const above = q.p >= (this.lo + this.hi) / 2 ? true : !/저점/.test(q.label);
          ctx.textBaseline = above ? 'bottom' : 'top';
          ctx.fillText(q.label, xx, yy + (above ? -7 : 7));
        }
      }
    }
  }

  onMove(e) {
    const r = this.canvas.getBoundingClientRect();
    const mx = e.clientX - r.left;
    const i = this.start + Math.floor((mx - PAD.l) / this.bw);
    if (i < this.start || i >= this.end) { this.tip.style.display = 'none'; return; }
    this.hover = i; this.draw();
    const s = this.s, prev = i > 0 ? s.c[i - 1] : s.o[i];
    const ch = ((s.c[i] / prev - 1) * 100);
    const R = REGIME[s.regime[i]] || REGIME.NA;
    this.tip.innerHTML = `<b>${s.d[i]}</b> · <span style="color:${R.color === '#8A93A3' ? '#C9CED6' : R.color}">●</span> ${R.ko}<br>
      시 ${won(s.o[i])} 고 ${won(s.h[i])}<br>저 ${won(s.l[i])} 종 ${won(s.c[i])} <span style="color:${ch >= 0 ? '#FF8A93' : '#8DB4FF'}">${ch >= 0 ? '+' : ''}${ch.toFixed(2)}%</span><br>
      거래량 ${won(s.v[i])}`;
    this.tip.style.display = 'block';
    const tw = this.tip.offsetWidth, x = this.x(i);
    this.tip.style.left = `${x + 14 + tw > this.g.w ? x - tw - 14 : x + 14}px`;
    this.tip.style.top = `${PAD.t + 6}px`;
  }
}

function interp(ln, a, b, i) {
  if (b === a) return ln.to.p;
  return ln.from.p + (ln.to.p - ln.from.p) * ((i - a) / (b - a));
}

function niceTicks(lo, hi, count) {
  const raw = (hi - lo) / count, mag = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => s >= raw);
  const out = [];
  for (let t = Math.ceil(lo / step) * step; t <= hi; t += step) out.push(t);
  return out;
}
