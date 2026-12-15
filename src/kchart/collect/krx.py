"""pykrx 얇은 래퍼. 테스트에서 이 모듈만 바꿔 끼우면 네트워크 없이 검증할 수 있다.

pykrx 1.2.x부터 KRX 로그인이 필요한 API가 있어 환경변수 KRX_ID, KRX_PW를 설정해야 한다.
데이터 라이선스(재배포 조건)는 공개 전에 별도로 확인한다(프로젝트 지침).
"""
from __future__ import annotations

import datetime as dt
import logging
import time

import pandas as pd

log = logging.getLogger(__name__)

_COLMAP = {
    "시가": "open", "고가": "high", "저가": "low", "종가": "close",
    "거래량": "volume", "거래대금": "value", "등락률": "change_pct",
}


def _ymd(d: dt.date) -> str:
    return d.strftime("%Y%m%d")


def _retry(fn, *args, tries: int = 3, sleep: float = 2.0, **kw):
    for i in range(tries):
        try:
            return fn(*args, **kw)
        except Exception as e:  # pykrx는 네트워크·파싱 오류를 여러 형태로 던진다
            if i == tries - 1:
                raise
            log.warning("pykrx 호출 실패(%s/%s): %s", i + 1, tries, e)
            time.sleep(sleep * (i + 1))


def ticker_list(d: dt.date, market: str = "KOSPI") -> list[str]:
    from pykrx import stock
    return list(_retry(stock.get_market_ticker_list, _ymd(d), market=market))


def ticker_name(ticker: str) -> str:
    from pykrx import stock
    return str(_retry(stock.get_market_ticker_name, ticker))


def ohlcv_by_date(d: dt.date, market: str = "KOSPI") -> pd.DataFrame:
    """하루치 전 종목 일봉(비수정). index=ticker."""
    from pykrx import stock
    df = _retry(stock.get_market_ohlcv, _ymd(d), market=market)
    df = df.rename(columns=_COLMAP)
    df.index.name = "ticker"
    return df


def ohlcv_history(ticker: str, start: dt.date, end: dt.date, adjusted: bool = True) -> pd.DataFrame:
    """한 종목의 기간 일봉(수정주가). index=trade_date."""
    from pykrx import stock
    df = _retry(stock.get_market_ohlcv, _ymd(start), _ymd(end), ticker, adjusted=adjusted)
    df = df.rename(columns=_COLMAP)
    df.index = pd.to_datetime(df.index).date
    df.index.name = "trade_date"
    return df


def is_trading_day(d: dt.date) -> bool:
    """d가 KRX 영업일인지. 직전 영업일 조회 결과가 d 자신이면 영업일."""
    from pykrx import stock
    nearest = _retry(stock.get_nearest_business_day_in_a_week, _ymd(d), prev=True)
    return str(nearest) == _ymd(d)


def nearest_trading_day(d: dt.date) -> dt.date:
    """d 또는 그 이전의 가장 가까운 영업일."""
    from pykrx import stock
    s = str(_retry(stock.get_nearest_business_day_in_a_week, _ymd(d), prev=True))
    return dt.datetime.strptime(s, "%Y%m%d").date()
