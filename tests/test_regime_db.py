"""kchart.classify ↔ MariaDB 왕복. KCHART_IT=1 일 때만 (test_db_integration.py 와 같은 조건)."""
import datetime as dt
import os
import sys
import pathlib

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).parent))
pytestmark = pytest.mark.skipif(os.environ.get("KCHART_IT") != "1", reason="KCHART_IT=1 일 때만")


@pytest.fixture()
def conn():
    from kchart.db import connect
    c = connect()
    with c.cursor() as cur:
        for t in ["daily_tag", "daily_regime", "daily_price", "stock_master"]:
            cur.execute(f"DELETE FROM {t}")
    c.commit()
    yield c
    c.close()


def _seed(conn, ticker="900000"):
    from regime_synth import make
    from kchart.db import upsert
    from kchart.collect.ohlcv import OHLCV_COLS, to_rows
    df = make(n=800)  # 700~704 거래정지
    df.index = df.index.date
    upsert(conn, "stock_master", ["ticker", "name"], [(ticker, "합성")])
    upsert(conn, "daily_price", OHLCV_COLS, to_rows(df, ticker=ticker))
    conn.commit()
    return df


def test_range_then_day_consistent(conn):
    from kchart import classify
    df = _seed(conn)
    days = list(df.index)
    n = classify.classify_range(conn, days[0], days[-1])
    assert n == len(days)
    with conn.cursor() as cur:
        cur.execute("SELECT regime, halted FROM daily_regime ORDER BY trade_date")
        rows = cur.fetchall()
    assert rows[0]["regime"] == "NA" and rows[-1]["regime"] != "NA"
    assert sum(r["halted"] for r in rows) == 5
    before = rows[-1]["regime"]
    # 하루 재판정은 백필 결과와 같아야 한다
    assert classify.classify_day(conn, days[-1]) == 1
    with conn.cursor() as cur:
        cur.execute("SELECT regime FROM daily_regime WHERE trade_date=%s", (days[-1],))
        assert cur.fetchone()["regime"] == before
        cur.execute("SELECT COUNT(*) n FROM daily_tag")
        assert cur.fetchone()["n"] > 0
