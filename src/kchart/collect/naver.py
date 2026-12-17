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


# ---------------------------------------------------------------- 일일 수집 (KRX 로그인 없이)
DAILY_WINDOW = 10   # 종목별로 최근 몇 거래일을 받아 DB와 겹치는 날을 대조할지


def overlap_mismatch(fetched: dict, db_close: dict, tol: float) -> tuple | None:
    """같은 날짜의 수정종가가 tol 넘게 다르면 (날짜, DB값, 원천값). 수정주가 이벤트 신호."""
    for d, c in sorted(fetched.items()):
        pc = db_close.get(d)
        if pc and c and abs(c / pc - 1) > tol:
            return d, pc, c
    return None


def is_trading_day_naver(d: dt.date, probe: str = "005930") -> bool:
    """대표 종목 일봉에 d가 있으면 영업일. 18:00 실행이면 당일 봉이 이미 올라와 있다."""
    df = fetch_naver(probe, 5)
    return bool(len(df)) and d in set(df.index.date)


def load_day_naver(conn, d: dt.date, tickers: list[str], tol: float,
                   sleep: float = 0.2) -> dict:
    """종목별 최근 DAILY_WINDOW 거래일을 받아 upsert. 겹치는 날 종가가 DB와 다르면 재적재 대상으로 돌려준다.

    반환: {'rows': n, 'adjusted': [...], 'trading_day': bool, 'missing': [...]}
    """
    rows_all, adjusted, adj_rows, missing = [], [], [], []
    with requests.Session() as s:
        for t in tickers:
            df = None
            for attempt in range(3):
                try:
                    df = fetch_naver(t, DAILY_WINDOW, s)
                    break
                except requests.RequestException as e:
                    log.warning("%s 네이버 일일 수집 실패(%s/3): %s", t, attempt + 1, e)
                    time.sleep(2 * (attempt + 1))
            time.sleep(sleep)
            if df is None or df.empty:
                missing.append(t)
                continue
            df = df[df.index.date <= d]
            df.index = df.index.date
            with conn.cursor() as cur:
                cur.execute("SELECT trade_date, close FROM daily_price WHERE ticker = %s AND trade_date >= %s",
                            (t, min(df.index)))
                db_close = {r["trade_date"]: float(r["close"]) for r in cur.fetchall()}
            mm = overlap_mismatch({k: float(v) for k, v in df["close"].items() if k < d}, db_close, tol)
            if mm:
                adjusted.append(t)
                adj_rows.append((t, d, mm[1], mm[2], round(mm[2] / mm[1], 6)))
                continue   # 전체 이력을 다시 받을 종목은 여기서 일부만 넣지 않는다
            prev = df["close"].shift(1)
            df = df.assign(change_pct=(df["close"] / prev - 1) * 100)
            # 첫 행은 전일 종가가 창 밖이라 DB 값으로 등락률 계산
            first = min(df.index)
            before = [k for k in db_close if k < first]
            if before:
                df.loc[first, "change_pct"] = (df.loc[first, "close"] / db_close[max(before)] - 1) * 100
            rows_all += [r[:-1] + ("naver",) for r in to_rows(df, ticker=t)]
    n = upsert(conn, "daily_price", OHLCV_COLS, rows_all)
    if adj_rows:
        upsert(conn, "adjust_event", ["ticker", "detected_date", "prev_close_db", "prev_close_krx", "ratio"],
               adj_rows)
        log.info("수정주가 이벤트 감지 %s건: %s", len(adjusted), adjusted[:20])
    if missing:
        log.warning("일봉을 못 받은 종목 %s건: %s", len(missing), missing[:20])
    today_cnt = sum(1 for r in rows_all if r[1] == d)
    return {"rows": n, "adjusted": adjusted, "trading_day": today_cnt > 0, "missing": missing}
