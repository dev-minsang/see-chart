import pandas as pd
import pytest

from chartlab.indicators import add_indicators, normalize_ohlcv
from chartlab.patterns import detect_patterns, to_rows, status_on
from _synth import make_path

CASES = {
    "DOUBLE_BOTTOM": [(0, 100), (130, 100), (170, 130), (210, 100), (240, 112), (270, 100.5), (300, 125), (320, 128)],
    "DOUBLE_TOP": [(0, 100), (130, 100), (170, 70), (210, 100), (240, 88), (270, 99.5), (300, 75), (320, 72)],
    "HEAD_SHOULDERS": [(0, 60), (80, 70), (140, 95), (160, 86), (185, 104), (210, 86.5), (235, 95.5), (260, 80), (280, 78)],
    "TRIANGLE": [(0, 85), (150, 125), (170, 99), (190, 121), (210, 103), (230, 117), (236, 112), (246, 128), (260, 130)],
}


def prep(w, seed=0):
    return add_indicators(normalize_ohlcv(make_path(w, seed=seed)))


@pytest.mark.parametrize("name", CASES)
def test_pattern_found_and_confirmed(name):
    df = prep(CASES[name])
    rows = to_rows(df, detect_patterns(df), "005930")
    hit = [r for r in rows if r["pattern"] == name and r["status"] == "CONFIRMED"]
    assert hit, rows
    r = hit[0]
    assert r["start_date"] <= r["end_date"] <= r["detected_date"] <= r["status_date"]
    assert r["points"]["pivots"]


def test_triangle_breakout_up():
    df = prep(CASES["TRIANGLE"])
    tri = [r for r in to_rows(df, detect_patterns(df), "x") if r["pattern"] == "TRIANGLE"]
    assert any(r["points"]["evidence"].get("direction") == "UP" for r in tri)


@pytest.mark.parametrize("name", CASES)
def test_no_lookahead(name):
    """t 까지 잘라서 돌린 결과 = 전체로 돌린 결과를 t 시점 상태로 되돌린 것."""
    full_df = prep(CASES[name])
    full = detect_patterns(full_df)
    for cut in range(120, len(full_df), 7):
        t = full_df.index[cut]
        part = detect_patterns(full_df, asof=t)
        exp = set()
        for c in full:
            if c.detect_idx > cut:
                continue
            st = c.status if c.status_idx <= cut and c.status != "FORMING" else "FORMING"
            exp.add((c.pattern, tuple(sorted(c.pivot_ids)), st))
        got = {(c.pattern, tuple(sorted(c.pivot_ids)), c.status) for c in part}
        assert got == exp, (t, got ^ exp)


def test_flat_noise_has_no_confirmed_hs():
    df = prep([(0, 100), (400, 100)], seed=3)
    rows = to_rows(df, detect_patterns(df), "x")
    assert not [r for r in rows if r["pattern"] == "HEAD_SHOULDERS"]


def test_status_on_picks_day():
    df = prep(CASES["DOUBLE_BOTTOM"])
    rows = to_rows(df, detect_patterns(df), "x")
    r = [r for r in rows if r["status"] == "CONFIRMED"][0]
    assert r in status_on(rows, r["status_date"])
