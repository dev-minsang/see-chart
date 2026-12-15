"""ATR 기반 지그재그 피벗(스윙 고점·저점) 추출.

정의서 v0.1: 좌우 5일보다 높은 고가 또는 낮은 저가 중, 직전 반대 스윙과 1.5 ATR 이상 차이 나는 점.

미래 참조 방지: 좌우 5일 조건 때문에 피벗은 5거래일 뒤에야 알 수 있다.
각 피벗에 confirm_idx(= idx + 5)를 붙이고, 패턴은 confirm_idx 이후에만 그 피벗을 쓴다.
교대(고-저-고) 정리도 확정 시점 순서로 진행하므로, 어느 날 t 기준 결과는 t까지의 데이터만으로 같다.
"""
from __future__ import annotations

from dataclasses import dataclass, asdict

import numpy as np
import pandas as pd

WINDOW = 5
MIN_SWING_ATR = 1.5


@dataclass
class Pivot:
    idx: int          # 피벗 봉 위치
    kind: str         # 'H' 또는 'L'
    price: float      # 고점은 고가, 저점은 저가
    atr: float        # 피벗 봉의 ATR
    confirm_idx: int  # 이 피벗을 처음 알 수 있는 봉 위치

    def to_dict(self, dates) -> dict:
        d = asdict(self)
        d["date"] = str(pd.Timestamp(dates[self.idx]).date())
        return d


def _raw_extrema(high: np.ndarray, low: np.ndarray, w: int):
    n = len(high)
    out = []
    for i in range(w, n - w):
        hwin = high[i - w : i + w + 1]
        lwin = low[i - w : i + w + 1]
        # 좌우보다 '높은'(동률은 왼쪽 우선): 왼쪽은 엄격히 큼, 오른쪽은 크거나 같음
        if high[i] > hwin[:w].max() and high[i] >= hwin[w + 1 :].max():
            out.append((i, "H", float(high[i])))
        if low[i] < lwin[:w].min() and low[i] <= lwin[w + 1 :].min():
            out.append((i, "L", float(low[i])))
    return out


def iter_pivot_states(df: pd.DataFrame, window: int = WINDOW, min_swing_atr: float = MIN_SWING_ATR):
    """피벗 목록이 바뀔 때마다 (확정 봉 위치, 그 시점의 피벗 목록 사본)을 낸다.

    패턴 탐지는 이 스트림 위에서 돌기 때문에 나중에 교체된 피벗을 미리 알지 못한다.
    df: add_indicators()를 거친 DataFrame(atr 컬럼 필요).
    """
    high = df["high"].to_numpy(float)
    low = df["low"].to_numpy(float)
    atr = df["atr"].to_numpy(float)
    raw = _raw_extrema(high, low, window)
    piv: list[Pivot] = []
    for i, kind, price in raw:
        a = atr[i]
        if np.isnan(a) or a <= 0:
            continue
        p = Pivot(i, kind, price, float(a), i + window)
        changed = False
        if not piv:
            piv.append(p)
            changed = True
        elif piv[-1].kind == kind:
            # 같은 방향이 이어지면 더 극단인 쪽으로 교체
            last = piv[-1]
            if (kind == "H" and price > last.price) or (kind == "L" and price < last.price):
                piv[-1] = p
                changed = True
        elif abs(price - piv[-1].price) >= min_swing_atr * a:
            # 반대 방향: 직전 반대 스윙과 1.5 ATR 이상 차이 나야 새 스윙 (작으면 노이즈로 무시)
            piv.append(p)
            changed = True
        if changed:
            yield p.confirm_idx, list(piv)


def find_pivots(df: pd.DataFrame, window: int = WINDOW, min_swing_atr: float = MIN_SWING_ATR) -> list[Pivot]:
    """마지막 시점의 피벗 목록(차트 표시용)."""
    last: list[Pivot] = []
    for _, state in iter_pivot_states(df, window, min_swing_atr):
        last = state
    return last


def pivots_known_at(pivots: list[Pivot], t: int) -> list[Pivot]:
    """봉 t 시점에 확정돼 있던 피벗만."""
    return [p for p in pivots if p.confirm_idx <= t]
