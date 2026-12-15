"""DAG 공통 설정. 파일명이 _로 시작해 DAG 파일로 파싱되지 않는다(.airflowignore 참고)."""
from __future__ import annotations

import datetime as dt
import logging
from contextlib import contextmanager

log = logging.getLogger("kchart.dag")

DEFAULT_ARGS = {
    "owner": "kchart",
    "retries": 2,
    "retry_delay": dt.timedelta(minutes=10),
}


@contextmanager
def audited(dag_id: str, task_id: str, trade_date: dt.date | None):
    """MariaDB 세션 + batch_run 감사 로그. 블록 안에서 result['rows']를 채우면 건수로 남는다."""
    from kchart.db import connect, log_run

    started = dt.datetime.now()
    result: dict = {"rows": None, "status": "OK", "note": None}
    conn = connect()
    try:
        yield conn, result
        conn.commit()
        log_run(conn, dag_id, task_id, trade_date, result["status"], started, result["rows"], result["note"])
        conn.commit()
    except Exception as e:
        conn.rollback()
        try:
            log_run(conn, dag_id, task_id, trade_date, "FAIL", started, None, repr(e))
            conn.commit()
        except Exception:  # 감사 로그 실패가 원래 예외를 가리지 않게
            log.exception("batch_run 기록 실패")
        raise
    finally:
        conn.close()
