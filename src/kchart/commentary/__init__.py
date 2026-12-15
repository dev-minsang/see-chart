"""LLM 해설 — 호출 자리. 생성·숫자 검증·템플릿 대체는 chartlab.commentary 를 붙인다.

결과는 daily_commentary(trade_date, ticker) 에 upsert. 필요한 환경변수:
GEMINI_API_KEY, GEMINI_MODEL, GEMINI_RPM, GEMINI_MAX_CALLS (.env)

규칙(정의서 v0.1)
- 대상: 전 거래일 대비 국면이 바뀐 종목 + 그날 완성된 패턴.
- 입력은 근거 지표 JSON 하나. 본문 숫자는 입력 JSON과 대조, 어긋나면 재생성 또는 템플릿.
- Gemini 무료 구간 한도는 chartlab 쪽 GEMINI_RPM, GEMINI_MAX_CALLS 로 지킨다.
"""
from __future__ import annotations

import datetime as dt
import logging

log = logging.getLogger(__name__)

PROMPT_VER = "p0.1"


def select_targets(conn, trade_date: dt.date) -> list[dict]:
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT t.ticker, 'REGIME_CHANGE' AS trigger_type,
                   CONCAT(p.regime, '>', t.regime) AS trigger_ref
              FROM daily_regime t
              JOIN daily_regime p
                ON p.ticker = t.ticker
               AND p.trade_date = (SELECT MAX(trade_date) FROM daily_regime
                                    WHERE ticker = t.ticker AND trade_date < t.trade_date)
             WHERE t.trade_date = %s AND t.regime <> p.regime AND t.regime <> 'NA'
            UNION ALL
            SELECT ticker, 'PATTERN_CONFIRMED', CAST(pattern_id AS CHAR)
              FROM pattern_track
             WHERE status_date = %s AND status = 'CONFIRMED'
            """,
            (trade_date, trade_date),
        )
        return list(cur.fetchall())


def generate_day(conn, trade_date: dt.date) -> int:
    targets = select_targets(conn, trade_date)
    log.warning("commentary.generate_day: chartlab 연결 전. 대상 %s건 건너뜀", len(targets))
    return 0
