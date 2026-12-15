"""판정 규칙 임계값. 분류 정의서 v0.1의 출발값을 그대로 옮겼다.

임계값을 바꾸면 RULE_VER를 올려 MariaDB에 쌓인 과거 결과와 구분한다.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, replace

RULE_VER = "v0.1"

# 국면 코드 (daily_regime.regime ENUM과 동일)
UP_STRONG = "UP_STRONG"
UP_TURN = "UP_TURN"
RANGE = "RANGE"
DOWN_TURN = "DOWN_TURN"
DOWN_STRONG = "DOWN_STRONG"
NA = "NA"

REGIMES = [UP_STRONG, UP_TURN, RANGE, DOWN_TURN, DOWN_STRONG]
REGIME_KO = {
    UP_STRONG: "대세 상승",
    UP_TURN: "상승 전환",
    RANGE: "횡보",
    DOWN_TURN: "하락 전환",
    DOWN_STRONG: "대세 하락",
    NA: "데이터 부족",
}

# 이벤트 태그 코드 (daily_tag.tag)
TAGS = ["SURGE", "PLUNGE", "VOL_SPIKE", "HIGH_52W", "LOW_52W", "BOX_BREAK", "PULLBACK", "REBOUND"]
TAG_KO = {
    "SURGE": "급등",
    "PLUNGE": "급락",
    "VOL_SPIKE": "거래량 폭증",
    "HIGH_52W": "52주 신고가",
    "LOW_52W": "52주 신저가",
    "BOX_BREAK": "박스권 돌파",
    "PULLBACK": "눌림목",
    "REBOUND": "기술적 반등",
}


@dataclass(frozen=True)
class Rules:
    # 지표
    atr_n: int = 14
    adx_n: int = 14
    slope_lookback: int = 20
    vol_avg_n: int = 20
    warmup_bars: int = 120  # 상장 후 이 거래일 전에는 NA

    # 대세 상승/하락 (진입·이탈, 히스테리시스)
    strong_slope_in: float = 1.0
    strong_slope_out: float = 0.3
    strong_adx_in: float = 25.0
    strong_adx_out: float = 20.0
    strong_below_ma60_days: int = 3  # 종가 < MA60 이 N일 연속이면 이탈

    # 상승/하락 전환
    turn_lookback: int = 60  # 직전 N일 안에 반대 계열 또는 횡보 국면이 있었어야 진입
    turn_below_ma20_days: int = 3
    turn_to_strong_min_days: int = 20  # 전환 → 대세 승격 최소 유지일

    # 깜빡임 방지
    confirm_days: int = 3
    shock_immediate: bool = True  # 급등·급락일엔 즉시 전환

    # 이벤트
    shock_atr: float = 2.5
    shock_pct: float = 5.0
    vol_spike_ratio: float = 5.0
    vol_spike_min_value: float = 1e9  # 거래대금 10억 원
    high_low_n: int = 250
    box_n: int = 60
    box_vol_ratio: float = 2.0
    pullback_lookback: int = 10
    pullback_drop_atr: float = 1.5
    pullback_ma20_band_atr: float = 0.5
    pullback_vol_ratio: float = 0.8
    rebound_lookback: int = 20
    rebound_rise_atr: float = 2.0

    def with_(self, **kw) -> "Rules":
        return replace(self, **kw)

    def to_dict(self) -> dict:
        return asdict(self)


DEFAULT_RULES = Rules()
