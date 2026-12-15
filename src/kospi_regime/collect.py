"""수집: 코스피 보통주 유니버스와 수정주가 일봉.

- 종목 목록: FinanceDataReader가 쓰는 GitHub 캐시(fdr_krx_data_cache)의 일자별 KRX 상장 목록 CSV. 로그인 불필요.
- 일봉: 네이버 차트(fchart.stock.naver.com) 수정주가. 로그인 불필요. 거래대금이 없어 종가×거래량으로 근사한다.
- 선택: pykrx (KRX 회원 로그인 필요, 환경변수 KRX_ID/KRX_PW). 거래대금 원값이 필요하면 이쪽.

Airflow에서는 fetch_universe() → fetch_prices() 를 태스크로 나눠 부르면 된다.
"""
from __future__ import annotations

import io
import logging
import re
import time
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import requests

log = logging.getLogger(__name__)

LISTING_URL = "https://raw.githubusercontent.com/FinanceData/fdr_krx_data_cache/refs/heads/master/data/listing/krx/{d}.csv"
NAVER_URL = "https://fchart.stock.naver.com/sise.nhn?timeframe=day&count={count}&requestType=0&symbol={code}"
UA = {"User-Agent": "Mozilla/5.0 (compatible; kospi-regime/0.1)"}
PRICE_COLS = ["open", "high", "low", "close", "volume", "value"]

# 이름 기준 제외 (우선주는 코드 끝자리로 거른다)
EXCLUDE_NAME_PAT = re.compile(r"스팩|리츠|REIT|인프라|ETN|ETF")


def fetch_listing(asof: date | None = None, max_back_days: int = 14) -> tuple[pd.DataFrame, date]:
    """asof 이전 가장 가까운 날짜의 KRX 전체 상장 목록."""
    d = asof or date.today()
    for _ in range(max_back_days):
        url = LISTING_URL.format(d=d.isoformat())
        r = requests.get(url, headers=UA, timeout=30)
        if r.status_code == 200:
            df = pd.read_csv(io.StringIO(r.content.decode("utf-8-sig")), dtype={"Code": str, "MarketId": str})
            return df.drop(columns=[c for c in df.columns if c.startswith("Unnamed") or c == ""], errors="ignore"), d
        d -= timedelta(days=1)
    raise RuntimeError(f"listing cache not found within {max_back_days} days of {asof}")


def kospi_common(listing: pd.DataFrame) -> pd.DataFrame:
    """코스피 보통주만 남긴다. 상장 120일 미만은 판정 단계에서 NA로 처리하므로 여기서는 거르지 않는다."""
    df = listing[listing["MarketId"] == "STK"].copy()
    df = df[df["Code"].str.fullmatch(r"\d{5}0")]  # 보통주: 끝자리 0 (우선주 5·7·9·K 등 제외)
    df = df[~df["Name"].str.contains(EXCLUDE_NAME_PAT)]
    return df.rename(columns={"Code": "ticker", "Name": "name", "Marcap": "marcap"})[
        ["ticker", "name", "marcap", "Close", "Volume", "Amount"]
    ].reset_index(drop=True)


def fetch_universe(asof: date | None = None) -> tuple[pd.DataFrame, date]:
    listing, d = fetch_listing(asof)
    u = kospi_common(listing)
    u["halted"] = u["Volume"].fillna(0) == 0  # 목록 기준일 거래량 0 → 거래정지 추정
    return u, d


def fetch_naver(ticker: str, count: int = 2600, session: requests.Session | None = None) -> pd.DataFrame:
    """네이버 차트 수정주가 일봉. count는 거래일 수 (10년 ≈ 2,460)."""
    s = session or requests
    r = s.get(NAVER_URL.format(count=count, code=ticker), headers=UA, timeout=30)
    r.raise_for_status()
    rows = re.findall(r'data="([^"]+)"', r.text)
    if not rows:
        return pd.DataFrame(columns=PRICE_COLS)
    df = pd.DataFrame([x.split("|") for x in rows], columns=["date", "open", "high", "low", "close", "volume"])
    df["date"] = pd.to_datetime(df["date"], format="%Y%m%d")
    df = df.set_index("date").apply(pd.to_numeric, errors="coerce")
    df["value"] = df["close"] * df["volume"]  # 근사 거래대금
    return df[PRICE_COLS]


def fetch_pykrx(ticker: str, start: str, end: str) -> pd.DataFrame:
    """pykrx 수정주가 (KRX_ID/KRX_PW 환경변수 필요)."""
    from pykrx import stock  # 선택 의존성

    df = stock.get_market_ohlcv(start, end, ticker, adjusted=True)
    df = df.rename(columns={"시가": "open", "고가": "high", "저가": "low", "종가": "close", "거래량": "volume", "거래대금": "value"})
    if "value" not in df:
        df["value"] = df["close"] * df["volume"]
    df.index.name = "date"
    return df[PRICE_COLS]


def fetch_prices(
    tickers: list[str],
    cache_dir: str | Path,
    years: int = 10,
    refresh: bool = False,
    sleep: float = 0.2,
) -> dict[str, pd.DataFrame]:
    """여러 종목 일봉을 받아 cache_dir/{ticker}.csv.gz 로 저장하고 dict로 돌려준다."""
    cache = Path(cache_dir)
    cache.mkdir(parents=True, exist_ok=True)
    count = int(years * 250) + 150  # 지표 준비 기간 여유
    out: dict[str, pd.DataFrame] = {}
    with requests.Session() as sess:
        for i, t in enumerate(tickers, 1):
            f = cache / f"{t}.csv.gz"
            if f.exists() and not refresh:
                out[t] = pd.read_csv(f, index_col="date", parse_dates=["date"])
                continue
            for attempt in range(3):
                try:
                    df = fetch_naver(t, count, sess)
                    break
                except requests.RequestException as e:  # 일시 오류 재시도
                    log.warning("%s fetch failed (%s), retry %d", t, e, attempt + 1)
                    time.sleep(2 * (attempt + 1))
            else:
                continue
            df.to_csv(f)
            out[t] = df
            if i % 50 == 0:
                log.info("fetched %d/%d", i, len(tickers))
            time.sleep(sleep)
    return out


def load_cached(cache_dir: str | Path) -> dict[str, pd.DataFrame]:
    return {
        f.name.split(".")[0]: pd.read_csv(f, index_col="date", parse_dates=["date"])
        for f in sorted(Path(cache_dir).glob("*.csv.gz"))
    }
