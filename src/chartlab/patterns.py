"""3단 패턴 탐지: 쌍바닥, 쌍봉, 헤드앤숄더, 삼각수렴 (분류 정의서 v0.1).

흐름
1. zigzag.iter_pivot_states 로 피벗 목록이 바뀔 때마다 그 시점의 목록 끝부분에서 후보를 찾는다.
   후보의 탐지일(detect_idx)은 마지막 피벗의 확정일이다.
2. 후보마다 탐지일부터 하루씩 앞으로 가며 완성(CONFIRMED) 또는 무효(INVALID)를 정한다.
   그 판정은 그날까지의 종가·ATR만 쓴다.
3. 같은 패턴 종류에서 아직 살아 있는 후보와 피벗을 공유하는 새 후보는 버린다(중복 방지).

어느 날 t 로 잘라 다시 돌려도 t 이전의 결과가 같다(tests/test_patterns.py 의 미래 참조 테스트).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

import numpy as np
import pandas as pd

from . import RULE_VER
from .indicators import add_indicators, normalize_ohlcv
from .zigzag import Pivot, iter_pivot_states

FORMING, CONFIRMED, INVALID = "FORMING", "CONFIRMED", "INVALID"

# ---- 임계값 (출발값, 검증 단계에서 조정) ----
P = dict(
    # 쌍바닥·쌍봉
    dbl_gap_min=15, dbl_gap_max=120,     # 두 저점(고점) 간격, 거래일
    dbl_level_tol_atr=1.0,               # 두 저점 차이
    dbl_neck_depth_atr=4.0,              # 넥라인과 낮은 저점 차이 (p0.2: 2→4, 두 바닥 사이 반등이 너무 얕으면 바닥이 아님)
    dbl_prior_lookback=60, dbl_prior_move_atr=5.0,  # 선행 하락(상승)
    dbl_timeout=60,                      # L2 후 완성 대기
    # 헤드앤숄더
    hs_head_over_atr=1.0, hs_shoulder_tol_atr=1.5,
    hs_neck_slope_atr=0.05, hs_len_min=30, hs_len_max=200, hs_timeout=40,
    hs_prior_lookback=60, hs_prior_move_atr=5.0,  # p0.2: 왼쪽 어깨 전 실제 상승폭 (기울기60>0 대체)
    # 삼각수렴
    tri_len_min=20, tri_len_max=120, tri_flat_atr=0.02,
    tri_start_width_atr=4.0, tri_width_ratio=0.5, tri_fit_tol_atr=0.75, tri_invalid_frac=0.75,
    # 공통
    break_atr=0.5,                       # 넥라인·추세선 돌파 여유 (p0.2: 0.25→0.5, 종가 기준 1~1.5% 안팎 확인 돌파)
    fail_atr=0.5,                        # 무효 여유
)


@dataclass
class Candidate:
    pattern: str
    pivots: list[Pivot]
    detect_idx: int
    params: dict                         # 넥라인 등 패턴별 값
    status: str = FORMING
    status_idx: int = -1
    end_reason: str | None = None
    evidence: dict = field(default_factory=dict)
    # 완성·무효 판정: (봉 위치) -> (상태, 사유, 근거) 또는 None
    step: Callable | None = None

    @property
    def pivot_ids(self):
        return {(p.idx, p.kind) for p in self.pivots}

    def last_live_idx(self, n: int) -> int:
        return self.status_idx if self.status != FORMING else n


# ---------------------------------------------------------------- 후보 생성
def _prior_move(df, idx: int, kind: str, lookback: int) -> float:
    """idx 이전 lookback 봉 안에서 반대 극값까지의 거리(ATR 배수 아님, 가격)."""
    lo = max(0, idx - lookback)
    if lo >= idx:
        return 0.0
    if kind == "L":
        return float(df["high"].iloc[lo:idx].max() - df["low"].iloc[idx])
    return float(df["high"].iloc[idx] - df["low"].iloc[lo:idx].min())


def _double(df, piv: list[Pivot], kind: str) -> Candidate | None:
    """kind='L' 쌍바닥, 'H' 쌍봉. 피벗 끝 3개가 L-H-L(H-L-H)일 때."""
    if len(piv) < 3:
        return None
    a, m, b = piv[-3:]
    if not (a.kind == kind and b.kind == kind and m.kind != kind):
        return None
    gap = b.idx - a.idx
    if not (P["dbl_gap_min"] <= gap <= P["dbl_gap_max"]):
        return None
    atr_b = b.atr
    if abs(a.price - b.price) > P["dbl_level_tol_atr"] * atr_b:
        return None
    extreme = min(a.price, b.price) if kind == "L" else max(a.price, b.price)
    neck = m.price
    if abs(neck - extreme) < P["dbl_neck_depth_atr"] * atr_b:
        return None
    prior = _prior_move(df, a.idx, kind, P["dbl_prior_lookback"])
    if prior < P["dbl_prior_move_atr"] * a.atr:
        return None
    name = "DOUBLE_BOTTOM" if kind == "L" else "DOUBLE_TOP"
    sign = 1 if kind == "L" else -1  # 쌍바닥은 위로 돌파, 쌍봉은 아래로 이탈

    def step(t, close, atr, vol_ratio):
        if sign * (close - neck) > P["break_atr"] * atr:
            return CONFIRMED, "neckline_break", {"vol_ratio": vol_ratio}
        if sign * (extreme - close) > P["fail_atr"] * atr:
            return INVALID, "extreme_broken", {}
        if t - b.idx > P["dbl_timeout"]:
            return INVALID, "timeout", {}
        return None

    return Candidate(
        name, [a, m, b], b.confirm_idx,
        {"neckline": neck, "extreme": extreme, "gap_days": gap,
         "level_diff_atr": abs(a.price - b.price) / atr_b,
         "depth_atr": abs(neck - extreme) / atr_b, "prior_move_atr": prior / a.atr},
        step=step,
    )


def _head_shoulders(df, piv: list[Pivot]) -> Candidate | None:
    if len(piv) < 5:
        return None
    ls, n1, hd, n2, rs = piv[-5:]
    if [p.kind for p in (ls, n1, hd, n2, rs)] != ["H", "L", "H", "L", "H"]:
        return None
    atr = rs.atr
    length = rs.idx - ls.idx
    if not (P["hs_len_min"] <= length <= P["hs_len_max"]):
        return None
    if hd.price - max(ls.price, rs.price) < P["hs_head_over_atr"] * atr:
        return None
    if abs(ls.price - rs.price) > P["hs_shoulder_tol_atr"] * atr:
        return None
    slope = (n2.price - n1.price) / (n2.idx - n1.idx)
    if abs(slope) > P["hs_neck_slope_atr"] * atr:
        return None
    # 헤드앤숄더는 '상승 끝의 반전' 모양이라 앞선 상승이 실제로 있어야 한다
    prior = _prior_move(df, ls.idx, "H", P["hs_prior_lookback"])
    if prior < P["hs_prior_move_atr"] * ls.atr:
        return None
    head = hd.price

    def neck_at(t):
        return n1.price + slope * (t - n1.idx)

    def step(t, close, atr_t, vol_ratio):
        if close < neck_at(t) - P["break_atr"] * atr_t:
            return CONFIRMED, "neckline_break", {"vol_ratio": vol_ratio, "neckline_at_break": neck_at(t)}
        if close > head:
            return INVALID, "above_head", {}
        if t - rs.idx > P["hs_timeout"]:
            return INVALID, "timeout", {}
        return None

    return Candidate(
        "HEAD_SHOULDERS", [ls, n1, hd, n2, rs], rs.confirm_idx,
        {"neck_slope_per_day": slope, "neck_left": n1.price, "neck_right": n2.price,
         "head": head, "length_days": length,
         "head_over_atr": (head - max(ls.price, rs.price)) / atr,
         "shoulder_diff_atr": abs(ls.price - rs.price) / atr, "prior_move_atr": prior / ls.atr},
        step=step,
    )


def _fit(pts: list[Pivot]):
    x = np.array([p.idx for p in pts], float)
    y = np.array([p.price for p in pts], float)
    slope, icpt = np.polyfit(x, y, 1)
    resid = np.abs(y - (slope * x + icpt)).max()
    return float(slope), float(icpt), float(resid)


def _triangle(df, piv: list[Pivot], t_known: int) -> Candidate | None:
    """최근 20~120봉 안의 스윙 고점 2~3개와 저점 2~3개로 수렴 삼각형을 찾는다."""
    atr = piv[-1].atr
    close = df["close"].to_numpy(float)
    best = None
    window = [p for p in piv if t_known - p.idx <= P["tri_len_max"]]
    highs = [p for p in window if p.kind == "H"]
    lows = [p for p in window if p.kind == "L"]
    for nh in (3, 2):
        for nl in (3, 2):
            if len(highs) < nh or len(lows) < nl:
                continue
            hs, ls = highs[-nh:], lows[-nl:]
            # 고점·저점이 번갈아 이어진 마지막 구간이어야 한다(중간에 빠진 피벗 없음)
            tail = piv[-(nh + nl):]
            if abs(nh - nl) > 1 or sorted(p.idx for p in tail) != sorted(p.idx for p in hs + ls):
                continue
            hs_m, hs_b, hs_r = _fit(hs)
            ls_m, ls_b, ls_r = _fit(ls)
            if max(hs_r, ls_r) > P["tri_fit_tol_atr"] * atr:
                continue
            flat = P["tri_flat_atr"] * atr
            if hs_m > flat or ls_m < -flat:           # 고점선은 내려가거나 평평, 저점선은 올라가거나 평평
                continue
            h_flat, l_flat = abs(hs_m) <= flat, abs(ls_m) <= flat
            if h_flat and l_flat:                       # 둘 다 평평하면 횡보
                continue
            start = min(hs[0].idx, ls[0].idx)
            length = t_known - start
            if not (P["tri_len_min"] <= length <= P["tri_len_max"]):
                continue
            w0 = (hs_m * start + hs_b) - (ls_m * start + ls_b)
            wt = (hs_m * t_known + hs_b) - (ls_m * t_known + ls_b)
            if w0 < P["tri_start_width_atr"] * atr or wt <= 0 or wt > P["tri_width_ratio"] * w0:
                continue
            up_t, lo_t = hs_m * t_known + hs_b, ls_m * t_known + ls_b
            if not (lo_t <= close[t_known] <= up_t):    # 탐지일에 이미 밖이면 잡지 않음
                continue
            apex = start + w0 / ((ls_m - hs_m) or 1e-12) if ls_m != hs_m else np.inf
            sub = "ASCENDING" if h_flat else "DESCENDING" if l_flat else "SYMMETRIC"
            cand = (nh + nl, dict(hs=hs, ls=ls, hs_m=hs_m, hs_b=hs_b, ls_m=ls_m, ls_b=ls_b,
                                  start=start, apex=apex, w0=w0, wt=wt, sub=sub))
            if best is None or cand[0] > best[0]:
                best = cand
    if best is None:
        return None
    c = best[1]
    hs_m, hs_b, ls_m, ls_b = c["hs_m"], c["hs_b"], c["ls_m"], c["ls_b"]
    invalid_at = c["start"] + P["tri_invalid_frac"] * (c["apex"] - c["start"])

    def step(t, close_t, atr_t, vol_ratio):
        up, lo = hs_m * t + hs_b, ls_m * t + ls_b
        if close_t > up + P["break_atr"] * atr_t:
            return CONFIRMED, "breakout_up", {"vol_ratio": vol_ratio, "direction": "UP"}
        if close_t < lo - P["break_atr"] * atr_t:
            return CONFIRMED, "breakdown", {"vol_ratio": vol_ratio, "direction": "DOWN"}
        if t >= invalid_at:
            return INVALID, "no_break_by_75pct", {}
        return None

    pts = sorted(c["hs"] + c["ls"], key=lambda p: p.idx)
    return Candidate(
        "TRIANGLE", pts, t_known,
        {"subtype": c["sub"], "upper_slope_per_day": hs_m, "upper_icpt": hs_b,
         "lower_slope_per_day": ls_m, "lower_icpt": ls_b, "start_idx": c["start"],
         "apex_idx": float(c["apex"]), "start_width_atr": c["w0"] / atr,
         "width_ratio": c["wt"] / c["w0"]},
        step=step,
    )


# ---------------------------------------------------------------- 실행
def _run_status(df, cand: Candidate, last_idx: int):
    close = df["close"].to_numpy(float)
    atr = df["atr"].to_numpy(float)
    vr = df["vol_ratio"].to_numpy(float)
    for t in range(cand.detect_idx, last_idx + 1):
        res = cand.step(t, close[t], atr[t], None if np.isnan(vr[t]) else float(vr[t]))
        if res:
            cand.status, cand.end_reason, cand.evidence = res
            cand.status_idx = t
            return
    cand.status_idx = cand.detect_idx  # 형성 중: 상태일 = 탐지일


def detect_patterns(df: pd.DataFrame, asof=None, enabled=("DOUBLE_BOTTOM", "DOUBLE_TOP", "HEAD_SHOULDERS", "TRIANGLE")) -> list[Candidate]:
    """OHLCV DataFrame 하나(한 종목)에서 패턴 후보와 상태를 구한다.

    asof: 이 날짜까지의 데이터만 쓴다(None 이면 전체). 이미 add_indicators 를 거친 df 도 받는다.
    """
    if "atr" not in df.columns:
        df = add_indicators(normalize_ohlcv(df))
    if asof is not None:
        df = df.loc[: pd.Timestamp(asof)]
    n = len(df)
    if n == 0:
        return []
    last = n - 1
    accepted: list[Candidate] = []

    def blocked(c: Candidate) -> bool:
        for a in accepted:
            if a.pattern != c.pattern:
                continue
            live_until = a.last_live_idx(last)
            if a.detect_idx <= c.detect_idx <= live_until:
                if c.pattern == "TRIANGLE" or (a.pivot_ids & c.pivot_ids):
                    return True
            # 끝난 패턴과 피벗을 공유하면, 새 후보의 마지막 피벗이 그 패턴이 끝난 뒤에 있어야 한다
            if (a.pivot_ids & c.pivot_ids) and c.pivots[-1].idx <= live_until:
                return True
        return False

    for t_known, state in iter_pivot_states(df):
        if t_known > last:
            break
        found = []
        if "DOUBLE_BOTTOM" in enabled:
            found.append(_double(df, state, "L"))
        if "DOUBLE_TOP" in enabled:
            found.append(_double(df, state, "H"))
        if "HEAD_SHOULDERS" in enabled:
            found.append(_head_shoulders(df, state))
        if "TRIANGLE" in enabled:
            found.append(_triangle(df, state, t_known))
        for c in found:
            if c is None or blocked(c):
                continue
            _run_status(df, c, last)
            accepted.append(c)
    return accepted


# ---------------------------------------------------------------- 출력 (pattern_track)
def _d(dates, i):
    return str(pd.Timestamp(dates[int(i)]).date())


def _r(x, nd=2):
    return None if x is None else round(float(x), nd)


def to_rows(df: pd.DataFrame, cands: list[Candidate], ticker: str, rule_ver: str = RULE_VER) -> list[dict]:
    """pattern_track 행(dict) 목록. points 는 화면 차트와 LLM 해설 근거로 같이 쓴다."""
    if "atr" not in df.columns:
        df = add_indicators(normalize_ohlcv(df))
    dates = df.index
    rows = []
    for c in cands:
        pts = [{"date": _d(dates, p.idx), "kind": p.kind, "price": _r(p.price)} for p in c.pivots]
        prm = dict(c.params)
        lines = {}
        if c.pattern in ("DOUBLE_BOTTOM", "DOUBLE_TOP"):
            lines["neckline"] = _r(prm["neckline"])
        elif c.pattern == "HEAD_SHOULDERS":
            n1, n2 = c.pivots[1], c.pivots[3]
            lines["neckline"] = [{"date": _d(dates, n1.idx), "price": _r(n1.price)},
                                 {"date": _d(dates, n2.idx), "price": _r(n2.price)}]
        elif c.pattern == "TRIANGLE":
            s = int(prm["start_idx"])
            e = c.status_idx if c.status != FORMING else len(dates) - 1
            lines["upper"] = [{"date": _d(dates, s), "price": _r(prm["upper_slope_per_day"] * s + prm["upper_icpt"])},
                              {"date": _d(dates, e), "price": _r(prm["upper_slope_per_day"] * e + prm["upper_icpt"])}]
            lines["lower"] = [{"date": _d(dates, s), "price": _r(prm["lower_slope_per_day"] * s + prm["lower_icpt"])},
                              {"date": _d(dates, e), "price": _r(prm["lower_slope_per_day"] * e + prm["lower_icpt"])}]
        metrics = {k: _r(v, 3) for k, v in prm.items()
                   if isinstance(v, (int, float, np.floating)) and k not in ("upper_icpt", "lower_icpt", "start_idx", "apex_idx")}
        if c.pattern == "TRIANGLE":
            metrics["subtype"] = prm["subtype"]
        ev = {k: (_r(v, 2) if isinstance(v, (int, float)) and not isinstance(v, bool) else v)
              for k, v in c.evidence.items()}
        rows.append({
            "ticker": ticker,
            "pattern": c.pattern,
            "status": c.status,
            "start_date": _d(dates, c.pivots[0].idx),
            "end_date": _d(dates, c.pivots[-1].idx),
            "detected_date": _d(dates, c.detect_idx),
            "status_date": _d(dates, c.status_idx),
            "points": {"pivots": pts, "lines": lines, "metrics": metrics,
                       "end_reason": c.end_reason, "evidence": ev},
            "rule_ver": rule_ver,
        })
    return rows


def status_on(rows: list[dict], trade_date: str) -> list[dict]:
    """그날 상태가 새로 정해진 행(새로 형성, 완성, 무효). LLM 해설 대상 선정에 쓴다."""
    out = []
    for r in rows:
        if r["status"] == FORMING and r["detected_date"] == trade_date:
            out.append(r)
        elif r["status"] != FORMING and r["status_date"] == trade_date:
            out.append(r)
    return out
