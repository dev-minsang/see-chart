"""화면 개발용 샘플 JSON 생성기.

실제 배치(Airflow + MariaDB)가 만들 화면용 JSON과 같은 모양의 파일을
가상 종목·가상 시세로 만든다. 국면 판정은 분류 정의서 v0.1을 단순화한
흉내일 뿐이며, 실제 판정 로직은 배치 쪽 코드가 맡는다.

사용법:
    python tools/make_sample_data.py --out site/data --days 500 --seed 7
"""
from __future__ import annotations

import argparse
import json
import math
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd

RULE_VER = "v0.1"
SCHEMA_VER = 2
ASOF = date(2026, 12, 15)
KST = timezone(timedelta(hours=9))
DATA_SOURCE = {"name": "가상 시세(샘플)", "url": None, "note": "실제 시세 아님"}

REGIMES = ["UP_STRONG", "UP_TURN", "RANGE", "DOWN_TURN", "DOWN_STRONG"]
TAGS = ["SURGE", "PLUNGE", "VOL_SPIKE", "HIGH_52W", "LOW_52W", "BOX_BREAK", "PULLBACK", "REBOUND", "GAP_UP", "GAP_DOWN"]
PATTERNS = ["DOUBLE_BOTTOM", "DOUBLE_TOP", "HEAD_SHOULDERS", "TRIANGLE"]

# 가상 종목. 실존 회사와 무관한 이름만 쓴다.
NAMES = [
    "가나전자", "다라바이오", "마바해운", "사아소재", "자차에너지", "카타게임즈", "파하화학",
    "가가식품", "나나건설", "다다금속", "라라통신", "마마제약", "바바물산", "사사철강",
    "아아반도체", "자자증권", "차차유통", "카카기계", "타타섬유", "파파항공", "하하보험",
    "가람전기", "누리로봇", "다솜제지", "마루중공업", "보람은행", "새봄화장품", "온누리엔터",
    "이음소프트", "한빛디스플레이",
]

# 종목별 마지막 구간 모양(패턴 샘플용). (패턴, 상태) 또는 None
SCENARIOS = {
    0: ("box_break", None),
    1: ("uptrend_pullback", None),
    2: ("head_shoulders", "FORMING"),
    3: ("down_rebound", None),
    4: ("down_plunge", None),
    5: ("double_bottom", "CONFIRMED"),
    6: ("double_bottom", "CONFIRMED"),
    7: ("double_bottom", "FORMING"),
    8: ("double_bottom", "FORMING"),
    9: ("double_bottom", "INVALID"),
    10: ("double_top", "FORMING"),
    11: ("double_top", "CONFIRMED"),
    12: ("triangle", "FORMING"),
    13: ("triangle", "CONFIRMED"),
    14: ("uptrend_surge", None),
    15: ("triangle", "FORMING"),
    16: ("head_shoulders", "INVALID"),
}


def trading_days(end: date, n: int) -> list[date]:
    days, d = [], end
    while len(days) < n:
        if d.weekday() < 5:
            days.append(d)
        d -= timedelta(days=1)
    return days[::-1]


