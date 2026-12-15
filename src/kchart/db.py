"""MariaDB 접속과 적재 유틸. pymysql(순수 파이썬, ARM에서 빌드 불필요)을 쓴다."""
from __future__ import annotations

import contextlib
import datetime as dt
import logging
from typing import Iterable, Iterator, Sequence

import pymysql
import pymysql.cursors

from .config import DBConfig

log = logging.getLogger(__name__)


def connect(cfg: DBConfig | None = None) -> pymysql.connections.Connection:
    cfg = cfg or DBConfig()
    return pymysql.connect(
        host=cfg.host, port=cfg.port, user=cfg.user, password=cfg.password,
        database=cfg.database, charset="utf8mb4", autocommit=False,
        cursorclass=pymysql.cursors.DictCursor,
    )


@contextlib.contextmanager
def session(cfg: DBConfig | None = None) -> Iterator[pymysql.connections.Connection]:
    """커밋/롤백을 묶은 접속 컨텍스트."""
    conn = connect(cfg)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def upsert(conn, table: str, columns: Sequence[str], rows: Iterable[Sequence],
           update_columns: Sequence[str] | None = None, batch_size: int = 2000) -> int:
    """INSERT ... ON DUPLICATE KEY UPDATE 배치 적재. 반환값은 넘긴 행 수.

    update_columns를 생략하면 columns 전체를 갱신한다(키 컬럼 갱신은 무해).
    MariaDB 11.x는 VALUES() 함수를 계속 지원한다.
    """
    update_columns = list(update_columns or columns)
    cols = ", ".join(f"`{c}`" for c in columns)
    ph = ", ".join(["%s"] * len(columns))
    upd = ", ".join(f"`{c}` = VALUES(`{c}`)" for c in update_columns)
    sql = f"INSERT INTO `{table}` ({cols}) VALUES ({ph}) ON DUPLICATE KEY UPDATE {upd}"
    n = 0
    batch: list[Sequence] = []
    with conn.cursor() as cur:
        for r in rows:
            batch.append(tuple(r))
            if len(batch) >= batch_size:
                cur.executemany(sql, batch)
                n += len(batch)
                batch.clear()
        if batch:
            cur.executemany(sql, batch)
            n += len(batch)
    return n


def log_run(conn, dag_id: str, task_id: str, trade_date: dt.date | None, status: str,
            started_at: dt.datetime, row_count: int | None = None, note: str | None = None) -> None:
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO batch_run (dag_id, task_id, trade_date, status, row_count, note, started_at)"
            " VALUES (%s,%s,%s,%s,%s,%s,%s)",
            (dag_id, task_id, trade_date, status, row_count, (note or "")[:500], started_at),
        )
