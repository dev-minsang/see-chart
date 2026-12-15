"""3단 패턴(쌍바닥·쌍봉·헤드앤숄더·삼각수렴): chartlab.patterns 를 DB에 연결한다.

계약
- 종목당 10년치 재계산이 약 0.1초라 매일 전체 이력을 다시 계산해 pattern_track 에 upsert 한다
  (최근 N봉만 자르면 지그재그 시작점이 흔들려 유니크 키 start_date 가 바뀜).
  그래서 수정주가 재적재 종목도 따로 처리할 필요가 없다.
- (ticker, pattern, start_date, rule_ver) 가 같은 패턴의 식별자.
  재계산 결과에 없는 행(수정주가 재적재로 사라진 패턴, 옛 rule_ver 행)은 지운다.
- 반환값: upsert 한 행 수.
"""
from __future__ import annotations

import datetime as dt
import json
import logging

import pandas as pd

from chartlab import RULE_VER
from chartlab.indicators import add_indicators, normalize_ohlcv
from chartlab.patterns import detect_patterns, to_rows

from ..db import upsert

log = logging.getLogger(__name__)

COLUMNS = ["ticker", "pattern", "status", "start_date", "end_date", "detected_date", "status_date", "points", "rule_ver"]


def _universe(conn, trade_date: dt.date) -> list[str]:
    with conn.cursor() as cur:
        cur.execute("SELECT ticker FROM v_universe WHERE trade_date = %s AND is_halted = 0 ORDER BY ticker", (trade_date,))
        return [r["ticker"] for r in cur.fetchall()]


def _load_prices(conn, ticker: str, trade_date: dt.date) -> pd.DataFrame:
    with conn.cursor() as cur:
        cur.execute(
            "SELECT trade_date, open, high, low, close, volume FROM daily_price"
            " WHERE ticker = %s AND trade_date <= %s AND is_halted = 0 ORDER BY trade_date",
            (ticker, trade_date),
        )
        rows = cur.fetchall()
    df = pd.DataFrame(rows, columns=["trade_date", "open", "high", "low", "close", "volume"])
    for c in ("open", "high", "low", "close", "volume"):
        df[c] = df[c].astype(float)
    return df


def rows_for_ticker(ticker: str, prices: pd.DataFrame) -> list[dict]:
    """DB 없이 쓰는 순수 함수: 일봉 → pattern_track 행."""
    if len(prices) < 120:  # 정의서: 상장 120거래일 전에는 판정하지 않는다
        return []
    df = add_indicators(normalize_ohlcv(prices))
    rows = to_rows(df, detect_patterns(df), ticker, RULE_VER)
    # 유니크 키 (pattern, start_date)가 겹치면(끝난 삼각수렴과 같은 첫 피벗으로 새 삼각수렴 등) 나중 것을 남긴다
    return list({(r["pattern"], r["start_date"]): r for r in rows}.values())


def _delete_stale(conn, ticker: str, keep: set[tuple[str, str]]) -> None:
    """keep: 이번 계산에 나온 (pattern, start_date). 나머지 같은 rule_ver 행과 다른 rule_ver 행은 지운다
    (규칙이 바뀌면 전체 이력을 새 규칙으로 다시 계산하므로 옛 규칙 행이 화면에 섞이지 않게)."""
    with conn.cursor() as cur:
        cur.execute("DELETE FROM pattern_track WHERE ticker = %s AND rule_ver <> %s", (ticker, RULE_VER))
        cur.execute("SELECT pattern_id, pattern, start_date FROM pattern_track WHERE ticker = %s AND rule_ver = %s",
                    (ticker, RULE_VER))
        stale = [r["pattern_id"] for r in cur.fetchall() if (r["pattern"], str(r["start_date"])) not in keep]
        if stale:
            cur.executemany("DELETE FROM pattern_track WHERE pattern_id = %s", [(i,) for i in stale])


def track_day(conn, trade_date: dt.date, tickers: list[str] | None = None) -> int:
    """trade_date 까지의 전체 이력으로 패턴을 재계산(tickers=None 이면 판정 대상 전체)."""
    tickers = tickers or _universe(conn, trade_date)
    total, failed = 0, []
    for tk in tickers:
        try:
            rows = rows_for_ticker(tk, _load_prices(conn, tk, trade_date))
        except Exception:  # 한 종목 오류로 배치를 멈추지 않는다
            log.exception("패턴 계산 실패 %s", tk)
            failed.append(tk)
            continue
        _delete_stale(conn, tk, {(r["pattern"], r["start_date"]) for r in rows})
        total += upsert(conn, "pattern_track", COLUMNS,
                        ([r[c] if c != "points" else json.dumps(r["points"], ensure_ascii=False) for c in COLUMNS] for r in rows),
                        update_columns=["status", "end_date", "detected_date", "status_date", "points"])
    log.info("patterns.track_day %s: %d종목, %d행, 실패 %d", trade_date, len(tickers), total, len(failed))
    if failed and len(failed) > max(5, len(tickers) // 20):
        raise RuntimeError(f"패턴 계산 실패 종목이 너무 많음: {len(failed)}개 (예: {failed[:5]})")
    return total
