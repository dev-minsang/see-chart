import datetime as dt
import os

import pandas as pd
import pytest

from kchart.collect.naver import overlap_mismatch

D = [dt.date(2026, 12, 10) + dt.timedelta(i) for i in range(6)]


def test_overlap_mismatch():
    db = {D[0]: 10000.0, D[1]: 10100.0}
    assert overlap_mismatch({D[0]: 10000.0, D[1]: 10100.0}, db, 0.01) is None
    # 1:5 분할 뒤 네이버는 과거 종가도 수정값(2000)으로 준다
    assert overlap_mismatch({D[0]: 2000.0, D[1]: 2020.0}, db, 0.01) == (D[0], 10000.0, 2000.0)


@pytest.mark.skipif(os.environ.get("KCHART_IT") != "1", reason="KCHART_IT=1 일 때만")
def test_load_day_naver(monkeypatch):
    from kchart.collect import naver
    from kchart.db import connect, upsert
    from kchart.collect.ohlcv import OHLCV_COLS

    def fake(ticker, count, session=None):
        base = {"005930": [100, 101, 102], "111110": [2000, 2020, 2100]}[ticker]
        idx = pd.to_datetime(D[:3])
        return pd.DataFrame({"open": base, "high": base, "low": base, "close": base,
                             "volume": [10, 10, 10], "value": [1, 1, 1]}, index=idx)
    monkeypatch.setattr(naver, "fetch_naver", fake)
    monkeypatch.setattr(naver.time, "sleep", lambda s: None)

    c = connect()
    with c.cursor() as cur:
        cur.execute("DELETE FROM daily_price"); cur.execute("DELETE FROM adjust_event")
    upsert(c, "daily_price", OHLCV_COLS, [
        ("005930", D[0], 100, 100, 100, 100, 10, 1, 0, 0, "naver"),
        ("005930", D[1], 101, 101, 101, 101, 10, 1, 1, 0, "naver"),
        ("111110", D[0], 10000, 10000, 10000, 10000, 10, 1, 0, 0, "naver"),
        ("111110", D[1], 10100, 10100, 10100, 10100, 10, 1, 1, 0, "naver"),
    ])
    c.commit()
    out = naver.load_day_naver(c, D[2], ["005930", "111110"], 0.01, 0)
    c.commit()
    assert out["adjusted"] == ["111110"] and out["trading_day"] is True
    with c.cursor() as cur:
        cur.execute("SELECT close, change_pct FROM daily_price WHERE ticker='005930' AND trade_date=%s", (D[2],))
        r = cur.fetchone()
        assert float(r["close"]) == 102 and abs(float(r["change_pct"]) - 0.990) < 0.01
        cur.execute("SELECT COUNT(*) n FROM daily_price WHERE ticker='111110'")
        assert cur.fetchone()["n"] == 2          # 재적재 대상은 일부만 넣지 않음
        cur.execute("SELECT ratio FROM adjust_event WHERE ticker='111110'")
        assert float(cur.fetchone()["ratio"]) == 0.2
    c.close()
