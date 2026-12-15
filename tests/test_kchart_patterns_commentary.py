"""kchart 연결부(DB 없이): 일봉 → pattern_track 행, DB 행 → 해설 입력."""
import datetime as dt
import json
from decimal import Decimal

from _synth import make_path
from chartlab.commentary import template_text, verify
from kchart.commentary import make_input
from kchart.patterns import COLUMNS, rows_for_ticker


def test_rows_for_ticker_shape():
    df = make_path([(0, 100), (130, 100), (170, 130), (210, 100), (240, 112), (270, 100.5), (300, 125), (320, 128)])
    prices = df.reset_index().rename(columns={"index": "trade_date"})
    rows = rows_for_ticker("005930", prices)
    assert rows and all(set(COLUMNS) <= set(r) for r in rows)
    keys = [(r["pattern"], r["start_date"]) for r in rows]
    assert len(keys) == len(set(keys))  # 유니크 키 충돌 없음
    json.dumps(rows[0]["points"])


def test_rows_for_short_history_empty():
    df = make_path([(0, 100), (100, 110)])
    assert rows_for_ticker("x", df.reset_index().rename(columns={"index": "trade_date"})) == []


def test_make_input_from_db_rows():
    d = dt.date(2026, 12, 15)
    regime = {"regime": "UP_TURN", "regime_since": d, "ma20": Decimal("68950.40"), "ma60": Decimal("67010"),
              "ma120": Decimal("66500"), "atr14": Decimal("1510.2"), "adx14": Decimal("21.37"),
              "slope60": Decimal("0.418"), "vol_ratio": Decimal("2.31")}
    price = {"close": Decimal("71200"), "change_pct": Decimal("3.42")}
    tags = [{"tag": "VOL_SPIKE", "evidence": '{"vol_ratio": 5.2}'}]
    pats = [{"pattern": "DOUBLE_BOTTOM", "status": "CONFIRMED", "start_date": dt.date(2026, 9, 1),
             "end_date": dt.date(2026, 11, 20), "status_date": d,
             "points": json.dumps({"lines": {"neckline": 70100.0}, "evidence": {"vol_ratio": 2.31}, "metrics": {}})}]
    inp = make_input(d, "005930", "삼성전자", regime, "RANGE", price, tags, pats)
    json.dumps(inp, ensure_ascii=False)
    assert inp["기준일"] == "2026-12-15" and inp["국면"]["이전"] == "횡보"
    assert inp["지표"]["ATR_pct"] == 2.1 and inp["지표"]["이격도20_ATR배"] == 1.5
    assert inp["패턴"][0]["넥라인"] == 70100
    assert verify(template_text(inp), inp) == []
