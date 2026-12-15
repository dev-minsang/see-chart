"""MariaDB가 떠 있을 때만: KCHART_IT=1 MARIADB_HOST=127.0.0.1 MARIADB_PASSWORD=... pytest
합성 일봉으로 track_day → generate_day(키 없음 = 템플릿)까지, 두 번 돌려도 같은지 본다."""
import os

import pytest

from _synth import make_path

pytestmark = pytest.mark.skipif(os.environ.get("KCHART_IT") != "1", reason="KCHART_IT=1 일 때만")

WAY = [(0, 100), (130, 100), (170, 130), (210, 100), (240, 112), (270, 100.5), (300, 125), (320, 128)]


@pytest.fixture()
def conn():
    from kchart.db import connect
    c = connect()
    with c.cursor() as cur:
        for t in ["daily_commentary", "pattern_track", "daily_tag", "daily_regime", "daily_price", "stock_master"]:
            cur.execute(f"DELETE FROM {t}")
        cur.execute("INSERT INTO stock_master (ticker, name) VALUES ('005930', '삼성전자')")
        df = make_path(WAY) * 700  # 가격대를 7만 원 근처로
        df["volume"] = df["volume"] / 700
        cur.executemany(
            "INSERT INTO daily_price (ticker, trade_date, open, high, low, close, volume, change_pct)"
            " VALUES ('005930', %s, %s, %s, %s, %s, %s, 0)",
            [(d.date(), r.open, r.high, r.low, r.close, int(r.volume)) for d, r in df.iterrows()])
    c.commit()
    yield c, df
    c.close()


def test_track_then_commentary_idempotent(conn):
    from kchart import commentary, patterns
    c, df = conn
    with c.cursor() as cur:
        cur.execute("SELECT status_date FROM pattern_track LIMIT 0")
    last = df.index[-1].date()
    n1 = patterns.track_day(c, last)
    c.commit()
    with c.cursor() as cur:
        cur.execute("SELECT pattern, status, status_date FROM pattern_track WHERE status='CONFIRMED'")
        conf = cur.fetchall()
    assert any(r["pattern"] == "DOUBLE_BOTTOM" for r in conf)
    n2 = patterns.track_day(c, last)
    c.commit()
    with c.cursor() as cur:
        cur.execute("SELECT COUNT(*) n FROM pattern_track")
        assert cur.fetchone()["n"] == n1 == n2

    # 쌍바닥 완성일에 국면 전환까지 있었다고 두고 해설 생성
    d = [r for r in conf if r["pattern"] == "DOUBLE_BOTTOM"][0]["status_date"]
    prev = df.index[df.index.get_loc(str(d)) - 1].date()
    with c.cursor() as cur:
        for day, rg in ((prev, "RANGE"), (d, "UP_TURN")):
            cur.execute("INSERT INTO daily_regime (trade_date, ticker, regime, regime_since, ma20, ma60, ma120,"
                        " atr14, adx14, slope60, vol_ratio, rule_ver)"
                        " VALUES (%s,'005930',%s,%s,70000,69000,68000,1400,22.5,0.4,1.8,'v0.1')", (day, rg, day))
    c.commit()
    assert commentary.generate_day(c, d) == 1
    c.commit()
    with c.cursor() as cur:
        cur.execute("SELECT title, body, source, input_json FROM daily_commentary")
        row = cur.fetchone()
    assert row["source"] == "template" and "상승 전환" in row["title"]
    assert "쌍바닥" in row["input_json"]
