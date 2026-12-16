"""2단 이벤트 태그 (정의서 v0.1 '2단 이벤트 태그')."""
from __future__ import annotations

import numpy as np
import pandas as pd

from .config import DEFAULT_RULES, DOWN_STRONG, DOWN_TURN, RANGE, UP_STRONG, UP_TURN, Rules


def shock_tags(ind: pd.DataFrame, r: Rules = DEFAULT_RULES) -> pd.DataFrame:
    """급등·급락. 국면 판정의 '급변 예외'에 먼저 필요해서 따로 뺀다."""
    t = pd.DataFrame(index=ind.index)
    atr = ind["atr_prev"]
    t["SURGE"] = (ind["chg"] >= r.shock_atr * atr) & (ind["change_pct"] >= r.shock_pct)
    t["PLUNGE"] = (-ind["chg"] >= r.shock_atr * atr) & (ind["change_pct"] <= -r.shock_pct)
    if r.shock_pct_any is not None:
        t["SURGE"] |= ind["change_pct"] >= r.shock_pct_any
        t["PLUNGE"] |= ind["change_pct"] <= -r.shock_pct_any
    return t.fillna(False)


def _pullback_vol(ind: pd.DataFrame, lookback: int, avg_n: int) -> tuple[np.ndarray, np.ndarray]:
    """최근 lookback일 고가의 위치와, 고점 다음 날부터 오늘까지 평균 거래량 ÷ 고점 직전 avg_n일 평균 거래량."""
    high = ind["high"].to_numpy(float)
    vol = ind["volume"].to_numpy(float)
    vavg = ind["volume"].shift(1).rolling(avg_n).mean().to_numpy(float)
    n = len(ind)
    peak_high = np.full(n, np.nan)
    ratio = np.full(n, np.nan)
    for i in range(lookback - 1, n):
        w = high[i - lookback + 1 : i + 1]
        p = i - lookback + 1 + int(np.nanargmax(w))
        peak_high[i] = high[p]
        if p < i and vavg[p] > 0:
            ratio[i] = vol[p + 1 : i + 1].mean() / vavg[p]
    return peak_high, ratio


def other_tags(ind: pd.DataFrame, regime: pd.Series, r: Rules = DEFAULT_RULES) -> pd.DataFrame:
    t = pd.DataFrame(index=ind.index)
    c, atr = ind["close"], ind["atr14"]
    value = ind["value"] if "value" in ind else c * ind["volume"]
    t["VOL_SPIKE"] = (ind["vol_ratio"] >= r.vol_spike_ratio) & (value >= r.vol_spike_min_value)
    t["HIGH_52W"] = c > ind[f"hh{r.high_low_n}"]
    t["LOW_52W"] = c < ind[f"ll{r.high_low_n}"]
    t["BOX_BREAK"] = (
        (regime.shift(1) == RANGE)
        & (c > ind[f"hh{r.box_n}"] + r.box_break_atr * atr)
        & (ind["vol_ratio"] >= r.box_vol_ratio)
    )

    peak_high, pb_vol = _pullback_vol(ind, r.pullback_lookback, r.vol_avg_n)
    t["PULLBACK"] = (
        regime.isin([UP_STRONG, UP_TURN])
        & (peak_high - c >= r.pullback_drop_atr * atr)
        & ((ind["low"] - ind["ma20"]).abs() <= r.pullback_ma20_band_atr * atr)
        & (pb_vol < r.pullback_vol_ratio)
    )
    if r.pullback_adx_min is not None:
        t["PULLBACK"] &= ind["adx14"] >= r.pullback_adx_min
    if r.pullback_max_depth_atr is not None:
        t["PULLBACK"] &= (peak_high - c) <= r.pullback_max_depth_atr * atr
    low_n = ind["low"].rolling(r.rebound_lookback).min()
    t["REBOUND"] = regime.isin([DOWN_STRONG, DOWN_TURN]) & (c - low_n >= r.rebound_rise_atr * atr) & (c < ind["ma60"])
    if r.gap_atr is not None:
        ph, pl, pa = ind["high"].shift(1), ind["low"].shift(1), ind["atr_prev"]
        t["GAP_UP"] = (ind["open"] >= ph + r.gap_atr * pa) & (ind["low"] > ph)
        t["GAP_DOWN"] = (ind["open"] <= pl - r.gap_atr * pa) & (ind["high"] < pl)
    else:
        t["GAP_UP"] = False
        t["GAP_DOWN"] = False
    return t.fillna(False)
