"""종목 하나 / 여러 종목에 판정을 돌리는 진입점. Airflow 태스크에서 그대로 부른다."""
from __future__ import annotations

import pandas as pd

from . import indicators, regime, tags
from .config import DEFAULT_RULES, NA, RULE_VER, TAGS, Rules


def run_one(prices: pd.DataFrame, rules: Rules = DEFAULT_RULES) -> pd.DataFrame:
    """일봉 → 지표 + 국면 + 태그(bool 컬럼) 를 날짜 단위로 반환.

    거래정지일(거래량 0)은 계산에서 빼고, 직전 판정을 유지한다(halted=True, 태그 없음).
    """
    px = prices.sort_index()
    px = px[~px.index.duplicated(keep="last")]
    halted = (px["volume"].fillna(0) <= 0) | px["close"].isna()
    live = px[~halted]
    if live.empty:
        return pd.DataFrame()

    ind = indicators.compute(live, rules)
    sh = tags.shock_tags(ind, rules)
    rg = regime.classify(ind, sh["SURGE"] | sh["PLUNGE"], rules)
    ot = tags.other_tags(ind, rg["regime"], rules)
    res = pd.concat([ind, rg, sh, ot], axis=1)

    res = res.reindex(px.index)
    res["halted"] = halted
    hold = ["regime", "regime_since", "ma20", "ma60", "ma120", "atr14", "adx14", "slope60"]
    res[hold] = res[hold].ffill()
    res["regime"] = res["regime"].fillna(NA)
    # 현재 국면 직전의 국면 (해설 입력용). 국면이 바뀐 날 = regime_changed
    changed = res["regime"] != res["regime"].shift()
    res["regime_changed"] = changed & res["regime"].shift().notna()
    res["prev_regime"] = res["regime"].shift().where(changed).ffill()
    res[TAGS] = res[TAGS].astype("boolean").fillna(False).astype(bool)
    for c in ["open", "high", "low", "close", "volume"]:
        res[c] = px[c]
    res["rule_ver"] = RULE_VER
    return res


def run_many(prices: dict[str, pd.DataFrame], rules: Rules = DEFAULT_RULES, start: str | None = None) -> pd.DataFrame:
    frames = []
    for t, df in prices.items():
        r = run_one(df, rules)
        if r.empty:
            continue
        if start:
            r = r[r.index >= start]
        r = r.assign(ticker=t)
        r.index.name = "trade_date"
        frames.append(r.reset_index())
    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()


def to_tag_rows(res: pd.DataFrame) -> pd.DataFrame:
    """daily_tag 테이블 모양(trade_date, ticker, tag, evidence)으로 펼친다."""
    ev_cols = ["close", "change_pct", "atr14", "vol_ratio", "ma20", "ma60"]
    long = res.melt(id_vars=["trade_date", "ticker"] + ev_cols, value_vars=TAGS, var_name="tag", value_name="on")
    long = long[long["on"]].drop(columns="on")
    long["evidence"] = long[ev_cols].round(4).to_dict(orient="records")
    return long[["trade_date", "ticker", "tag", "evidence"]]
