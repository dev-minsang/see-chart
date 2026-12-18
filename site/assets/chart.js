// 일봉 차트: TradingView Lightweight Charts (Apache-2.0, 출처 표기 필요 → attributionLogo + 차트 아래 문구)
// series: {d,o,h,l,c,v,ma20,ma60,ma120,regime} 열 단위 배열
import { createChart, CandlestickSeries, HistogramSeries, LineSeries, LineStyle, CrosshairMode, createSeriesMarkers }
  from './vendor/lightweight-charts.standalone.production.mjs';
import { REGIME, won, cssVar } from './common.js';

export const MA = { ma20: '#f79009', ma60: '#7a5af8', ma120: '#12b76a' };
const MA_LABEL = { ma20: '20일', ma60: '60일', ma120: '120일' };
const FONT = 'IBM Plex Sans KR, Pretendard Variable, Pretendard, -apple-system, system-ui, sans-serif';
const alpha = (hex, a) => /^#[0-9a-f]{6}$/i.test(hex) ? hex + Math.round(a * 255).toString(16).padStart(2, '0') : hex;

export class CandleChart {
  // notes: 국면 전환 주석 [{d, regime, text}] — 범례 대신 그날 캔들 위에 직접 붙인다
  constructor(box, s, { patterns = [], notes = [] } = {}) {
    this.box = box; this.s = s; this.patterns = patterns; this.notes = notes;
    this.tip = document.createElement('div'); this.tip.className = 'chart-tip';
    box.append(this.tip);
    box.setAttribute('role', 'img');
    box.setAttribute('aria-label', `일봉 차트, ${s.d[0]}부터 ${s.d[s.d.length - 1]}까지`);
    this.idx = new Map(s.d.map((d, i) => [d, i]));

    this.chart = createChart(box, {
      autoSize: true,
      layout: { background: { color: 'transparent' }, fontFamily: FONT, fontSize: 11, attributionLogo: true },
      rightPriceScale: { borderVisible: false, scaleMargins: { top: 0.06, bottom: 0.26 } },
      timeScale: { borderVisible: false, rightOffset: 3, minBarSpacing: 1.5 },
      crosshair: { mode: CrosshairMode.Normal },
      localization: {
        locale: 'ko-KR',
        priceFormatter: (p) => won(p),
        timeFormatter: (t) => (typeof t === 'string' ? t : '').replaceAll('-', '.'),
      },
      handleScale: { axisPressedMouseMove: { time: true, price: false } },
    });

    // 국면 띠(맨 아래 얇은 막대), 거래량, 이평선, 캔들 순으로 쌓는다
    this.regime = this.chart.addSeries(HistogramSeries, { priceScaleId: 'regime', priceLineVisible: false, lastValueVisible: false, base: 0 });
    this.chart.priceScale('regime').applyOptions({ scaleMargins: { top: 0.965, bottom: 0 }, visible: false });
    this.vol = this.chart.addSeries(HistogramSeries, { priceScaleId: 'vol', priceLineVisible: false, lastValueVisible: false, priceFormat: { type: 'volume' } });
    this.chart.priceScale('vol').applyOptions({ scaleMargins: { top: 0.78, bottom: 0.045 }, visible: false });
    this.ma = Object.fromEntries(Object.entries(MA).map(([k, color]) => [k, this.chart.addSeries(LineSeries, {
      color, lineWidth: 1.5, priceLineVisible: false, lastValueVisible: true, title: MA_LABEL[k], crosshairMarkerVisible: false })]));
    this.candle = this.chart.addSeries(CandlestickSeries, { borderVisible: false, priceLineVisible: false });

    for (const [k, ser] of Object.entries(this.ma)) {
      ser.setData(s.d.map((d, i) => s[k][i] == null ? { time: d } : { time: d, value: s[k][i] }));
    }
    this.extra = [];
    this.applyTheme();
    this.drawPatterns();
    this.setRange(120);

    this.chart.subscribeCrosshairMove((p) => this.onMove(p));
    window.addEventListener('themechange', () => this.applyTheme());
  }

  applyTheme() {
    const s = this.s, up = cssVar('--up'), down = cssVar('--down'), ink3 = cssVar('--ink-3'), line = cssVar('--line');
    this.chart.applyOptions({
      layout: { textColor: ink3 },
      grid: { vertLines: { color: alpha(line, 0.6) }, horzLines: { color: alpha(line, 0.6) } },
      crosshair: { vertLine: { color: ink3, labelBackgroundColor: cssVar('--ink') }, horzLine: { color: ink3, labelBackgroundColor: cssVar('--ink') } },
    });
    this.candle.applyOptions({ upColor: up, downColor: down, wickUpColor: up, wickDownColor: down });
    this.candle.setData(s.d.map((d, i) => ({ time: d, open: s.o[i], high: s.h[i], low: s.l[i], close: s.c[i] })));
    this.vol.setData(s.d.map((d, i) => ({ time: d, value: s.v[i], color: alpha(s.c[i] >= s.o[i] ? up : down, 0.35) })));
    const band = Object.fromEntries(Object.entries(REGIME).map(([k, r]) => [k, cssVar(r.v)]));
    this.regime.setData(s.d.map((d, i) => ({ time: d, value: 1, color: band[s.regime[i]] || ink3 })));
    if (this.markers) this.markers.setMarkers(this.markerData());
    for (const x of this.extra) x.recolor?.();
  }

