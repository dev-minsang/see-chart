"""10년 백필(수동 실행 전용).

현재 KOSPI 상장 종목을 대상으로 기간 전체 수정주가를 종목별로 받아 적재하고,
분류·패턴을 날짜 순서대로 전 구간 다시 판정한 뒤 JSON을 만든다.

- 대상은 '현재 상장 종목'이다. 상장폐지 종목은 넣지 않는다(서비스가 현재 국면 진단이므로).
  패턴 성과 검증 등에서 생존 편향이 문제되면 별도 수집이 필요하다.
- KRX 부담을 줄이려 배치 단위 매핑 태스크를 한 번에 하나만 돌린다(약 950종목, 수십 분~수 시간).
- 실패한 배치만 Clear 해서 다시 돌리면 된다(upsert라 중복 적재 걱정 없음).

실행 예: Trigger DAG w/ config → {"end_date": "2026-12-15", "years": 10}
일부 종목만: {"tickers": ["005930", "000660"]}
"""
from __future__ import annotations

import datetime as dt
from pathlib import Path

import pendulum
from airflow.sdk import Param, dag, task

from _common import DEFAULT_ARGS, audited

DAG_ID = "kospi_backfill"
SITE_DIR = Path("/opt/kchart/site")


def _range(params) -> tuple[dt.date, dt.date]:
    from kchart.calendar import years_ago
    end = dt.date.fromisoformat(params["end_date"]) if params.get("end_date") else \
        pendulum.now("Asia/Seoul").date()
    start = dt.date.fromisoformat(params["start_date"]) if params.get("start_date") else \
        years_ago(end, int(params["years"]))
    return start, end


@dag(
    dag_id=DAG_ID,
    schedule=None,
    start_date=pendulum.datetime(2026, 12, 1, tz="Asia/Seoul"),
    catchup=False,
    max_active_runs=1,
    default_args=DEFAULT_ARGS,
    tags=["kchart", "backfill"],
    doc_md=__doc__,
    params={
        "end_date": Param(None, type=["null", "string"], format="date", description="기본: 오늘(KST)"),
        "start_date": Param(None, type=["null", "string"], format="date", description="기본: end_date - years"),
        "years": Param(10, type="integer", minimum=1, maximum=15),
        "tickers": Param([], type="array", description="비우면 현재 KOSPI 보통주 전체"),
        "batch_size": Param(25, type="integer", minimum=1, maximum=200),
        "publish": Param(False, type="boolean", description="끝나면 정적 사이트에 배포"),
    },
)
def kospi_backfill():

    @task
    def plan(params=None) -> list[list[str]]:
        from kchart.collect import source
        start, end = _range(params)
        # end가 휴장일이어도 종목 목록은 받을 수 있게 직전 영업일 기준으로
        with audited(DAG_ID, "plan", end) as (conn, res):
            if source.name() == "pykrx":
                from kchart.collect import krx
                source.refresh_master(conn, krx.nearest_trading_day(end))
            else:  # FDR 상장 목록은 end 이전 가장 가까운 날을 스스로 찾는다
                source.refresh_master(conn, end)
            conn.commit()
            if params["tickers"]:
                tickers = list(params["tickers"])
            else:
                with conn.cursor() as cur:
                    cur.execute("SELECT ticker FROM stock_master"
                                " WHERE is_active = 1 AND exclude_reason IS NULL ORDER BY ticker")
                    tickers = [r["ticker"] for r in cur.fetchall()]
            res["rows"] = len(tickers)
            res["note"] = f"{start}~{end}"
        size = int(params["batch_size"])
        return [tickers[i:i + size] for i in range(0, len(tickers), size)]

    @task(max_active_tis_per_dagrun=1, retries=3)
    def load_batch(tickers: list[str], params=None) -> int:
        from kchart.collect.source import load_histories
        start, end = _range(params)
        with audited(DAG_ID, "load_batch", end) as (conn, res):
            res["rows"] = load_histories(conn, tickers, start, end)
            res["note"] = f"{tickers[0]}..{tickers[-1]}"
        return res["rows"]

    @task
    def classify_all(params=None) -> int:
        from kchart import classify
        start, end = _range(params)
        tickers = list(params["tickers"]) or None
        with audited(DAG_ID, "classify_all", end) as (conn, res):
            res["rows"] = classify.compute_indicators(conn, end, tickers) + \
                classify.classify_range(conn, start, end, tickers)
        return res["rows"]

    @task
    def patterns_all(params=None) -> int:
        from kchart import patterns
        _, end = _range(params)
        tickers = list(params["tickers"]) or None
        with audited(DAG_ID, "patterns_all", end) as (conn, res):
            res["rows"] = patterns.track_day(conn, end, tickers)
        return res["rows"]

    @task
    def export_json(params=None) -> dict:
        from kchart.export import export_all
        _, end = _range(params)
        with audited(DAG_ID, "export_json", end) as (conn, res):
            with conn.cursor() as cur:  # end가 휴장일이면 마지막 거래일 기준
                cur.execute("SELECT MAX(trade_date) AS d FROM daily_price WHERE trade_date <= %s", (end,))
                as_of = cur.fetchone()["d"] or end
            out = export_all(conn, as_of)
            res["rows"] = out["stocks"]
        return {**out, "as_of": as_of.isoformat()}

    @task.short_circuit
    def want_publish(params=None) -> bool:
        return bool(params["publish"])

    @task
    def publish(out: dict) -> dict:
        from kchart.deploy.publish import publish as run
        return run(dt.date.fromisoformat(out["as_of"]), SITE_DIR)

    batches = plan()
    loaded = load_batch.expand(tickers=batches)
    exp = export_json()
    loaded >> classify_all() >> patterns_all() >> exp
    exp >> want_publish() >> publish(exp)


kospi_backfill()
