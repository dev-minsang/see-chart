"""3단 패턴(쌍바닥·쌍봉·헤드앤숄더·삼각수렴) — 호출 자리.

구현은 패턴·해설 스레드의 chartlab 패키지(chartlab.pipeline.patterns_for_ticker)를 붙인다.
계약
- 종목당 10년치 재계산이 약 0.1초라 매일 전체 이력을 다시 계산해 pattern_track 에 upsert 한다
  (최근 N봉만 자르면 지그재그 시작점이 흔들려 유니크 키 start_date 가 바뀜).
  그래서 수정주가 재적재 종목도 따로 처리할 필요가 없다.
- (ticker, pattern, start_date, rule_ver) 가 같은 패턴의 식별자.
- 반환값: upsert 한 행 수.
"""
from __future__ import annotations

import datetime as dt
import logging

log = logging.getLogger(__name__)


def track_day(conn, trade_date: dt.date, tickers: list[str] | None = None) -> int:
    """trade_date 까지의 전체 이력으로 패턴을 재계산(tickers=None 이면 판정 대상 전체)."""
    log.warning("patterns.track_day: chartlab 연결 전. 건너뜀")
    return 0
