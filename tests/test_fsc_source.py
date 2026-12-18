import datetime as dt
import os

import pandas as pd
import pytest

from kchart.collect.fsc import _items, adjusted_frame, parse_items

D = [dt.date(2026, 12, 7) + dt.timedelta(i) for i in range(5)]   # 월~금


def _item(d, t, close, vs, name="가나전자", vol=100):
    return {"basDt": d.strftime("%Y%m%d"), "srtnCd": t, "isinCd": "KR7" + t + "000", "itmsNm": name,
            "mrktCtg": "KOSPI", "clpr": str(close), "vs": str(vs), "fltRt": "0", "mkp": str(close),
            "hipr": str(close), "lopr": str(close), "trqu": str(vol), "trPrc": "1000",
            "lstgStCnt": "100", "mrktTotAmt": "100000"}


def test_items_shapes():
    one = {"response": {"header": {"resultCode": "00"},
                        "body": {"totalCount": 1, "items": {"item": _item(D[0], "005930", 100, 0)}}}}
    assert len(_items(one)[0]) == 1
    empty = {"response": {"header": {"resultCode": "00"}, "body": {"totalCount": 0, "items": ""}}}
    assert _items(empty) == ([], 0)
    with pytest.raises(RuntimeError):
        _items({"response": {"header": {"resultCode": "30", "resultMsg": "KEY ERROR"}}})


def test_parse_items_base_price():
    (r,) = parse_items([_item(D[1], "A005930", "2,100", "-7,900")])
    assert r["ticker"] == "005930" and r["base_price"] == 10000.0 and r["close"] == 2100.0


def test_adjusted_frame_split():
    # 10000, 10100 → 1:5 분할(기준가 2020) → 2100, 2200
    raw = pd.DataFrame({"trade_date": D[:4], "open": [10000, 10100, 2100, 2200],
                        "high": [10000, 10100, 2100, 2200], "low": [10000, 10100, 2100, 2200],
                        "close": [10000.0, 10100, 2100, 2200], "base_price": [10000.0, 10000, 2020, 2100]})
    adj, ev = adjusted_frame(raw)
    assert list(adj["close"]) == [2000.0, 2020.0, 2100.0, 2200.0]
    assert len(ev) == 1 and ev[0]["trade_date"] == D[2] and ev[0]["ratio"] == 0.2


@pytest.mark.skipif(os.environ.get("KCHART_IT") != "1", reason="KCHART_IT=1 일 때만")
def test_load_new_catchup(monkeypatch):
    from kchart.collect import fsc
    from kchart.db import connect
    days = {
        D[0]: [_item(D[0], "005930", 100, 0, "삼성전자"), _item(D[0], "005935", 80, 0, "삼성전자우"),
               _item(D[0], "111110", 10000, 0, "분할전자")],
        D[1]: [_item(D[1], "005930", 101, 1, "삼성전자"), _item(D[1], "005935", 81, 1, "삼성전자우"),
               _item(D[1], "111110", 2100, 100, "분할전자")],   # 1:5 분할: 기준가 2000, 대비 +100
    }
    monkeypatch.setattr(fsc, "fetch_day", lambda d, session=None, market="KOSPI": days.get(d, []))
    c = connect()
    with c.cursor() as cur:
        for t in ("daily_price_raw", "daily_price", "adjust_event", "stock_master"):
            cur.execute(f"DELETE FROM {t}")
    c.commit()
    out = fsc.load_new(c, D[0] + dt.timedelta(days=1))           # 화요일 14시: 월요일분
    assert out["dates"] == [D[0]]
    out = fsc.load_new(c, D[3])                                   # 목요일: 화요일분 + 수요일(아직 없음)
    assert out["dates"] == [D[1]] and out["adjusted"] == ["111110"]
    with c.cursor() as cur:
        cur.execute("SELECT trade_date, close FROM daily_price WHERE ticker='111110' ORDER BY trade_date")
        assert [float(r["close"]) for r in cur.fetchall()] == [2000.0, 2100.0]
        cur.execute("SELECT exclude_reason FROM stock_master WHERE ticker='005935'")
        assert cur.fetchone()["exclude_reason"] == "PREFERRED"
        cur.execute("SELECT first_trade_date FROM stock_master WHERE ticker='005930'")
        assert cur.fetchone()["first_trade_date"] == D[0]
    # 재실행해도 같은 결과(새 날짜 없음)
    assert fsc.load_new(c, D[3])["dates"] == []
    # 백필 마무리: 원천으로 전부 다시 계산해도 같은 값
    fsc.finalize_backfill(c)
    with c.cursor() as cur:
        cur.execute("SELECT close FROM daily_price WHERE ticker='111110' ORDER BY trade_date")
        assert [float(r["close"]) for r in cur.fetchall()] == [2000.0, 2100.0]
    c.close()


