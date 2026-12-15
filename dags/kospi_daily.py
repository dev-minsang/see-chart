"""코스피 일일 배치: 수집(KCHART_PRICE_SOURCE: naver 기본 | pykrx) → 적재(upsert) → 지표 → 판정 → 패턴 → 해설 → JSON 생성 → 배포.

평일 18:00 KST 실행(장 마감 15:30 후 KRX 확정 데이터 반영 시간 여유).
휴장일은 첫 태스크에서 단락(short-circuit)되어 나머지가 skipped 처리된다.
분류·패턴·해설 로직은 kchart.classify / patterns / commentary 에 호출 자리만 있다.
"""
from __future__ import annotations

import datetime as dt
from pathlib import Path

import pendulum
from airflow.sdk import dag, task
from airflow.timetables.trigger import CronTriggerTimetable

from _common import DEFAULT_ARGS, audited

DAG_ID = "kospi_daily"
SITE_DIR = Path("/opt/kchart/site")


def _td(logical_date) -> dt.date:
    from kchart.calendar import trade_date_of
    return trade_date_of(logical_date)


@dag(
    dag_id=DAG_ID,
    schedule=CronTriggerTimetable("0 18 * * 1-5", timezone="Asia/Seoul"),
    start_date=pendulum.datetime(2026, 12, 1, tz="Asia/Seoul"),
    catchup=False,
    max_active_runs=1,
    default_args=DEFAULT_ARGS,
    tags=["kchart", "daily"],
    doc_md=__doc__,
)
def kospi_daily():

    @task.short_circuit
    def is_trading_day(logical_date=None) -> bool:
        from kchart.collect import source
        return source.is_trading_day(_td(logical_date))

    @task
    def refresh_master(logical_date=None) -> int:
        from kchart.collect.source import refresh_master as run
        d = _td(logical_date)
        with audited(DAG_ID, "refresh_master", d) as (conn, res):
            res["rows"] = run(conn, d)
        return res["rows"]

    @task
    def load_ohlcv(logical_date=None) -> list[str]:
        """하루치 upsert. 수정주가 이벤트가 감지된 종목 목록을 다음 태스크로 넘긴다."""
        from kchart.collect.source import load_day
        d = _td(logical_date)
        with audited(DAG_ID, "load_ohlcv", d) as (conn, res):
            out = load_day(conn, d)
            if not out["trading_day"]:
                raise RuntimeError(f"{d}: 영업일인데 일봉이 비어 있음(KRX 반영 지연?). 재시도")
            res["rows"] = out["rows"]
            res["note"] = f"adjusted={len(out['adjusted'])} missing={len(out.get('missing', []))}"
        return out["adjusted"]

    @task
    def reload_adjusted(tickers: list[str], logical_date=None) -> list[str]:
        """수정 이벤트 종목은 10년 이력을 수정주가로 다시 받아 덮어쓴다."""
        from kchart.calendar import years_ago
        from kchart.collect.source import load_histories
        from kchart.config import settings
        d = _td(logical_date)
        if not tickers:
            return []
        with audited(DAG_ID, "reload_adjusted", d) as (conn, res):
            res["rows"] = load_histories(conn, tickers, years_ago(d, settings().history_years), d)
            res["note"] = ",".join(tickers)[:400]
        return tickers

    @task
    def indicators(logical_date=None) -> int:
        from kchart import classify
        d = _td(logical_date)
        with audited(DAG_ID, "indicators", d) as (conn, res):
            res["rows"] = classify.compute_indicators(conn, d)
        return res["rows"]

    @task
    def classify_day(adjusted: list[str], logical_date=None) -> int:
        """당일 판정 + 수정주가 재적재 종목은 전 구간 재판정."""
        from kchart import classify
        from kchart.calendar import years_ago
        from kchart.config import settings
        d = _td(logical_date)
        with audited(DAG_ID, "classify_day", d) as (conn, res):
            n = 0
            if adjusted:
                n += classify.classify_range(conn, years_ago(d, settings().history_years), d, adjusted)
            n += classify.classify_day(conn, d)
            res["rows"] = n
        return n

    @task
    def track_patterns(logical_date=None) -> int:
        """전 종목 전체 이력 재계산(종목당 약 0.1초). 수정주가 재적재 종목도 자동 반영."""
        from kchart import patterns
        d = _td(logical_date)
        with audited(DAG_ID, "track_patterns", d) as (conn, res):
            res["rows"] = patterns.track_day(conn, d)
        return res["rows"]

    @task
    def commentary(logical_date=None) -> int:
        from kchart import commentary as cm
        d = _td(logical_date)
        with audited(DAG_ID, "commentary", d) as (conn, res):
            res["rows"] = cm.generate_day(conn, d)
        return res["rows"]

    @task
    def export_json(logical_date=None) -> dict:
        from kchart.export import export_all
        d = _td(logical_date)
        with audited(DAG_ID, "export_json", d) as (conn, res):
            out = export_all(conn, d)
            res["rows"] = out["stocks"]
        return out

    @task
    def publish(logical_date=None) -> dict:
        from kchart.deploy.publish import publish as run
        return run(_td(logical_date), SITE_DIR)

    gate = is_trading_day()
    master = refresh_master()
    adjusted = load_ohlcv()
    reloaded = reload_adjusted(adjusted)
    ind = indicators()
    cls = classify_day(reloaded)
    pat = track_patterns()
    com = commentary()
    exp = export_json()

    gate >> master >> adjusted
    reloaded >> ind >> cls >> pat >> com >> exp >> publish()


kospi_daily()
