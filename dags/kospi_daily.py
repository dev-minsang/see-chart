"""코스피 일일 배치: 새 거래일 적재 → (조정 종목 재계산) → 지표 → 판정 → 패턴 → 해설 → JSON → 배포.

수집처는 KCHART_PRICE_SOURCE 로 고른다(kchart.collect.source).
- fsc(공개용, 공공데이터포털 금융위 주식시세): 매일 14:00 KST. D일 데이터가 다음 영업일 13시 이후
  올라오므로, 마지막 적재일 이후 비어 있는 거래일을 모두 따라잡는다.
- naver / pykrx(개발·검증용): 평일 18:00 KST, 당일 장 마감 데이터.
새 거래일이 없으면(휴장·미갱신) 첫 태스크에서 단락되어 나머지는 skipped.
아래 태스크의 기준일(as_of)은 실행 시각이 아니라 이번에 적재한 마지막 거래일이다.
"""
from __future__ import annotations

import datetime as dt
import os
from pathlib import Path

import pendulum
from airflow.sdk import dag, task
from airflow.timetables.trigger import CronTriggerTimetable

from _common import DEFAULT_ARGS, audited

DAG_ID = "kospi_daily"
SITE_DIR = Path("/opt/kchart/site")
CRON = "0 14 * * *" if os.environ.get("KCHART_PRICE_SOURCE", "naver").lower() == "fsc" else "0 18 * * 1-5"


def _run_date(logical_date) -> dt.date:
    from kchart.calendar import trade_date_of
    return trade_date_of(logical_date)


def _d(s: str) -> dt.date:
    return dt.date.fromisoformat(s)


@dag(
    dag_id=DAG_ID,
    schedule=CronTriggerTimetable(CRON, timezone="Asia/Seoul"),
    start_date=pendulum.datetime(2026, 12, 1, tz="Asia/Seoul"),
    catchup=False,
    max_active_runs=1,
    default_args=DEFAULT_ARGS,
    tags=["kchart", "daily"],
    doc_md=__doc__,
)
def kospi_daily():

    @task
    def load_new(logical_date=None) -> dict:
        """새 거래일 수집·적재(+종목 마스터). 조정 이벤트 종목 목록을 함께 넘긴다."""
        from kchart.collect import source
        run = _run_date(logical_date)
        with audited(DAG_ID, "load_new", run) as (conn, res):
            out = source.load_new(conn, run)
            res["rows"] = out["rows"]
            res["status"] = "OK" if out["dates"] else "SKIP"
            res["note"] = (f"src={source.name()} dates={[d.isoformat() for d in out['dates']]}"
                           f" adjusted={len(out['adjusted'])} missing={len(out.get('missing', []))}")
        return {"dates": [d.isoformat() for d in out["dates"]], "adjusted": out["adjusted"]}

    @task.short_circuit
    def has_new(batch: dict) -> bool:
        return bool(batch["dates"])

    @task
    def reload_adjusted(batch: dict) -> dict:
        """조정 이벤트 종목은 이력 전체를 수정주가로 다시 맞춘다(fsc 는 DB 안에서 재계산)."""
        from kchart.calendar import years_ago
        from kchart.collect.source import load_histories
        from kchart.config import settings
        as_of = _d(batch["dates"][-1])
        if batch["adjusted"]:
            with audited(DAG_ID, "reload_adjusted", as_of) as (conn, res):
                res["rows"] = load_histories(conn, batch["adjusted"],
                                             years_ago(as_of, settings().history_years), as_of)
                res["note"] = ",".join(batch["adjusted"])[:400]
        return batch

    @task
    def load_index(batch: dict) -> dict:
        """첫 화면 코스피 지수 차트용 지수 일봉. 실패해도 종목 배치는 계속 간다(batch_run 에 SKIP 과 사유로만 남김).
        금융위 「지수시세정보」 활용신청이 안 됐거나 응답이 바뀌면 지수 차트만 갱신되지 않는다."""
        from kchart.collect.fsc import redact
        from kchart.collect.fsc_index import load_index as run
        as_of = _d(batch["dates"][-1])
        with audited(DAG_ID, "load_index", as_of) as (conn, res):
            try:
                res["rows"] = run(conn, as_of)
            except Exception as e:      # noqa: BLE001 - 지수 실패가 종목 판정을 막지 않게 한다
                conn.rollback()
                res["status"], res["note"] = "SKIP", ("지수 수집 실패(종목 배치는 계속): " + redact(repr(e)))[:400]
        return batch

    @task
    def indicators(batch: dict) -> dict:
        from kchart import classify
        as_of = _d(batch["dates"][-1])
        with audited(DAG_ID, "indicators", as_of) as (conn, res):
            res["rows"] = classify.compute_indicators(conn, as_of)
        return batch

    @task
    def classify_days(batch: dict) -> dict:
        """새 거래일 판정(여러 날을 따라잡았으면 그 구간) + 조정 종목은 전 구간 재판정."""
        from kchart import classify
        from kchart.calendar import years_ago
        from kchart.config import settings
        first, as_of = _d(batch["dates"][0]), _d(batch["dates"][-1])
        with audited(DAG_ID, "classify_days", as_of) as (conn, res):
            n = 0
            if batch["adjusted"]:
                n += classify.classify_range(conn, years_ago(as_of, settings().history_years), as_of,
                                             batch["adjusted"])
            n += classify.classify_day(conn, as_of) if first == as_of else \
                classify.classify_range(conn, first, as_of)
            res["rows"] = n
        return batch

    @task
    def track_patterns(batch: dict) -> dict:
        """전 종목 전체 이력 재계산(종목당 약 0.1초). 조정 종목도 자동 반영."""
        from kchart import patterns
        as_of = _d(batch["dates"][-1])
        with audited(DAG_ID, "track_patterns", as_of) as (conn, res):
            res["rows"] = patterns.track_day(conn, as_of)
        return batch

    @task
    def commentary(batch: dict) -> dict:
        from kchart import commentary as cm
        with audited(DAG_ID, "commentary", _d(batch["dates"][-1])) as (conn, res):
            res["rows"] = sum(cm.generate_day(conn, _d(x)) for x in batch["dates"])
        return batch

    @task
    def export_json(batch: dict) -> str:
        from kchart.export import export_all
        as_of = _d(batch["dates"][-1])
        with audited(DAG_ID, "export_json", as_of) as (conn, res):
            res["rows"] = export_all(conn, as_of)["stocks"]
        return as_of.isoformat()

    @task
    def publish(as_of: str) -> dict:
        from kchart.deploy.publish import publish as run
        return run(_d(as_of), SITE_DIR)

    batch = load_new()
    gated = has_new(batch)
    reloaded = reload_adjusted(batch)
    gated >> reloaded
    idx = load_index(reloaded)         # 지수는 종목 판정과 나란히 받고, 내보내기 전에 끝난다. 실패해도 막지 않는다
    exported = export_json(commentary(track_patterns(classify_days(indicators(reloaded)))))
    idx >> exported
    publish(exported)


kospi_daily()
