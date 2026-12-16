"""네이버 차트 수정주가 이력 적재 (KRX 로그인 불필요). ohlcv.load_history 의 대체 수단.

거래대금은 원천에 없어 종가×거래량으로 근사하고, change_pct 는 전일 수정종가 대비로 채운다.
"""
from __future__ import annotations

import datetime as dt
import logging
import time

import requests

from kospi_regime.collect import fetch_naver

from ..db import upsert
from .ohlcv import OHLCV_COLS, to_rows

log = logging.getLogger(__name__)


def load_history_naver(conn, ticker: str, start: dt.date, end: dt.date, session: requests.Session | None = None) -> int:
    count = int((end - start).days * 250 / 365) + 30
    df = fetch_naver(ticker, count, session)
    df = df[(df.index.date >= start) & (df.index.date <= end)]
    if df.empty:
        return 0
    df = df.assign(change_pct=df["close"].pct_change() * 100)
    df.index = df.index.date
    rows = [r[:-1] + ("naver",) for r in to_rows(df, ticker=ticker)]
    n = upsert(conn, "daily_price", OHLCV_COLS, rows)
    with conn.cursor() as cur:
        cur.execute("DELETE FROM daily_price WHERE ticker = %s AND trade_date < %s", (ticker, start))
        cur.execute("UPDATE stock_master SET first_trade_date = %s WHERE ticker = %s"
                    " AND (first_trade_date IS NULL OR first_trade_date > %s)", (min(df.index), ticker, min(df.index)))
    return n


def load_histories_naver(conn, tickers: list[str], start: dt.date, end: dt.date, sleep: float = 0.2) -> int:
    total = 0
    with requests.Session() as s:
        for i, t in enumerate(tickers, 1):
            for attempt in range(3):
                try:
                    total += load_history_naver(conn, t, start, end, s)
                    break
                except requests.RequestException as e:
                    log.warning("%s 네이버 수집 실패(%s/3): %s", t, attempt + 1, e)
                    time.sleep(2 * (attempt + 1))
            conn.commit()
            time.sleep(sleep)
            if i % 50 == 0:
                log.info("네이버 이력 적재 %s/%s", i, len(tickers))
    return total
