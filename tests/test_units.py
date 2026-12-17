import datetime as dt

import pandas as pd
import pytest

from kchart.collect.ohlcv import detect_adjustments, to_rows
from kchart.collect.universe import classify_security
from kchart.export.json_export import breadth_series, pattern_view, pos52, regime_history, run_days, spark


@pytest.mark.parametrize("ticker,name,expected", [
    ("005930", "삼성전자", ("COMMON", None)),
    ("005935", "삼성전자우", ("PREFERRED", "PREFERRED")),
    ("00088K", "한화3우B", ("PREFERRED", "PREFERRED")),
    ("448760", "하나27호스팩", ("SPAC", "SPAC")),
    ("330590", "롯데리츠", ("REIT", "REIT")),
    ("088980", "맥쿼리인프라", ("INFRA", "INFRA_FUND")),
])
def test_classify_security(ticker, name, expected):
    assert classify_security(ticker, name) == expected


def _day(rows):
    return pd.DataFrame(rows, columns=["ticker", "open", "high", "low", "close", "volume",
                                       "value", "change_pct"]).set_index("ticker")


def test_detect_adjustments_split():
    # A: 정상(+10%), B: 1:5 액면분할(전일 10000 → 기준가 2000, 오늘 2100 = +5%)
    today = _day([("A00000", 0, 0, 0, 11000, 10, 1, 10.0),
                  ("B00000", 0, 0, 0, 2100, 10, 1, 5.0),
                  ("C00000", 0, 0, 0, 500, 0, 0, 0.0)])   # 거래정지는 무시
    prev = {"A00000": 10000, "B00000": 10000, "C00000": 9999}
    out = detect_adjustments(today, prev, 0.01)
    assert [o["ticker"] for o in out] == ["B00000"]
    assert out[0]["prev_close_krx"] == 2000.0


def test_to_rows_halted_fills_ohlc():
    df = _day([("A00000", 0, 0, 0, 1234, 0, 0, 0.0)])
    (row,) = to_rows(df, trade_date=dt.date(2026, 12, 15))
    assert row[2:6] == (1234.0, 1234.0, 1234.0, 1234.0)
    assert row[-2] == 1 and row[-1] == "pykrx"


def test_regime_history_latest_first():
    d = dt.date(2026, 1, 1)
    rows = [{"trade_date": d + dt.timedelta(i), "regime": r}
            for i, r in enumerate(["RANGE", "RANGE", "UP_TURN", "UP_TURN", "RANGE"])]
    h = regime_history(rows)
    assert [x["regime"] for x in h] == ["RANGE", "UP_TURN", "RANGE"]
    assert h[0]["end"] is None
    assert h[1] == {"regime": "UP_TURN", "start": d + dt.timedelta(2), "end": d + dt.timedelta(3)}


def test_spark():
    assert spark([10, 15, 20]) == [0.0, 50.0, 100.0]
    assert spark([]) == []


def test_pattern_view_double_bottom():
    d = [dt.date(2026, 11, 1) + dt.timedelta(i) for i in range(30)]
    p = {"pattern": "DOUBLE_BOTTOM", "status": "CONFIRMED", "start_date": d[0], "end_date": d[20],
         "status_date": d[25], "rule_ver": "p0.1",
         "points": {"pivots": [{"date": "2026-11-01", "kind": "L", "price": 9000},
                               {"date": "2026-11-10", "kind": "H", "price": 10000},
                               {"date": "2026-11-21", "kind": "L", "price": 9050}],
                    "lines": {"neckline": 10000}, "metrics": {}}}
    v = pattern_view(p, 10100, d)
    assert v["neckline"] == 10000 and v["neck_dist_pct"] == 1.0
    assert v["breakout"] == "UP" and v["days"] == 26
    assert [x["label"] for x in v["points"]] == ["저점", "고점", "저점"]
    assert v["lines"][0]["to"]["d"] == d[25]


def test_tag_evidence_json_has_no_nan():
    import json
    import numpy as np
    from kchart.classify import _evidence_json
    out = _evidence_json({"a": np.float64("nan"), "b": np.float32(1.5), "c": float("inf")})
    assert json.loads(out) == {"a": None, "b": 1.5, "c": None}


def test_run_days_counts_trailing_regime():
    assert run_days(["RANGE", "UP_TURN", "UP_TURN", "UP_TURN"]) == 3
    assert run_days(["UP_TURN"]) == 1
    assert run_days([]) == 0
    assert run_days(["RANGE", None]) == 0


def test_breadth_series_fills_missing_regimes_and_sorts():
    import datetime as dt
    d1, d2 = dt.date(2026, 12, 14), dt.date(2026, 12, 15)
    rows = [{"trade_date": d2, "regime": "RANGE", "n": 3}, {"trade_date": d1, "regime": "UP_TURN", "n": 2},
            {"trade_date": d2, "regime": "UP_STRONG", "n": 1}, {"trade_date": d2, "regime": None, "n": 9}]
    out = breadth_series(rows)
    assert [x["d"] for x in out] == [d1, d2]
    assert out[0] == {"d": d1, "UP_STRONG": 0, "UP_TURN": 2, "RANGE": 0, "DOWN_TURN": 0, "DOWN_STRONG": 0}
    assert out[1]["RANGE"] == 3 and out[1]["UP_STRONG"] == 1


def test_pos52_clamps_and_handles_missing():
    assert pos52(150, 100, 200) == 50.0
    assert pos52(250, 100, 200) == 100.0
    assert pos52(50, 100, 200) == 0.0
    assert pos52(None, 100, 200) is None
    assert pos52(150, 200, 200) is None