  markerData() {
    const s = this.s, out = [];
    for (const p of this.patterns) {
      const col = p.status === 'INVALID' ? cssVar('--ink-3') : cssVar('--pattern');
      for (const q of p.points || []) {
        const i = this.idx.get(q.d); if (i == null) continue;
        const low = Math.abs(q.p - s.l[i]) < Math.abs(q.p - s.h[i]);
        out.push({ time: q.d, position: low ? 'belowBar' : 'aboveBar', shape: 'circle', color: col, text: q.label || '', size: 0.8 });
      }
    }
    // 왼쪽 가장자리 몇 봉 안의 주석은 글자가 잘리므로 화살표만 남긴다
    const vis = this.chart.timeScale().getVisibleLogicalRange();
    const edge = vis ? vis.from + 4 : -Infinity;
    for (const n of this.notes) {
      const i = this.idx.get(n.d);
      if (i == null) continue;
      out.push({ time: n.d, position: 'aboveBar', shape: 'arrowDown', color: cssVar(REGIME[n.regime]?.v || '--ink-3'), text: i < edge ? '' : n.text, size: 0.7 });
    }
    return out.sort((a, b) => (a.time < b.time ? -1 : a.time > b.time ? 1 : 0));
  }

  drawPatterns() {
    if (!this.patterns.length && !this.notes.length) return;
    this.markers = createSeriesMarkers(this.candle, this.markerData());
    if (this.notes.length) {
      let raf = 0;
      this.chart.timeScale().subscribeVisibleLogicalRangeChange(() => {
        cancelAnimationFrame(raf);
        raf = requestAnimationFrame(() => this.markers.setMarkers(this.markerData()));
      });
    }
    for (const p of this.patterns) {
      for (const ln of p.lines || []) {
        const neck = ln.name === 'neckline';
        const flat = neck && Math.abs(ln.from.p - ln.to.p) < 1e-9;
        if (flat) {
          // 수평 넥라인: 가격축에 값표가 붙는 점선
          const pl = this.candle.createPriceLine({ price: ln.to.p, lineWidth: 1, lineStyle: LineStyle.Dashed, axisLabelVisible: true, title: '넥라인' });
          const recolor = () => pl.applyOptions({ color: cssVar('--warn'), axisLabelColor: cssVar('--warn'), axisLabelTextColor: cssVar('--surface') });
          recolor(); this.extra.push({ recolor });
        } else {
          const ser = this.chart.addSeries(LineSeries, { lineWidth: 1.5, lineStyle: neck ? LineStyle.Dashed : LineStyle.Solid,
            priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false });
          if (ln.from.d === ln.to.d) continue;
          ser.setData([{ time: ln.from.d, value: ln.from.p }, { time: ln.to.d, value: ln.to.p }]);
          const recolor = () => ser.applyOptions({ color: neck ? cssVar('--warn') : (p.status === 'INVALID' ? cssVar('--ink-3') : cssVar('--pattern')) });
          recolor(); this.extra.push({ recolor });
        }
      }
    }
  }

  setRange(n) {
    const len = this.s.d.length, k = n === 'all' ? len : Math.min(n, len);
    this.chart.timeScale().setVisibleLogicalRange({ from: len - k - 0.5, to: len + 2 });
  }

  onMove(p) {
    const s = this.s;
    const i = p?.time != null ? this.idx.get(p.time) : undefined;
    if (i == null || !p.point || p.point.x < 0) { this.tip.style.display = 'none'; return; }
    const prev = i > 0 ? s.c[i - 1] : s.o[i], ch = (s.c[i] / prev - 1) * 100;
    const R = REGIME[s.regime[i]] || REGIME.NA;
    this.tip.innerHTML = `<b>${s.d[i].replaceAll('-', '.')}</b> · ${R.arrow} ${R.ko}<br>
      시 ${won(s.o[i])} · 고 ${won(s.h[i])}<br>저 ${won(s.l[i])} · 종 ${won(s.c[i])} (${ch >= 0 ? '+' : ''}${ch.toFixed(2)}%)<br>
      거래량 ${won(s.v[i])}`;
    this.tip.style.display = 'block';
    const w = this.box.clientWidth, tw = this.tip.offsetWidth;
    this.tip.style.left = `${p.point.x + 16 + tw > w - 70 ? Math.max(4, p.point.x - tw - 16) : p.point.x + 16}px`;
    this.tip.style.top = '8px';
  }
}
