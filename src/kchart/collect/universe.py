"""종목 마스터 갱신과 구조적 제외(우선주·스팩·리츠·인프라펀드) 판정.

일 단위 제외(상장 120거래일 미만, 당일 거래정지)는 분류 단계에서 처리한다.
ETF·ETN은 KOSPI 주식 목록(get_market_ticker_list)에 들어오지 않는다.
"""
from __future__ import annotations

import datetime as dt
import logging
import re

from . import krx
from ..db import upsert

log = logging.getLogger(__name__)

_PREF_NAME = re.compile(r"(우|우B|우C|\d우|\d우B|우\(전환\))$")


def classify_security(ticker: str, name: str) -> tuple[str, str | None]:
    """(sec_type, exclude_reason). exclude_reason이 None이면 판정 대상."""
    n = name.strip()
    if "스팩" in n or "SPAC" in n.upper():
        return "SPAC", "SPAC"
    # 보통주 코드는 끝자리가 0. 우선주는 5·7·9 또는 영문(신형 코드)
    if not ticker.endswith("0") or _PREF_NAME.search(n):
        return "PREFERRED", "PREFERRED"
    if "리츠" in n or "REIT" in n.upper():
        return "REIT", "REIT"
    if "인프라" in n and ("투융자" in n or "맥쿼리" in n):
        return "INFRA", "INFRA_FUND"
    return "COMMON", None


def refresh_master(conn, d: dt.date) -> int:
    """d일 KOSPI 종목 목록으로 마스터를 upsert하고, 목록에서 사라진 종목은 비활성 처리."""
    tickers = krx.ticker_list(d)
    rows = []
    for t in tickers:
        name = krx.ticker_name(t)
        sec_type, reason = classify_security(t, name)
        rows.append((t, name, "KOSPI", sec_type, d, 1, reason))
    n = upsert(conn, "stock_master",
               ["ticker", "name", "market", "sec_type", "last_seen_date", "is_active", "exclude_reason"],
               rows,
               update_columns=["name", "sec_type", "last_seen_date", "is_active", "exclude_reason"])
    with conn.cursor() as cur:
        cur.execute("UPDATE stock_master SET is_active = 0 WHERE last_seen_date < %s AND is_active = 1", (d,))
        if cur.rowcount:
            log.info("비활성 처리(상장폐지 추정): %s건", cur.rowcount)
    return n


def refresh_master_fdr(conn, d: dt.date) -> int:
    """KRX 로그인 없이: FinanceDataReader GitHub 캐시의 상장 목록(d 이전 가장 가까운 날).
    kospi_regime.collect.kospi_common 이 이미 보통주만 남기므로 여기 들어오는 종목은 COMMON.
    단, 목록 기준일이 d와 다르면(캐시 지연) 비활성 처리는 하지 않는다."""
    from kospi_regime.collect import fetch_universe

    u, asof = fetch_universe(d)
    rows = []
    for r in u.itertuples(index=False):
        sec_type, reason = classify_security(r.ticker, r.name)   # 이중 확인
        marcap = None if r.marcap != r.marcap else int(r.marcap)  # NaN 처리
        rows.append((r.ticker, r.name, "KOSPI", sec_type, asof, 1, reason, marcap))
    n = upsert(conn, "stock_master",
               ["ticker", "name", "market", "sec_type", "last_seen_date", "is_active", "exclude_reason", "marcap"],
               rows,
               update_columns=["name", "sec_type", "last_seen_date", "is_active", "exclude_reason", "marcap"])
    if asof == d or (d - asof).days <= 4:
        with conn.cursor() as cur:
            cur.execute("UPDATE stock_master SET is_active = 0 WHERE last_seen_date < %s AND is_active = 1", (asof,))
            if cur.rowcount:
                log.info("비활성 처리(상장폐지 추정): %s건", cur.rowcount)
    else:
        log.warning("상장 목록 캐시가 %s 기준(요청 %s). 비활성 처리 생략", asof, d)
    return n
