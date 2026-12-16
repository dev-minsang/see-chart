"""1단 추세 국면 판정 (정의서 v0.1 '1단 추세 국면' + '깜빡임 방지').

해석 메모 (정의서에 없는 세부를 이렇게 정했다):
- 매일 '희망 국면(desired)'을 구한다. 현재 국면의 이탈 조건이 아니면 현재 국면을 유지하고,
  이탈 조건이면 우선순위(대세 상승 → 대세 하락 → 상승 전환 → 하락 전환 → 횡보)로 다시 고른다.
- 희망 국면이 현재와 다른 날이 confirm_days 연속이면 그날의 희망 국면으로 확정한다.
  (후보가 횡보↔하락 전환처럼 오가도 '현재 국면이 아님'이 3일 이어지면 전환. 후보만 바뀌어 영원히 못 나가는 일을 막는다.)
- 급등·급락일에 희망 국면이 바뀌면 즉시 확정한다.
- 상승 전환 → 대세 상승 승격은 상승 전환 turn_to_strong_min_days 이상 유지 후에만 (하락도 대칭).
- 상승 전환의 '직전 60일 안에 하락 계열 또는 횡보'는 확정 국면 이력으로 본다. 첫 판정일(이력 없음)은 허용.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .config import DEFAULT_RULES, DOWN_STRONG, DOWN_TURN, NA, RANGE, UP_STRONG, UP_TURN, Rules

_DOWNISH = {DOWN_STRONG, DOWN_TURN, RANGE}
_UPISH = {UP_STRONG, UP_TURN, RANGE}


def _run_length(mask: np.ndarray) -> np.ndarray:
    """mask가 연속으로 True인 일수 (당일 포함)."""
    out = np.zeros(len(mask), dtype=int)
    run = 0
    for i, m in enumerate(mask):
        run = run + 1 if m else 0
        out[i] = run
    return out


def conditions(ind: pd.DataFrame, r: Rules = DEFAULT_RULES) -> pd.DataFrame:
    c, ma20, ma60, ma120 = ind["close"], ind["ma20"], ind["ma60"], ind["ma120"]
    s, a = ind["slope60"], ind["adx14"]
    below60 = _run_length((c < ma60).to_numpy())
    above60 = _run_length((c > ma60).to_numpy())
    exit_ma = ind[f"ma{r.turn_exit_ma}"]
    below20 = _run_length((c < exit_ma).to_numpy())
    above20 = _run_length((c > exit_ma).to_numpy())
    k = pd.DataFrame(index=ind.index)
    k["in_us"] = (c > ma60) & (ma60 > ma120) & (s >= r.strong_slope_in) & (a >= r.strong_adx_in)
    if r.strong_ma200:  # MA200 이 아직 없으면(상장 200일 미만) 조건 생략
        have = ind["ma200"].notna()
        k["in_us"] &= ~have | ind["ma200_up"]
    if r.strong_52w_pos:
        hh, ll = ind[f"hh{r.high_low_n}"], ind[f"ll{r.high_low_n}"]
        k["in_us"] &= hh.isna() | (c >= hh * r.strong_52w_pos)
    k["out_us"] = (below60 >= r.strong_below_ma60_days) | (a < r.strong_adx_out) | (s < r.strong_slope_out)
    k["in_ds"] = (c < ma60) & (ma60 < ma120) & (s <= -r.strong_slope_in) & (a >= r.strong_adx_in)
    if r.strong_ma200:
        have = ind["ma200"].notna()
        k["in_ds"] &= ~have | ind["ma200_down"]
    if r.strong_52w_pos:
        ll = ind[f"ll{r.high_low_n}"]
        k["in_ds"] &= ll.isna() | (c <= ll / r.strong_52w_pos)
    k["out_ds"] = (above60 >= r.strong_below_ma60_days) | (a < r.strong_adx_out) | (s > -r.strong_slope_out)
    k["persist_us"] = (c > ma60) & (ma60 > ma120) & (s > 0)
    k["persist_ds"] = (c < ma60) & (ma60 < ma120) & (s < 0)
    if r.strong_ma200:
        k["persist_us"] &= ~ind["ma200"].notna() | ind["ma200_up"]
        k["persist_ds"] &= ~ind["ma200"].notna() | ind["ma200_down"]
    k["in_ut"] = (c > ma60) & (ma20 > ma60) & (s > 0)
    k["out_ut"] = (below20 >= r.turn_below_ma20_days) | (s <= 0)
    k["in_dt"] = (c < ma60) & (ma20 < ma60) & (s < 0)
    k["out_dt"] = (above20 >= r.turn_below_ma20_days) | (s >= 0)
    k["ready"] = (ind["bar_no"] >= r.warmup_bars) & ind[["ma120", "slope60", "adx14", "atr14"]].notna().all(axis=1)
    return k


def classify(ind: pd.DataFrame, shock: pd.Series | None = None, r: Rules = DEFAULT_RULES) -> pd.DataFrame:
    """국면을 판정한다. ind는 indicators.compute() 결과, shock은 급등·급락 여부(bool Series).

    반환: regime, regime_since, candidate, desired
    """
    k = conditions(ind, r)
    n = len(ind)
    dates = ind.index
    ready = k["ready"].to_numpy()
    cols = {name: k[name].to_numpy() for name in k.columns}
    shock_arr = np.zeros(n, bool) if shock is None else shock.reindex(ind.index).fillna(False).to_numpy(bool)

    regime = np.empty(n, dtype=object)
    since = np.empty(n, dtype=object)
    cand = np.empty(n, dtype=object)
    desired_arr = np.empty(n, dtype=object)

    state, state_since, days_in = NA, None, 0
    off_run = 0
    hist: list[str] = []  # 확정 국면 이력 (ready 이후)

    for i in range(n):
        if not ready[i]:
            regime[i], since[i], cand[i], desired_arr[i] = NA, None, None, None
            continue

        recent = set(hist[-r.turn_lookback :])
        first = state == NA

        def pick() -> str:
            if cols["in_us"][i]:
                return UP_STRONG
            if cols["in_ds"][i]:
                return DOWN_STRONG
            if cols["in_ut"][i] and (first or recent & _DOWNISH):
                return UP_TURN
            if cols["in_dt"][i] and (first or recent & _UPISH):
                return DOWN_TURN
            return RANGE

        if state == UP_STRONG and not cols["out_us"][i]:
            desired = state
        elif state == DOWN_STRONG and not cols["out_ds"][i]:
            desired = state
        elif state == UP_TURN and not cols["out_ut"][i]:
            promote = cols["in_us"][i] and days_in >= r.turn_to_strong_min_days
            promote |= bool(r.persist_promote_days) and days_in >= (r.persist_promote_days or 0) and cols["persist_us"][i]
            desired = UP_STRONG if promote else state
        elif state == DOWN_TURN and not cols["out_dt"][i]:
            promote = cols["in_ds"][i] and days_in >= r.turn_to_strong_min_days
            promote |= bool(r.persist_promote_days) and days_in >= (r.persist_promote_days or 0) and cols["persist_ds"][i]
            desired = DOWN_STRONG if promote else state
        else:
            desired = pick()

        if first:
            state, state_since, days_in, off_run = desired, dates[i], 0, 0
        elif desired == state:
            off_run = 0
        else:
            off_run += 1
            held = days_in >= r.min_hold_days
            if (off_run >= r.confirm_days and held) or (r.shock_immediate and shock_arr[i]):
                state, state_since, days_in, off_run = desired, dates[i], 0, 0

        days_in += 1
        hist.append(state)
        regime[i] = state
        since[i] = state_since
        cand[i] = desired if desired != state else None
        desired_arr[i] = desired

    return pd.DataFrame(
        {"regime": regime, "regime_since": since, "candidate": cand, "desired": desired_arr}, index=ind.index
    )
