"""일봉 수집·적재.

흐름
1. 일일: 하루치 전 종목(비수정)을 받는다. 거래소 등락률은 '기준가' 대비라서
   분할·증자 등 수정 이벤트가 있으면 (오늘 종가 / (1+등락률))가 DB의 전일 종가와 어긋난다.
   어긋난 종목만 전체 이력을 수정주가로 다시 받아 덮어쓴다.
2. 백필: 종목별로 기간 전체를 수정주가로 받아 upsert한다.
"""
from __future__ import annotations

import datetime as dt
import logging
import time
from typing import Iterable

import pandas as pd

from . import krx
from ..config import settings
from ..db import upsert

log = logging.getLogger(__name__)

OHLCV_COLS = ["ticker", "trade_date", "open", "high", "low", "close",
              "volume", "value", "change_pct", "is_halted", "src"]


def _num(v, default=None):
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return default
    return v


def to_rows(df: pd.DataFrame, ticker: str | None = None, trade_date: dt.date | None = None) -> list[tuple]:
    """pykrx 결과를 daily_price 행으로. 거래정지(거래량 0)는 시·고·저를 종가로 채운다."""
    rows = []
    for idx, r in df.iterrows():
        t = ticker or idx
        d = trade_date or idx
        close = float(r["close"])
        vol = int(_num(r.get("volume"), 0))
        halted = 1 if vol == 0 else 0
        o, h, l = (float(r["open"]), float(r["high"]), float(r["low"]))
        if halted or o <= 0:
            o = h = l = close
        rows.append((t, d, o, h, l, close, vol,
                     _num(r.get("value")) and int(r["value"]),
                     _num(r.get("change_pct")) and float(r["change_pct"]),
                     halted, "pykrx"))
    return rows


def prev_close_map(conn, d: dt.date) -> dict[str, float]:
    """d 직전 거래일의 종가(DB 기준)."""
    with conn.cursor() as cur:
        cur.execute("SELECT MAX(trade_date) AS d FROM daily_price WHERE trade_date < %s", (d,))
        prev = cur.fetchone()["d"]
        if prev is None:
            return {}
        cur.execute("SELECT ticker, close FROM daily_price WHERE trade_date = %s", (prev,))
        return {r["ticker"]: float(r["close"]) for r in cur.fetchall()}


def detect_adjustments(today: pd.DataFrame, prev_close: dict[str, float], tol: float) -> list[dict]:
    """기준가 불일치 종목 목록. 반환: [{ticker, prev_close_db, prev_close_krx, ratio}]"""
    out = []
    for t, r in today.iterrows():
        pc = prev_close.get(t)
        chg = _num(r.get("change_pct"))
        if pc is None or chg is None or pc <= 0 or int(_num(r.get("volume"), 0)) == 0:
            continue
        implied = float(r["close"]) / (1 + float(chg) / 100.0)
        ratio = implied / pc
        if abs(ratio - 1) > tol:
            out.append({"ticker": t, "prev_close_db": pc, "prev_close_krx": round(implied, 2),
                        "ratio": round(ratio, 6)})
    return out


def load_day(conn, d: dt.date, tickers: Iterable[str] | None = None) -> dict:
    """하루치 수집. 반환: {'rows': n, 'adjusted': [ticker...], 'trading_day': bool}"""
    s = settings()
    df = krx.ohlcv_by_date(d)
    # 휴장일이면 pykrx는 빈 프레임 또는 전부 0을 돌려준다
    if df.empty or float(df["close"].sum()) == 0:
        return {"rows": 0, "adjusted": [], "trading_day": False}
    if tickers is not None:
        df = df[df.index.isin(set(tickers))]

    adj = detect_adjustments(df, prev_close_map(conn, d), s.adjust_tolerance)
    n = upsert(conn, "daily_price", OHLCV_COLS, to_rows(df, trade_date=d))
    if adj:
        upsert(conn, "adjust_event",
               ["ticker", "detected_date", "prev_close_db", "prev_close_krx", "ratio"],
               [(a["ticker"], d, a["prev_close_db"], a["prev_close_krx"], a["ratio"]) for a in adj])
        log.info("수정주가 이벤트 감지 %s건: %s", len(adj), [a["ticker"] for a in adj][:20])
    return {"rows": n, "adjusted": [a["ticker"] for a in adj], "trading_day": True}


def load_history(conn, ticker: str, start: dt.date, end: dt.date) -> int:
    """한 종목 기간 전체를 수정주가로 받아 덮어쓴다(기간 밖의 옛 행은 지운다)."""
    df = krx.ohlcv_history(ticker, start, end, adjusted=True)
    if df.empty:
        return 0
    n = upsert(conn, "daily_price", OHLCV_COLS, to_rows(df, ticker=ticker))
    with conn.cursor() as cur:
        # 기간 밖 옛 행은 수정 비율이 반영되지 않은 값이라 남기면 시계열이 끊긴다
        cur.execute("DELETE FROM daily_price WHERE ticker = %s AND trade_date < %s", (ticker, start))
        cur.execute("UPDATE stock_master SET first_trade_date = %s WHERE ticker = %s"
                    " AND (first_trade_date IS NULL OR first_trade_date > %s)",
                    (min(df.index), ticker, min(df.index)))
        cur.execute("UPDATE adjust_event SET reloaded_at = NOW() WHERE ticker = %s AND reloaded_at IS NULL",
                    (ticker,))
    return n


def load_histories(conn, tickers: list[str], start: dt.date, end: dt.date) -> int:
    s = settings()
    total = 0
    for i, t in enumerate(tickers, 1):
        total += load_history(conn, t, start, end)
        conn.commit()  # 종목 단위 커밋: 중간 실패 시 재시도 범위를 줄인다
        time.sleep(s.krx_sleep)
        if i % 20 == 0:
            log.info("이력 적재 %s/%s", i, len(tickers))
    return total
