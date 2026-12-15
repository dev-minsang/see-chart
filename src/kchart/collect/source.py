"""수집처 선택. KCHART_PRICE_SOURCE=naver(기본, 로그인 불필요) | pykrx(KRX_ID/KRX_PW 필요).

DAG는 이 모듈만 부른다. 수집처·KRX 데이터 라이선스는 공개 전에 별도 확인(프로젝트 지침).
"""
from __future__ import annotations

import datetime as dt
import os

from ..config import settings


def name() -> str:
    return os.environ.get("KCHART_PRICE_SOURCE", "naver").lower()


def is_trading_day(d: dt.date) -> bool:
    if name() == "pykrx":
        from . import krx
        return krx.is_trading_day(d)
    from .naver import is_trading_day_naver
    return is_trading_day_naver(d)


def refresh_master(conn, d: dt.date) -> int:
    if name() == "pykrx":
        from .universe import refresh_master as run
    else:
        from .universe import refresh_master_fdr as run
    return run(conn, d)


def active_tickers(conn) -> list[str]:
    with conn.cursor() as cur:
        cur.execute("SELECT ticker FROM stock_master WHERE is_active = 1 AND exclude_reason IS NULL ORDER BY ticker")
        return [r["ticker"] for r in cur.fetchall()]


def load_day(conn, d: dt.date) -> dict:
    s = settings()
    if name() == "pykrx":
        from .ohlcv import load_day as run
        return run(conn, d)
    from .naver import load_day_naver
    return load_day_naver(conn, d, active_tickers(conn), s.adjust_tolerance, s.krx_sleep)


def load_histories(conn, tickers: list[str], start: dt.date, end: dt.date) -> int:
    if name() == "pykrx":
        from .ohlcv import load_histories as run
        return run(conn, tickers, start, end)
    from .naver import load_histories_naver
    return load_histories_naver(conn, tickers, start, end, settings().krx_sleep)
