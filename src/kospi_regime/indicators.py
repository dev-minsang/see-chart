"""기본 지표 계산. 입력은 한 종목의 일봉 DataFrame (index=date, columns=open,high,low,close,volume,value)."""
from __future__ import annotations

import numpy as np
import pandas as pd

from .config import DEFAULT_RULES, Rules


def wilder(s: pd.Series, n: int) -> pd.Series:
    """Wilder 평활 (첫 값은 단순평균으로 시작)."""
    arr = s.to_numpy(dtype=float)
    out = np.full(len(arr), np.nan)
    valid = ~np.isnan(arr)
    idx = np.flatnonzero(valid)
    if len(idx) < n:
        return pd.Series(out, index=s.index)
    start = idx[0]
    first = start + n - 1
    out[first] = np.nanmean(arr[start : first + 1])
    for i in range(first + 1, len(arr)):
        x = arr[i]
        out[i] = out[i - 1] if np.isnan(x) else (out[i - 1] * (n - 1) + x) / n
    return pd.Series(out, index=s.index)


def true_range(df: pd.DataFrame) -> pd.Series:
    prev_close = df["close"].shift(1)
    tr = pd.concat(
        [df["high"] - df["low"], (df["high"] - prev_close).abs(), (df["low"] - prev_close).abs()],
        axis=1,
    ).max(axis=1)
    tr.iloc[0] = df["high"].iloc[0] - df["low"].iloc[0]
    return tr


def adx(df: pd.DataFrame, n: int = 14) -> pd.Series:
    up = df["high"].diff()
    down = -df["low"].diff()
    plus_dm = pd.Series(np.where((up > down) & (up > 0), up, 0.0), index=df.index)
    minus_dm = pd.Series(np.where((down > up) & (down > 0), down, 0.0), index=df.index)
    tr = true_range(df)
    atr_ = wilder(tr.iloc[1:], n).reindex(df.index)
    pdi = 100 * wilder(plus_dm.iloc[1:], n).reindex(df.index) / atr_
    mdi = 100 * wilder(minus_dm.iloc[1:], n).reindex(df.index) / atr_
    dx = 100 * (pdi - mdi).abs() / (pdi + mdi).replace(0, np.nan)
    return wilder(dx, n)


def compute(df: pd.DataFrame, rules: Rules = DEFAULT_RULES) -> pd.DataFrame:
    """정의서 '기본 지표' 표의 값을 모두 붙여 반환한다. 당일 판정에는 당일까지의 데이터만 쓴다."""
    r = rules
    out = df.copy()
    c = out["close"]
    out["ma20"] = c.rolling(20).mean()
    out["ma60"] = c.rolling(60).mean()
    out["ma120"] = c.rolling(120).mean()
    out["ma200"] = c.rolling(200).mean()
    out["ma200_up"] = out["ma200"] > out["ma200"].shift(r.slope_lookback)
    out["ma200_down"] = out["ma200"] < out["ma200"].shift(r.slope_lookback)
    out["atr14"] = wilder(true_range(out), r.atr_n)
    out["atr_pct"] = out["atr14"] / c * 100
    out["slope60"] = (out["ma60"] - out["ma60"].shift(r.slope_lookback)) / out["atr14"]
    out["adx14"] = adx(out, r.adx_n)
    out["vol_ratio"] = out["volume"] / out["volume"].shift(1).rolling(r.vol_avg_n).mean()
    out["dist_ma20_atr"] = (c - out["ma20"]) / out["atr14"]
    out["chg"] = c - c.shift(1)
    out["change_pct"] = c.pct_change() * 100
    out["atr_prev"] = out["atr14"].shift(1)  # 급등·급락은 전일까지의 ATR로 잰다 (당일 큰 봉이 ATR을 키우는 것 방지)
    for n in (20, r.box_n, r.high_low_n):
        out[f"hh{n}"] = out["high"].shift(1).rolling(n).max()
        out[f"ll{n}"] = out["low"].shift(1).rolling(n).min()
    out["bar_no"] = np.arange(1, len(out) + 1)
    return out
