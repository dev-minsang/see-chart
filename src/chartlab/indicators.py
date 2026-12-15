"""패턴 탐지에 필요한 최소 지표. 국면 모듈과 정의를 맞춘다(분류 정의서 v0.1 공통 규칙)."""
from __future__ import annotations

import numpy as np
import pandas as pd

REQUIRED_COLS = ("open", "high", "low", "close", "volume")


def normalize_ohlcv(df: pd.DataFrame) -> pd.DataFrame:
    """컬럼 소문자화, 날짜 인덱스 정렬, 거래정지일(거래량 0) 제거.

    입력: index 또는 'date'/'trade_date' 컬럼이 날짜, 수정주가 OHLCV.
    """
    out = df.copy()
    out.columns = [str(c).lower() for c in out.columns]
    for c in ("date", "trade_date"):
        if c in out.columns:
            out = out.set_index(c)
            break
    out.index = pd.to_datetime(out.index)
    out = out.sort_index()
    missing = [c for c in REQUIRED_COLS if c not in out.columns]
    if missing:
        raise ValueError(f"OHLCV 컬럼 누락: {missing}")
    # 정의서: 거래정지일은 계산에서 뺀다
    out = out[out["volume"] > 0]
    return out


def atr_wilder(df: pd.DataFrame, n: int = 14) -> pd.Series:
    prev_close = df["close"].shift(1)
    tr = pd.concat(
        [df["high"] - df["low"], (df["high"] - prev_close).abs(), (df["low"] - prev_close).abs()],
        axis=1,
    ).max(axis=1)
    # Wilder 평활 = alpha 1/n 의 EMA, 첫 값은 n일 단순평균
    atr = pd.Series(np.nan, index=df.index)
    if len(tr) < n:
        return atr
    first = tr.iloc[:n].mean()
    vals = tr.to_numpy()
    out = np.full(len(vals), np.nan)
    out[n - 1] = first
    for i in range(n, len(vals)):
        out[i] = (out[i - 1] * (n - 1) + vals[i]) / n
    return pd.Series(out, index=df.index)


def add_indicators(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    out["atr"] = atr_wilder(out)
    out["ma60"] = out["close"].rolling(60).mean()
    out["slope60"] = (out["ma60"] - out["ma60"].shift(20)) / out["atr"]
    # 거래량비: 오늘 거래량 / 직전 20일(오늘 제외) 평균
    out["vol_ratio"] = out["volume"] / out["volume"].shift(1).rolling(20).mean()
    return out