def template_path(kind: str, n: int, rng: np.random.Generator):
    """마지막 n일의 로그수익 경로와 패턴 꼭짓점(인덱스, 이름)을 돌려준다."""
    def lin(points):
        xs, ys = zip(*points)
        return np.interp(np.arange(n), xs, ys)

    keys: list[tuple[int, str]] = []
    if kind == "double_bottom_CONFIRMED":
        p = [(0, 0), (20, -0.25), (40, -0.12), (62, -0.255), (n - 2, -0.11), (n - 1, -0.085)]
        keys = [(20, "L1"), (40, "N"), (62, "L2")]
    elif kind == "double_bottom_FORMING":
        p = [(0, 0), (25, -0.22), (45, -0.10), (70, -0.215), (n - 1, -0.14)]
        keys = [(25, "L1"), (45, "N"), (70, "L2")]
    elif kind == "double_bottom_INVALID":
        p = [(0, 0), (20, -0.2), (40, -0.09), (60, -0.2), (n - 1, -0.29)]
        keys = [(20, "L1"), (40, "N"), (60, "L2")]
    elif kind.startswith("double_top"):
        end = 0.11 if kind.endswith("CONFIRMED") else 0.17
        p = [(0, 0), (25, 0.24), (45, 0.13), (68, 0.235), (n - 1, end)]
        keys = [(25, "H1"), (45, "N"), (68, "H2")]
    elif kind.startswith("head_shoulders"):
        end = 0.24 if kind.endswith("INVALID") else 0.105
        p = [(0, 0), (15, 0.16), (28, 0.09), (45, 0.24), (60, 0.095), (75, 0.15), (n - 1, end)]
        keys = [(15, "LS"), (28, "N1"), (45, "H"), (60, "N2"), (75, "RS")]
    elif kind.startswith("triangle"):
        a = np.arange(n)
        width = 0.16 * (1 - a / (n * 1.15))
        base = 0.04 * a / n
        wave = np.sin(a / n * 2 * math.pi * 3.2)
        path = base + width * wave
        if kind.endswith("CONFIRMED"):
            path[-3:] = path[-4] + np.array([0.04, 0.07, 0.10])
        keys = [(int(i), "T") for i in np.argsort(-np.abs(np.diff(np.sign(np.diff(wave)), prepend=0)))[:0]]
        return path, keys
    elif kind == "box_break":
        a = np.arange(n)
        p = None
        path = 0.06 * np.sin(a / 9) + 0.0
        path[-1] = path[-2] + 0.065
        return path, keys
    elif kind == "uptrend_pullback":
        p = [(0, 0), (n - 12, 0.35), (n - 1, 0.29)]
    elif kind == "uptrend_surge":
        p = [(0, 0), (n - 2, 0.25), (n - 1, 0.33)]
    elif kind == "down_rebound":
        p = [(0, 0), (n - 6, -0.35), (n - 1, -0.28)]
    elif kind == "down_plunge":
        p = [(0, 0), (n - 2, -0.2), (n - 1, -0.31)]
    else:
        return np.zeros(n), keys
    return lin(p), keys


@dataclass
class Series:
    df: pd.DataFrame
    keys: list[tuple[int, str]]
    tail_start: int


