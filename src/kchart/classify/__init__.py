"""1단 국면·2단 이벤트 태그 판정. 규칙은 kospi_regime 패키지(분류 정의서 v0.1)에 있고, 여기는 DB 입출력만 맡는다.

계약
- 입력: v_universe(daily_price + stock_master, 보통주) 의 종목별 수정주가 시계열.
- 출력: daily_regime, daily_tag 에 (trade_date, ticker) 단위 upsert. rule_ver 기록.
- 상장 120거래일 미만은 regime='NA', 거래정지일은 직전 판정 유지.
- 반환값: 기록한 daily_regime 행 수.

국면은 전일 상태(확인 대기·히스테리시스)에 의존하므로, 하루치만 기록할 때도 종목 전체 이력으로 다시 계산해
백필 결과와 같은 값을 쓴다. 종목당 2,500봉 기준 1초 안쪽이라 코스피 전체 매일 재계산해도 몇 분이다.
"""
from __future__ import annotations

import datetime as dt
import json
import logging

import pandas as pd

from kospi_regime import pipeline
from kospi_regime.config import DEFAULT_RULES, RULE_VER, Rules

from ..db import upsert

log = logging.getLogger(__name__)

__all__ = ["RULE_VER", "compute_indicators", "classify_day", "classify_range", "classify_tickers"]

REGIME_COLS = ["trade_date", "ticker", "regime", "regime_since", "candidate", "ma20", "ma60", "ma120",
               "atr14", "adx14", "slope60", "vol_ratio", "halted", "rule_ver"]
TAG_COLS = ["trade_date", "ticker", "tag", "evidence", "rule_ver"]


def _tickers(conn, end: dt.date, tickers: list[str] | None) -> list[str]:
    if tickers:
        return list(tickers)
    with conn.cursor() as cur:
        # end 가 휴장일이거나 원천 미갱신이어도 그 이전 마지막 거래일의 종목으로 판정한다
        cur.execute("SELECT DISTINCT ticker FROM v_universe WHERE trade_date ="
                    " (SELECT MAX(trade_date) FROM daily_price WHERE trade_date <= %s)", (end,))
        return [r["ticker"] for r in cur.fetchall()]


def _history(conn, ticker: str, end: dt.date) -> pd.DataFrame:
    with conn.cursor() as cur:
        cur.execute(
            "SELECT trade_date, open, high, low, close, volume, value, is_halted FROM daily_price"
            " WHERE ticker = %s AND trade_date <= %s ORDER BY trade_date",
            (ticker, end),
        )
        rows = cur.fetchall()
    if not rows:
        return pd.DataFrame()
    df = pd.DataFrame(rows)
    df["trade_date"] = pd.to_datetime(df["trade_date"])
    df = df.set_index("trade_date").astype(float)
    df.loc[df["is_halted"] == 1, "volume"] = 0  # pipeline은 거래량 0을 거래정지로 본다
    return df.drop(columns="is_halted")


def _clean(v):
    if v is None or (not isinstance(v, (str, bytes)) and pd.isna(v)):
        return None
    if isinstance(v, pd.Timestamp):
        return v.date()
    return v


def _evidence_json(ev: dict) -> str:
    """NaN·inf 는 JSON 이 아니라(MariaDB JSON_VALID 실패) null 로 바꾼다. numpy 값은 float 로."""
    import math

    def fix(v):
        try:
            f = float(v)
        except (TypeError, ValueError):
            return v
        return None if math.isnan(f) or math.isinf(f) else f

    return json.dumps({k: fix(v) for k, v in ev.items()}, allow_nan=False, ensure_ascii=False)


def _rows(res: pd.DataFrame, ticker: str) -> tuple[list[tuple], list[tuple]]:
    res = res.copy()
    res.index.name = "trade_date"
    res = res.reset_index().assign(ticker=ticker)
    res["halted"] = res["halted"].astype(int)
    reg = [tuple(_clean(v) for v in r) for r in res[REGIME_COLS].itertuples(index=False)]
    tg = pipeline.to_tag_rows(res)
    tags = [(_clean(r.trade_date), r.ticker, r.tag, _evidence_json(r.evidence), RULE_VER)
            for r in tg.itertuples(index=False)]
    return reg, tags


def classify_tickers(conn, start: dt.date, end: dt.date, tickers: list[str] | None = None,
                     rules: Rules = DEFAULT_RULES) -> int:
    """tickers 각각 전체 이력으로 판정하고 start~end 구간만 기록한다."""
    n = 0
    names = _tickers(conn, end, tickers)
    for i, t in enumerate(names, 1):
        hist = _history(conn, t, end)
        if hist.empty:
            continue
        res = pipeline.run_one(hist, rules)
        res = res[(res.index >= pd.Timestamp(start)) & (res.index <= pd.Timestamp(end))]
        if res.empty:
            continue
        reg, tags = _rows(res, t)
        with conn.cursor() as cur:  # 구간 내 옛 태그는 지우고 다시 쓴다 (조건이 풀린 태그 제거)
            cur.execute("DELETE FROM daily_tag WHERE ticker = %s AND trade_date BETWEEN %s AND %s", (t, start, end))
        n += upsert(conn, "daily_regime", REGIME_COLS, reg)
        if tags:
            upsert(conn, "daily_tag", TAG_COLS, tags)
        conn.commit()
        if i % 100 == 0:
            log.info("판정 %s/%s", i, len(names))
    return n


def compute_indicators(conn, trade_date: dt.date, tickers: list[str] | None = None) -> int:
    """지표는 classify_* 안에서 판정과 함께 계산해 daily_regime 에 기록한다. 별도 테이블이 없어 할 일이 없다."""
    return 0


def classify_day(conn, trade_date: dt.date, tickers: list[str] | None = None) -> int:
    """trade_date 하루의 국면(깜빡임 방지 포함)과 이벤트 태그 판정."""
    return classify_tickers(conn, trade_date, trade_date, tickers)


def classify_range(conn, start: dt.date, end: dt.date, tickers: list[str] | None = None) -> int:
    """백필·수정주가 재적재용. 종목별로 start~end 전체를 다시 판정한다."""
    return classify_tickers(conn, start, end, tickers)