@pytest.mark.skipif(os.environ.get("KCHART_IT") != "1", reason="KCHART_IT=1 일 때만")
def test_backfill_dates_chunks(monkeypatch):
    from kchart.collect import fsc
    from kchart.db import connect
    calls = []

    def fake_range(start, end, session=None, market="KOSPI"):
        calls.append((start, end))
        d, out = start, []
        while d <= end:
            if d.weekday() < 5:
                out.append(_item(d, "005930", 100, 0, "삼성전자"))
            d += dt.timedelta(days=1)
        return out
    monkeypatch.setattr(fsc, "fetch_range", fake_range)
    monkeypatch.setattr(fsc.time, "sleep", lambda s: None)
    c = connect()
    with c.cursor() as cur:
        cur.execute("DELETE FROM daily_price_raw")
    c.commit()
    days = [dt.date(2026, 11, 2) + dt.timedelta(i) for i in range(30)]   # 30일 = 영업일 22일
    assert fsc.backfill_dates(c, days) == 22
    assert len(calls) == 3 and calls[0] == (dt.date(2026, 11, 2), dt.date(2026, 11, 15))
    c.close()


def test_price_url_version(monkeypatch):
    from kchart.collect import fsc
    monkeypatch.delenv("FSC_PRICE_URL", raising=False)
    monkeypatch.delenv("FSC_API_VER", raising=False)
    assert fsc.price_url().endswith("GetStockSecuritiesInfoService_V3/getStockPriceInfo_V3")
    monkeypatch.setenv("FSC_API_VER", "v3")
    assert fsc.price_url().endswith("GetStockSecuritiesInfoService_V3/getStockPriceInfo_V3")
    monkeypatch.setenv("FSC_PRICE_URL", "https://example.invalid/x")
    assert fsc.price_url() == "https://example.invalid/x"
    assert fsc.price_url("V2").endswith("_V2")
    import pytest
    with pytest.raises(ValueError):
        fsc.price_url("V9")


def test_index_parse_items():
    from kchart.collect.fsc_index import parse_items as parse_index
    items = [{"basDt": "20261217", "idxNm": "코스피", "clpr": "2,710.55", "vs": "-12.30", "fltRt": "-0.45",
              "mkp": "2,720.00", "hipr": "2,725.10", "lopr": "2,700.00", "trqu": "350,000,000", "trPrc": "9000000000000"},
             {"basDt": "20261217", "idxNm": "코스닥", "clpr": "800.1"},     # 다른 지수는 건너뜀
             {"basDt": "20261216", "idxNm": "코스피", "clpr": ""}]          # 종가 없음도 건너뜀
    (r,) = parse_index(items)
    assert r[0] == "KOSPI" and r[1] == dt.date(2026, 12, 17) and r[5] == 2710.55
    assert r[6] == -12.3 and r[7] == -0.45 and r[8] == 350_000_000


def test_redact_service_key():
    from kchart.collect.fsc import redact
    msg = "400 Bad Request for url: https://x/y?serviceKey=abc%2Bdef%3D%3D&resultType=json&idxNm=a"
    out = redact(msg)
    assert "abc" not in out and "serviceKey=***&resultType=json" in out