def make_series(idx: int, dates: list[date], rng: np.random.Generator) -> Series:
    n = len(dates)
    vol = rng.uniform(0.012, 0.028)
    drift = rng.normal(0.0002, 0.0006)
    rets = rng.normal(drift, vol, n)
    # 국면이 골고루 나오도록 구간별 추세를 섞는다
    regime_drift = np.repeat(rng.normal(0, 0.003, n // 60 + 1), 60)[:n]
    logp = np.cumsum(rets * 0.6 + regime_drift)

    scen = SCENARIOS.get(idx)
    keys: list[tuple[int, str]] = []
    tail = 90
    tail_start = n - tail
    if scen:
        kind = scen[0] + (f"_{scen[1]}" if scen[1] else "")
        tpl, k = template_path(kind, tail, rng)
        base = logp[tail_start - 1]
        noise = rng.normal(0, vol * 0.35, tail).cumsum() * 0.15
        logp[tail_start:] = base + tpl + noise
        keys = [(tail_start + i, name) for i, name in k]

    start_price = float(rng.choice([4_000, 12_000, 25_000, 58_000, 140_000]))
    close = start_price * np.exp(logp - logp[0])
    prev = np.concatenate([[close[0]], close[:-1]])
    open_ = prev * np.exp(rng.normal(0, vol * 0.3, n))
    hi = np.maximum(open_, close) * np.exp(np.abs(rng.normal(0, vol * 0.5, n)))
    lo = np.minimum(open_, close) * np.exp(-np.abs(rng.normal(0, vol * 0.5, n)))
    base_vol = rng.uniform(5e4, 2e6)
    volume = base_vol * np.exp(rng.normal(0, 0.35, n)) * (1 + 8 * np.abs(close / prev - 1))
    if scen and scen[0] in ("box_break", "uptrend_surge", "down_plunge"):
        volume[-1] *= 6
    if scen and scen[0] == "uptrend_pullback":
        volume[-10:] *= 0.55

    tick = lambda x: np.round(x / 5) * 5 if start_price < 50_000 else np.round(x / 100) * 100
    df = pd.DataFrame({
        "d": pd.to_datetime(dates),
        "o": tick(open_), "h": tick(hi), "l": tick(lo), "c": tick(close),
        "v": volume.round().astype(np.int64),
    })
    df["h"] = df[["o", "h", "c"]].max(axis=1)
    df["l"] = df[["o", "l", "c"]].min(axis=1)
    return Series(df, keys, tail_start)


def indicators(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    c, h, l = out["c"], out["h"], out["l"]
    for n in (20, 60, 120):
        out[f"ma{n}"] = c.rolling(n).mean()
    pc = c.shift(1)
    tr = pd.concat([h - l, (h - pc).abs(), (l - pc).abs()], axis=1).max(axis=1)
    out["atr"] = tr.ewm(alpha=1 / 14, adjust=False).mean()
    up, dn = h.diff(), -l.diff()
    pdm = np.where((up > dn) & (up > 0), up, 0.0)
    ndm = np.where((dn > up) & (dn > 0), dn, 0.0)
    atr_w = tr.ewm(alpha=1 / 14, adjust=False).mean()
    pdi = 100 * pd.Series(pdm, index=out.index).ewm(alpha=1 / 14, adjust=False).mean() / atr_w
    ndi = 100 * pd.Series(ndm, index=out.index).ewm(alpha=1 / 14, adjust=False).mean() / atr_w
    dx = 100 * (pdi - ndi).abs() / (pdi + ndi).replace(0, np.nan)
    out["adx"] = dx.ewm(alpha=1 / 14, adjust=False).mean()
    out["slope60"] = (out["ma60"] - out["ma60"].shift(20)) / out["atr"]
    out["vol_ratio"] = out["v"] / out["v"].shift(1).rolling(20).mean()
    out["chg"] = (c / pc - 1) * 100
    out["hi250"] = h.shift(1).rolling(250, min_periods=120).max()
    out["lo250"] = l.shift(1).rolling(250, min_periods=120).min()
    out["hi60"] = h.shift(1).rolling(60).max()
    return out


def raw_regime(r) -> str:
    if any(pd.isna(getattr(r, k)) for k in ("ma120", "slope60", "adx")):
        return "NA"
    if r.c > r.ma60 > r.ma120 and r.slope60 >= 1.0 and r.adx >= 25:
        return "UP_STRONG"
    if r.c < r.ma60 < r.ma120 and r.slope60 <= -1.0 and r.adx >= 25:
        return "DOWN_STRONG"
    if r.c > r.ma60 and r.ma20 > r.ma60 and r.slope60 > 0:
        return "UP_TURN"
    if r.c < r.ma60 and r.ma20 < r.ma60 and r.slope60 < 0:
        return "DOWN_TURN"
    return "RANGE"


def classify(df: pd.DataFrame) -> pd.DataFrame:
    """정의서 v0.1의 단순화판: 3일 연속 확인 + 급등·급락 즉시 전환."""
    raws = [raw_regime(r) for r in df.itertuples()]
    surge = ((df["c"] - df["c"].shift(1)).abs() >= 2.5 * df["atr"]) & (df["chg"].abs() >= 5)
    cur, since, cand, streak = "NA", None, None, 0
    regimes, sinces, cands = [], [], []
    for i, raw in enumerate(raws):
        d = df["d"].iat[i]
        if raw == cur:
            cand, streak = None, 0
        elif cur == "NA" and raw != "NA":
            cur, since, cand, streak = raw, d, None, 0
        else:
            streak = streak + 1 if raw == cand else 1
            cand = raw
            if streak >= 3 or bool(surge.iat[i]):
                cur, since, cand, streak = raw, d, None, 0
        regimes.append(cur)
        sinces.append(since)
        cands.append(cand)
    out = df.copy()
    out["regime"], out["regime_since"], out["candidate"] = regimes, sinces, cands
    out["surge"] = surge
    return out


def tags_on(df: pd.DataFrame, i: int) -> list[str]:
    r, p = df.iloc[i], df.iloc[i - 1]
    tags = []
    move = r.c - p.c
    if move >= 2.5 * r.atr and r.chg >= 5:
        tags.append("SURGE")
    if -move >= 2.5 * r.atr and r.chg <= -5:
        tags.append("PLUNGE")
    if r.vol_ratio >= 5 and r.c * r.v >= 1e9:
        tags.append("VOL_SPIKE")
    if r.c > r.hi250:
        tags.append("HIGH_52W")
    if r.c < r.lo250:
        tags.append("LOW_52W")
    if p.regime == "RANGE" and r.c > r.hi60 and r.vol_ratio >= 2:
        tags.append("BOX_BREAK")
    w = df.iloc[max(0, i - 9): i + 1]
    if r.regime in ("UP_STRONG", "UP_TURN") and w.h.max() - r.c >= 1.5 * r.atr \
            and abs(r.l - r.ma20) <= 0.5 * r.atr and w.vol_ratio.mean() < 0.8:
        tags.append("PULLBACK")
    w20 = df.iloc[max(0, i - 19): i + 1]
    if r.regime in ("DOWN_STRONG", "DOWN_TURN") and r.c - w20.l.min() >= 2 * r.atr and r.c < r.ma60:
        tags.append("REBOUND")
    if r.o >= p.h + 0.5 * p.atr and r.l > p.h:
        tags.append("GAP_UP")
    if r.o <= p.l - 0.5 * p.atr and r.h < p.l:
        tags.append("GAP_DOWN")
    return tags


def r2(x, nd=2):
    return None if x is None or (isinstance(x, float) and math.isnan(x)) else round(float(x), nd)


def ds(d) -> str | None:
    return None if d is None or pd.isna(d) else pd.Timestamp(d).strftime("%Y-%m-%d")


def build_pattern(idx: int, ser: Series, df: pd.DataFrame) -> dict | None:
    scen = SCENARIOS.get(idx)
    if not scen or not scen[1]:
        return None
    kind, status = scen
    pat = {"double_bottom": "DOUBLE_BOTTOM", "double_top": "DOUBLE_TOP",
           "head_shoulders": "HEAD_SHOULDERS", "triangle": "TRIANGLE"}[kind]
    last = df.iloc[-1]
    pts, lines = [], []
    if pat == "TRIANGLE":
        seg = df.iloc[ser.tail_start:]
        start_i = ser.tail_start + 5
        hi_i = [start_i + int(np.argmax(seg.h.values[5:35])), ser.tail_start + 60 + int(np.argmax(seg.h.values[60:80]))]
        lo_i = [ser.tail_start + 15 + int(np.argmin(seg.l.values[15:45])), ser.tail_start + 65 + int(np.argmin(seg.l.values[65:85]))]
        pts = [{"d": ds(df.d.iat[i]), "p": float(df.h.iat[i]), "label": ""} for i in hi_i] + \
              [{"d": ds(df.d.iat[i]), "p": float(df.l.iat[i]), "label": ""} for i in lo_i]
        lines = [
            {"name": "upper", "from": {"d": pts[0]["d"], "p": pts[0]["p"]}, "to": {"d": pts[1]["d"], "p": pts[1]["p"]}},
            {"name": "lower", "from": {"d": pts[2]["d"], "p": pts[2]["p"]}, "to": {"d": pts[3]["d"], "p": pts[3]["p"]}},
        ]
        neck = None
        start_d = ds(df.d.iat[start_i])
        dist = None
    else:
        label_ko = {"L1": "첫 저점", "L2": "두 번째 저점", "H1": "첫 고점", "H2": "두 번째 고점",
                    "N": "넥라인", "LS": "왼쪽 어깨", "H": "머리", "RS": "오른쪽 어깨", "N1": "", "N2": ""}
        for i, name in ser.keys:
            win = df.iloc[max(0, i - 3): i + 4]
            low_pt = name.startswith("L") or (pat == "DOUBLE_TOP" and name == "N") or name.startswith("N") and pat == "HEAD_SHOULDERS"
            if pat == "DOUBLE_BOTTOM" and name == "N":
                low_pt = False
            j = int(win.l.idxmin()) if low_pt else int(win.h.idxmax())
            pts.append({"d": ds(df.d.iat[j]), "p": float(df.l.iat[j] if low_pt else df.h.iat[j]),
                        "label": label_ko.get(name, ""), "key": name})
        if pat == "HEAD_SHOULDERS":
            n1 = next(p for p in pts if p["key"] == "N1")
            n2 = next(p for p in pts if p["key"] == "N2")
            neck = n2["p"]  # 넥라인의 현재 값(오른쪽 끝)
            lines = [{"name": "neckline", "from": {"d": n1["d"], "p": n1["p"]}, "to": {"d": ds(last.d), "p": n2["p"]}}]
        else:
            n = next(p for p in pts if p["key"] == "N")
            neck = n["p"]
            lines = [{"name": "neckline", "from": {"d": n["d"], "p": neck}, "to": {"d": ds(last.d), "p": neck}}]
        start_d = pts[0]["d"]
        dist = r2((last.c / neck - 1) * 100, 1)
    days = int((df.d >= pd.Timestamp(start_d)).sum())
    status_date = ds(last.d) if status != "FORMING" else ds(df.d.iat[ser.keys[-1][0]] if ser.keys else df.d.iat[-20])
    sub = None
    if pat == "TRIANGLE":
        sub = "SYMMETRIC"
    return {
        "pattern": pat, "status": status, "subtype": sub,
        "start_date": start_d, "status_date": status_date, "days": days,
        "neckline": r2(neck, 0) if neck else None,
        "neck_dist_pct": dist,
        "breakout": "UP" if status == "CONFIRMED" and pat in ("DOUBLE_BOTTOM", "TRIANGLE") else
                    ("DOWN" if status == "CONFIRMED" else None),
        "points": [{k: v for k, v in p.items() if k != "key"} for p in pts],
        "lines": lines,
        "rule_ver": RULE_VER,
    }


REGIME_KO = {"UP_STRONG": "대세 상승", "UP_TURN": "상승 전환", "RANGE": "횡보", "DOWN_TURN": "하락 전환",
             "DOWN_STRONG": "대세 하락", "NA": "데이터 부족"}
TAG_KO = {"SURGE": "급등", "PLUNGE": "급락", "VOL_SPIKE": "거래량 폭증", "HIGH_52W": "52주 신고가",
          "LOW_52W": "52주 신저가", "BOX_BREAK": "박스권 돌파", "PULLBACK": "눌림목", "REBOUND": "기술적 반등",
          "GAP_UP": "상승 갭", "GAP_DOWN": "하락 갭"}
PATTERN_KO = {"DOUBLE_BOTTOM": "쌍바닥", "DOUBLE_TOP": "쌍봉", "HEAD_SHOULDERS": "헤드앤숄더", "TRIANGLE": "삼각수렴"}
STATUS_KO = {"FORMING": "형성 중", "CONFIRMED": "완성", "INVALID": "무효"}


def template_commentary(name, prev, cur, r, tags, pattern) -> dict:
    """LLM 해설 자리를 채우는 템플릿 문장. 숫자는 모두 facts에서 온다."""
    facts = {
        "close": int(r.c), "chg_pct": r2(r.chg, 1), "vol_ratio": r2(r.vol_ratio, 1),
        "adx": r2(r.adx, 1), "slope60": r2(r.slope60, 2),
        "ma60_gap_pct": r2((r.c / r.ma60 - 1) * 100, 1),
    }
    if prev != cur:
        title = f"{REGIME_KO[prev]}에서 {REGIME_KO[cur]} 국면으로 바뀌었습니다"
    elif pattern and pattern["status"] == "CONFIRMED":
        title = f"{PATTERN_KO[pattern['pattern']]} 모양이 완성됐습니다"
    else:
        title = f"{REGIME_KO[cur]} 국면이 이어지고 있습니다"
    s1 = f"종가는 60일선 대비 {facts['ma60_gap_pct']:+.1f}% 위치이고, 거래량은 20일 평균의 {facts['vol_ratio']:.1f}배입니다."
    s2 = f"ADX는 {facts['adx']:.1f}, 60일선 기울기는 {facts['slope60']:+.2f} ATR입니다."
    if tags:
        s2 += " 오늘 붙은 태그는 " + ", ".join(TAG_KO[t] for t in tags) + "입니다."
    return {"date": ds(r.d), "title": title, "body": f"{s1} {s2}", "facts": facts,
            "source": "template", "verified": True}


def spark(series: pd.Series, n=60) -> list[float]:
    s = series.tail(n).to_numpy(dtype=float)
    lo, hi = s.min(), s.max()
    return [round((x - lo) / (hi - lo) * 100, 1) if hi > lo else 50.0 for x in s]


def regime_bands(df: pd.DataFrame) -> list[dict]:
    bands, start, cur = [], None, None
    for d, g in zip(df.d, df.regime):
        if g != cur:
            if cur is not None:
                bands.append({"regime": cur, "start": ds(start), "end": ds(prev_d)})
            cur, start = g, d
        prev_d = d
    bands.append({"regime": cur, "start": ds(start), "end": None})
    return bands


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="site/data")
    ap.add_argument("--days", type=int, default=500, help="종목 파일에 넣을 최근 거래일 수")
    ap.add_argument("--seed", type=int, default=7)
    args = ap.parse_args()

    out = Path(args.out)
    (out / "stocks").mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(args.seed)
    calc_days = args.days + 260  # 지표 준비 기간
    dates = trading_days(ASOF, calc_days)
    generated_at = datetime.now(KST).isoformat(timespec="seconds")

    universe, changes = [], []
    regime_counts = {k: 0 for k in REGIMES}
    tag_counts = {k: 0 for k in TAGS}
    pattern_items = {k: [] for k in PATTERNS}
    featured = None
    breadth: dict[str, dict[str, int]] = {}
    norm_closes = []   # 샘플 지수: 가상 종목 종가를 첫날 기준으로 맞춰 평균

    for i, name in enumerate(NAMES):
        ticker = f"{(i + 1) * 10:06d}"
        ser = make_series(i, dates, rng)
        df = classify(indicators(ser.df))
        norm_closes.append(df["c"].to_numpy(dtype=float) / float(df["c"].iloc[0]))
        r, p = df.iloc[-1], df.iloc[-2]
        tags = tags_on(df, len(df) - 1)
        pattern = build_pattern(i, ser, df)
        regime_counts[r.regime] = regime_counts.get(r.regime, 0) + 1
        for t in tags:
            tag_counts[t] += 1

        regime_changed = r.regime != p.regime
        need_comment = regime_changed or (pattern and pattern["status"] == "CONFIRMED") or bool(tags)
        commentary = template_commentary(name, p.regime, r.regime, r, tags, pattern) if need_comment else None
        regs = df.regime.tolist()
        days = 0
        for g in reversed(regs):
            if g != regs[-1]:
                break
            days += 1
        k0 = len(df) - days
        if commentary is None and k0 > 0:
            # 오늘 해설이 없으면 현재 국면이 시작된 날 쓴 해설을 보여 준다(실배치와 같은 규칙)
            rs, rp = df.iloc[k0], df.iloc[k0 - 1]
            commentary = {**template_commentary(name, rp.regime, rs.regime, rs, tags_on(df, k0), None), "today": False}
        elif commentary is not None:
            commentary["today"] = True
        for _, row_b in df.tail(60).iterrows():
            day_b = breadth.setdefault(ds(row_b.d), {k: 0 for k in REGIMES})
            day_b[row_b.regime] = day_b.get(row_b.regime, 0) + 1
        p52 = r2(min(100.0, max(0.0, (r.c - r.lo250) / (r.hi250 - r.lo250) * 100)), 1) if r.hi250 > r.lo250 else None

        view = df.tail(args.days)
        hist = [b for b in regime_bands(df) if b["end"] is None or b["end"] >= ds(view.d.iat[0])]
        stock = {
            "schema_ver": SCHEMA_VER, "rule_ver": RULE_VER, "asof": ds(r.d), "sample": True,
            "ticker": ticker, "name": name, "market": "KOSPI", "data_source": DATA_SOURCE,
            "last": {"close": int(r.c), "chg_pct": r2(r.chg, 2), "volume": int(r.v)},
            "regime": {"code": r.regime, "prev": p.regime, "since": ds(r.regime_since),
                       "candidate": r.candidate if isinstance(r.candidate, str) else None, "changed_today": bool(regime_changed),
                       "days": days},
            "tags_today": tags,
            "patterns": [pattern] if pattern else [],
            "indicators": {"ma20": r2(r.ma20, 0), "ma60": r2(r.ma60, 0), "ma120": r2(r.ma120, 0),
                           "atr14": r2(r.atr, 1), "atr_pct": r2(r.atr / r.c * 100, 2), "adx14": r2(r.adx, 1),
                           "slope60": r2(r.slope60, 2), "vol_ratio": r2(r.vol_ratio, 2),
                           "hi250": r2(r.hi250, 0), "lo250": r2(r.lo250, 0)},
            "commentary": commentary,
            "regime_history": hist[::-1][:12],
            "series": {
                "d": [ds(x) for x in view.d],
                "o": view.o.astype(int).tolist(), "h": view.h.astype(int).tolist(),
                "l": view.l.astype(int).tolist(), "c": view.c.astype(int).tolist(),
                "v": view.v.astype(int).tolist(),
                "ma20": [r2(x, 0) for x in view.ma20], "ma60": [r2(x, 0) for x in view.ma60],
                "ma120": [r2(x, 0) for x in view.ma120],
                "regime": view.regime.tolist(),
            },
        }
        (out / "stocks" / f"{ticker}.json").write_text(
            json.dumps(stock, ensure_ascii=False, allow_nan=False, separators=(",", ":")), encoding="utf-8")

        row = {"ticker": ticker, "name": name, "regime": r.regime, "prev_regime": p.regime,
               "chg_pct": r2(r.chg, 2), "close": int(r.c)}
        universe.append({**row, "days": days, "since": ds(df.d.iat[k0]), "p52": p52, "tags": tags})

        if regime_changed or tags or (pattern and pattern["status_date"] == ds(r.d)):
            changes.append({**row, "tags": tags,
                            "patterns": [{"pattern": pattern["pattern"], "status": pattern["status"]}] if pattern else [],
                            "spark60": spark(df.c),
                            # 실배치와 같이 해설은 국면 전환·패턴 완성 날에만 새로 쓴다 → 그때만 표에 제목을 보인다
                            "headline": commentary["title"] if commentary and commentary.get("today")
                            and (regime_changed or (pattern and pattern["status"] == "CONFIRMED" and pattern["status_date"] == ds(r.d))) else None,
                            "changed": bool(regime_changed), "days": days})
            # 실배치는 시가총액 상위 종목 중 검증 해설이 있는 첫 종목. 샘플엔 시가총액이 없어 목록 앞쪽 종목을 쓴다
            if featured is None and commentary:
                featured = {"ticker": ticker, "name": name, **{k: commentary[k] for k in ("title", "body")}}
        if pattern:
            pattern_items[pattern["pattern"]].append({
                "ticker": ticker, "name": name, "status": pattern["status"],
                "status_date": pattern["status_date"], "today": pattern["status_date"] == ds(r.d),
                "subtype": pattern["subtype"], "neck_dist_pct": pattern["neck_dist_pct"],
                "days": pattern["days"], "regime": r.regime, "prev_regime": p.regime,
                "spark": spark(df.c, pattern["days"]),
            })

    total = len(universe)
    changes.sort(key=lambda x: (x["regime"] == x["prev_regime"], -abs(x["chg_pct"] or 0)))
    summary = {
        "schema_ver": SCHEMA_VER, "rule_ver": RULE_VER, "asof": ds(pd.Timestamp(ASOF)),
        "generated_at": generated_at, "sample": True, "data_source": DATA_SOURCE, "universe": total,
        "regime_changed": sum(1 for u in universe if u["regime"] != u["prev_regime"]),
        "regime_counts": regime_counts, "tag_counts": tag_counts,
        "pattern_counts": {k: {s: sum(1 for x in v if x["status"] == s and (s == "FORMING" or x["today"]))
                               for s in ("FORMING", "CONFIRMED", "INVALID")} for k, v in pattern_items.items()},
        "breadth": [{"d": d, **breadth[d]} for d in sorted(breadth)],
        "changes": changes, "featured": featured,
    }
    (out / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, allow_nan=False, indent=1), encoding="utf-8")
    (out / "patterns.json").write_text(json.dumps(
        {"schema_ver": SCHEMA_VER, "rule_ver": RULE_VER, "asof": summary["asof"], "sample": True, "data_source": DATA_SOURCE,
         "patterns": pattern_items}, ensure_ascii=False, allow_nan=False, indent=1), encoding="utf-8")
    (out / "stocks" / "index.json").write_text(json.dumps(
        {"schema_ver": SCHEMA_VER, "asof": summary["asof"],
         "stocks": [{"t": u["ticker"], "n": u["name"], "r": u["regime"], "c": u["chg_pct"], "cl": u["close"],
                     "d": u["days"], "s": u["since"], "p52": u["p52"],
                     # 가상 시가총액(억 원). 다른 난수 흐름을 바꾸지 않게 종목별 별도 시드
                     "mc": int(np.random.default_rng(args.seed * 1000 + i).lognormal(9.5, 1.3)),
                     "tg": u["tags"]} for i, u in enumerate(universe)]},
        ensure_ascii=False, allow_nan=False, separators=(",", ":")), encoding="utf-8")
    idx_c = np.mean(np.vstack([c[-min(len(c) for c in norm_closes):] for c in norm_closes]), axis=0) * 2500
    idx_c = idx_c[-260:]
    idx_d = [ds(pd.Timestamp(d)) for d in dates[-len(idx_c):]]
    (out / "index.json").write_text(json.dumps(
        {"schema_ver": SCHEMA_VER, "asof": idx_d[-1], "name": "코스피", "sample": True, "data_source": DATA_SOURCE,
         "d": idx_d, "c": [round(float(v), 2) for v in idx_c],
         "chg": round(float(idx_c[-1] / idx_c[-2] - 1) * 100, 2)},
        ensure_ascii=False, allow_nan=False, separators=(",", ":")), encoding="utf-8")
    print(f"{total} stocks, changes={len(changes)}, regimes={regime_counts}")


if __name__ == "__main__":
    main()
