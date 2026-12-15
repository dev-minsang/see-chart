"""1단 국면·2단 이벤트 태그 판정 — 호출 자리만 둔 골격.

실제 규칙은 국면 스레드의 kospi_regime 패키지(pipeline.run_many → db.upsert_results)를 붙인다. DAG는 아래 시그니처만 믿고 호출한다.

계약
- 입력: daily_price(수정주가)에서 종목별 시계열을 읽는다. 지표 계산에 최소 250거래일 lookback.
- 출력: daily_regime, daily_tag 에 (trade_date, ticker) 단위 upsert. rule_ver 기록.
- 상장 120거래일 미만은 regime='NA', 거래정지일은 직전 판정 유지.
- 반환값: 기록한 (종목, 날짜) 행 수.
"""
from __future__ import annotations

import datetime as dt
import logging

log = logging.getLogger(__name__)

RULE_VER = "v0.1"


def compute_indicators(conn, trade_date: dt.date, tickers: list[str] | None = None) -> int:
    """MA20/60/120, ATR14, ADX14, 기울기60, 거래량비, 이격도20, 신고가·신저가N, 스윙점."""
    log.warning("compute_indicators: 아직 구현 전(분류 스레드). 건너뜀")
    return 0


def classify_day(conn, trade_date: dt.date, tickers: list[str] | None = None) -> int:
    """trade_date 하루의 국면(깜빡임 방지 포함)과 이벤트 태그 판정."""
    log.warning("classify_day: 아직 구현 전(분류 스레드). 건너뜀")
    return 0


def classify_range(conn, start: dt.date, end: dt.date, tickers: list[str] | None = None) -> int:
    """백필·수정주가 재적재용. 종목별로 start~end 전체를 순서대로 다시 판정한다
    (국면은 전일 상태에 의존하므로 날짜 순서가 중요)."""
    log.warning("classify_range: 아직 구현 전(분류 스레드). 건너뜀")
    return 0
