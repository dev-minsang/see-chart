"""MariaDB가 떠 있을 때만 실행: KCHART_IT=1 MARIADB_HOST=127.0.0.1 MARIADB_PASSWORD=... pytest
pykrx는 가짜로 바꿔 네트워크 없이 수집→적재→수정주가 재적재→JSON 생성까지 확인한다."""
import datetime as dt
import json
import os

import pandas as pd
import pytest

pytestmark = pytest.mark.skipif(os.environ.get("KCHART_IT") != "1", reason="KCHART_IT=1 일 때만")

D1, D2 = dt.date(2026, 12, 14), dt.date(2026, 12, 15)


@pytest.fixture()
def conn():
    from kchart.db import connect
    c = connect()
    with c.cursor() as cur:
        for t in ["daily_commentary", "pattern_track", "daily_tag", "daily_regime", "adjust_event",
                  "daily_price", "stock_master", "batch_run"]:
            cur.execute(f"DELETE FROM {t}")
    c.commit()
    yield c
    c.close()


@pytest.fixture()
def fake_krx(monkeypatch):
    from kchart.collect import krx
    names = {"005930": "삼성전자", "005935": "삼성전자우", "111110": "분할전자"}
    days = {
        D1: [("005930", 100, 110, 95, 105, 1000, 105000, 5.0),
             ("005935", 80, 82, 79, 81, 100, 8100, 1.0),
             ("111110", 10000, 10100, 9900, 10000, 50, 500000, 0.0)],
        # 111110: 1:5 분할 → 기준가 2000, 종가 2100(+5%)
        D2: [("005930", 105, 108, 104, 107, 900, 96300, 1.9),
             ("005935", 81, 81, 80, 80, 90, 7200, -1.23),
             ("111110", 2000, 2150, 1990, 2100, 400, 840000, 5.0)],
    }
    cols = ["ticker", "open", "high", "low", "close", "volume", "value", "change_pct"]
    monkeypatch.setattr(krx, "ticker_list", lambda d, market="KOSPI": list(names))
    monkeypatch.setattr(krx, "ticker_name", lambda t: names[t])
    monkeypatch.setattr(krx, "ohlcv_by_date",
                        lambda d, market="KOSPI": pd.DataFrame(days[d], columns=cols).set_index("ticker"))

    def hist(t, s, e, adjusted=True):
        rows = [(D1, 2000, 2020, 1980, 2000, 250), (D2, 2000, 2150, 1990, 2100, 400)]
        df = pd.DataFrame(rows, columns=["trade_date", "open", "high", "low", "close", "volume"])
        return df.set_index("trade_date")
    monkeypatch.setattr(krx, "ohlcv_history", hist)


def test_pipeline(conn, fake_krx, tmp_path, monkeypatch):
    from kchart.collect.ohlcv import load_day, load_histories
    from kchart.collect.universe import refresh_master
    from kchart.export import export_all
    monkeypatch.setenv("KCHART_KRX_SLEEP", "0")

    refresh_master(conn, D1)
    assert load_day(conn, D1)["adjusted"] == []
    conn.commit()
    out = load_day(conn, D2)
    assert out["adjusted"] == ["111110"]
    load_histories(conn, out["adjusted"], D1, D2)

    # 재실행해도 중복 없음(upsert)
    load_day(conn, D2)
    with conn.cursor() as cur:
        cur.execute("SELECT COUNT(*) n FROM daily_price")
        assert cur.fetchone()["n"] == 6
        cur.execute("SELECT close FROM daily_price WHERE ticker='111110' AND trade_date=%s", (D1,))
        assert float(cur.fetchone()["close"]) == 2000.0   # 수정주가로 덮어씀
        cur.execute("SELECT exclude_reason FROM stock_master WHERE ticker='005935'")
        assert cur.fetchone()["exclude_reason"] == "PREFERRED"
        cur.execute("INSERT INTO daily_regime (trade_date,ticker,regime,rule_ver)"
                    " VALUES (%s,'005930','RANGE','v0.1'), (%s,'005930','UP_TURN','v0.1')", (D1, D2))
        cur.execute("INSERT INTO daily_tag VALUES (%s,'005930','SURGE','{\"atr_mult\":2.7}','v0.1')", (D2,))
    conn.commit()

    from kchart.commentary import select_targets
    assert select_targets(conn, D2)[0]["trigger_ref"] == "RANGE>UP_TURN"

    with conn.cursor() as cur:
        cur.execute("""INSERT INTO pattern_track (ticker,pattern,status,start_date,end_date,detected_date,
                       status_date,points,rule_ver) VALUES ('005930','DOUBLE_BOTTOM','CONFIRMED',%s,%s,%s,%s,%s,'p0.1')""",
                    (D1, D1, D1, D2, json.dumps({"pivots": [{"date": "2026-12-14", "kind": "L", "price": 95}],
                                                  "lines": {"neckline": 106}, "metrics": {}})))
        cur.execute("""INSERT INTO daily_commentary (trade_date,ticker,title,body,source,model,attempts,
                       input_hash,input_json) VALUES (%s,'005930','상승 전환','본문.','llm','m',1,'h','{"close":107}')""",
                    (D2,))
    conn.commit()

    res = export_all(conn, D2, tmp_path)
    assert res["stocks"] == 2   # 우선주 제외
    data = tmp_path / "site" / "data"
    summ = json.loads((data / "summary.json").read_text())
    assert summ["regime_counts"] == {"UP_TURN": 1, "NA": 1}
    assert summ["data_source"]["name"] and "url" in summ["data_source"]
    assert summ["regime_changed"] == 1 and summ["changes"][0]["ticker"] == "005930"
    assert summ["changes"][0]["headline"] == "상승 전환"
    assert summ["pattern_counts"] == {"DOUBLE_BOTTOM": {"CONFIRMED": 1}}
    s = json.loads((data / "stocks" / "005930.json").read_text())
    assert s["regime"]["code"] == "UP_TURN" and s["regime"]["changed_today"] is True
    assert s["series"]["c"] == [105, 107] and s["series"]["regime"] == ["RANGE", "UP_TURN"]
    assert s["commentary"]["facts"] == {"close": 107}
    assert s["patterns"][0]["breakout"] == "UP"
    pj = json.loads((data / "patterns.json").read_text())
    assert pj["patterns"]["DOUBLE_BOTTOM"][0]["today"] is True
    idx = json.loads((data / "stocks" / "index.json").read_text())
    assert {x["t"] for x in idx["stocks"]} == {"005930", "111110"}
    # 두 번째 생성도 원자적으로 교체
    export_all(conn, D2, tmp_path)
    assert not list((tmp_path / "site").glob(".data*"))
