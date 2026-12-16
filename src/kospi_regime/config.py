"""판정 규칙 임계값. 분류 정의서 v0.1의 출발값을 그대로 옮겼다.

임계값을 바꾸면 RULE_VER를 올려 MariaDB에 쌓인 과거 결과와 구분한다.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, replace

RULE_VER = "v0.2"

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
TAGS = ["SURGE", "PLUNGE", "VOL_SPIKE", "HIGH_52W", "LOW_52W", "BOX_BREAK", "PULLBACK", "REBOUND", "GAP_UP", "GAP_DOWN"]
TAG_KO = {
    "SURGE": "급등",
    "PLUNGE": "급락",
    "VOL_SPIKE": "거래량 폭증",
    "HIGH_52W": "52주 신고가",
    "LOW_52W": "52주 신저가",
    "BOX_BREAK": "박스권 돌파",
    "PULLBACK": "눌림목",
    "REBOUND": "기술적 반등",
    "GAP_UP": "상승 갭",
    "GAP_DOWN": "하락 갭",
}


@dataclass(frozen=True)
class Rules:
    rule_ver: str = RULE_VER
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
    turn_exit_ma: int = 20  # 전환 국면 이탈 기준선 (20 또는 60)
    turn_to_strong_min_days: int = 20  # 전환 → 대세 승격 최소 유지일
    persist_promote_days: int | None = None  # 전환이 이만큼 이어지고 이평 배열이 유지되면 ADX 없이 대세로 승격 (v0.2 후보)

    # 깜빡임 방지
    confirm_days: int = 3
    shock_immediate: bool = True  # 급등·급락일엔 즉시 전환

    # 이벤트
    shock_atr: float = 2.5
    shock_pct: float = 5.0
    shock_pct_any: float | None = None  # 이 % 이상이면 ATR과 무관하게 급등·급락 (v0.2 후보)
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

    # ---- v0.2 후보 (해외 문헌 대조 문서). 기본값 = 꺼짐(v0.1과 동일) ----
    strong_ma200: bool = False            # 대세 진입에 MA200 방향(20일 전 대비) 조건 (Weinstein·Minervini)
    strong_52w_pos: float | None = None   # 대세 상승: 종가 >= 52주 고가 × 값, 대세 하락: 종가 <= 52주 저가 ÷ 값 (Minervini)
    min_hold_days: int = 0                # 확정 국면 최소 유지일, 급등·급락일 예외 (Pagan·Sossounov)
    box_break_atr: float = 0.0            # 박스권 돌파 관통 폭 (Edwards & Magee, Murphy)
    pullback_adx_min: float | None = None # 눌림목 ADX 하한 (Raschke)
    pullback_max_depth_atr: float | None = None  # 눌림목 조정 깊이 상한
    gap_atr: float | None = None          # 갭 태그: 시가가 전일 고가·저가에서 이 ATR 이상 떨어지고 당일 미충전 (Murphy)

    def with_(self, **kw) -> "Rules":
        return replace(self, **kw)

    def to_dict(self) -> dict:
        return asdict(self)


V01_RULES = Rules(rule_ver="v0.1")

V02_RULES = Rules(
    rule_ver="v0.2",
    # 실데이터 검증(2026-12-16)에서 찾은 깜빡임 원인 보정
    strong_adx_out=0.0,   # 대세 이탈에서 ADX 조건 제거: 추세 중 쉬어갈 때 ADX가 20 아래로 내려가 대세↔전환이 오감
    turn_exit_ma=60,      # 전환 이탈을 MA20 → MA60: 전환→횡보의 97%가 MA20 아래 3일 때문
    shock_pct_any=10.0,   # ±10% 이상은 ATR과 무관하게 급등·급락 (−10% 일의 72%가 v0.1에서 누락)
    strong_ma200=True,
    strong_52w_pos=0.75,
    min_hold_days=10,
    box_break_atr=0.25,
    pullback_adx_min=25.0,
    pullback_max_depth_atr=4.0,
    gap_atr=0.5,
    persist_promote_days=60,  # 완만하지만 오래 가는 추세가 1년 넘게 "전환"으로 남는 문제 보정
)

DEFAULT_RULES = V02_RULES
V02_CANDIDATE = V02_RULES  # 이전 이름 호환
