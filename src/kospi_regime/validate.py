"""검증: 국면 분포, 전환 빈도(깜빡임), 태그 빈도, 임계값 민감도, 50종목 차트."""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from . import pipeline
from .config import NA, REGIME_KO, REGIMES, TAG_KO, TAGS, Rules

REGIME_COLOR = {
    "UP_STRONG": "#d62728",
    "UP_TURN": "#ff9896",
    "RANGE": "#c7c7c7",
    "DOWN_TURN": "#9ecae1",
    "DOWN_STRONG": "#1f5fbf",
}


# ---------- 통계 ----------
def regime_share(res: pd.DataFrame) -> pd.DataFrame:
    """날짜별 국면 비율 (NA·거래정지 제외)."""
    x = res[(res["regime"] != NA) & (~res["halted"])]
    return pd.crosstab(x["trade_date"], x["regime"], normalize="index").reindex(columns=REGIMES, fill_value=0.0)


def spells(res: pd.DataFrame) -> pd.DataFrame:
    """종목별 국면 구간(spell) 목록."""
    x = res[res["regime"] != NA][["ticker", "trade_date", "regime"]].sort_values(["ticker", "trade_date"])
    new = (x["regime"] != x.groupby("ticker")["regime"].shift()) | (x["ticker"] != x["ticker"].shift())
    x = x.assign(spell=new.cumsum())
    g = x.groupby("spell").agg(ticker=("ticker", "first"), regime=("regime", "first"),
                               start=("trade_date", "min"), end=("trade_date", "max"), days=("trade_date", "size"))
    g["prev"] = g.groupby("ticker")["regime"].shift()
    g["next"] = g.groupby("ticker")["regime"].shift(-1)
    return g.reset_index(drop=True)


def transitions_per_year(res: pd.DataFrame) -> pd.Series:
    sp = spells(res)
    n_trans = sp.groupby("ticker").size() - 1
    days = res[res["regime"] != NA].groupby("ticker").size()
    return (n_trans / (days / 250)).dropna()


def event_quality(res: pd.DataFrame, box_n: int = 60, horizon_box: int = 10, horizon_pb: int = 20) -> dict:
    """v0.2 후보 비교용: 가짜 돌파 비율, 눌림목 뒤 하락 전환 비율."""
    x = res.sort_values(["ticker", "trade_date"])
    g = x.groupby("ticker")
    # 돌파일 기준선(직전 box_n일 최고가) 아래로 horizon_box 안에 종가가 내려오면 가짜 돌파
    fut_min_close = g["close"].transform(lambda s: s[::-1].rolling(horizon_box, min_periods=1).min()[::-1].shift(-1))
    bb = x[x["BOX_BREAK"]]
    box_fail = float((fut_min_close.loc[bb.index] < bb[f"hh{box_n}"]).mean()) if len(bb) else float("nan")
    x = x.assign(_down=x["regime"].isin(["DOWN_TURN", "DOWN_STRONG"]).astype(float))
    fut_down = x.groupby("ticker")["_down"].transform(
        lambda s: s[::-1].rolling(horizon_pb, min_periods=1).max()[::-1].shift(-1))
    pb = x[x["PULLBACK"]]
    pb_fail = float((fut_down.loc[pb.index] > 0).mean()) if len(pb) else float("nan")
    return {"box_n": len(bb), "box_fail": box_fail, "pb_n": len(pb), "pb_fail": pb_fail}


def summary(res: pd.DataFrame) -> dict:
    sh = regime_share(res)
    sp = spells(res)
    tpy = transitions_per_year(res)
    live = res[(res["regime"] != NA) & (~res["halted"])]
    tag_daily = live.groupby("trade_date")[TAGS].mean()
    # 깜빡임: 10일 이하 구간이 앞뒤 같은 국면 사이에 끼인 경우 (A→B→A)
    flick = sp[(sp["days"] <= 10) & (sp["prev"] == sp["next"]) & sp["prev"].notna()]
    return {
        "share_mean": sh.mean(),
        "share_min": sh.min(),
        "share_max": sh.max(),
        "share_by_year": sh.groupby(sh.index.year).mean(),
        "trans_per_year_median": float(tpy.median()),
        "trans_per_year_q": tpy.quantile([0.1, 0.25, 0.5, 0.75, 0.9]),
        "spell_days_median": sp[sp["next"].notna()].groupby("regime")["days"].median().reindex(REGIMES),
        "short_spell_ratio": float((sp.loc[sp["next"].notna(), "days"] <= 5).mean()),
        "flicker_ratio": float(len(flick) / max(1, sp["next"].notna().sum())),
        "transition_matrix": pd.crosstab(sp["prev"], sp["regime"]).reindex(index=REGIMES, columns=REGIMES, fill_value=0),
        "tag_daily_mean_pct": tag_daily.mean() * 100,
        "tag_daily_p95_pct": tag_daily.quantile(0.95) * 100,
        "n_tickers": res["ticker"].nunique(),
        "period": (res["trade_date"].min(), res["trade_date"].max()),
    }


def checks(s: dict) -> pd.DataFrame:
    """정의서 '검증 방법' 표의 통과 기준 판정."""
    sm = s["share_mean"]
    rows = [
        ("국면 분포: 횡보가 가장 많음", sm.idxmax() == "RANGE", f"최다 국면 {REGIME_KO[sm.idxmax()]} {sm.max():.1%}"),
        ("국면 분포: 모든 국면 평균 5%~60%", bool(((sm >= 0.05) & (sm <= 0.60)).all()),
         ", ".join(f"{REGIME_KO[k]} {v:.1%}" for k, v in sm.items())),
        ("전환 빈도: 종목당 연간 중앙값 4~10회", 4 <= s["trans_per_year_median"] <= 10, f"{s['trans_per_year_median']:.1f}회"),
        ("태그 빈도: 급등 1~3% 안팎", 0.5 <= s["tag_daily_mean_pct"]["SURGE"] <= 3, f"{s['tag_daily_mean_pct']['SURGE']:.2f}%"),
        ("태그 빈도: 급락 1~3% 안팎", 0.5 <= s["tag_daily_mean_pct"]["PLUNGE"] <= 3, f"{s['tag_daily_mean_pct']['PLUNGE']:.2f}%"),
    ]
    return pd.DataFrame(rows, columns=["기준", "통과", "값"])


def sweep(prices: dict[str, pd.DataFrame], base: Rules, variants: dict[str, dict], start: str) -> pd.DataFrame:
    """임계값 하나씩 바꿔 분포·전환 빈도를 비교한다."""
    rows = []
    for name, kw in {f"기준({base.rule_ver})": {}, **variants}.items():
        res = pipeline.run_many(prices, base.with_(**kw), start=start)
        s = summary(res)
        q = event_quality(res)
        row = {"변형": name, "전환/년 중앙값": round(s["trans_per_year_median"], 2),
               "가짜 돌파 비율": round(q["box_fail"], 3), "돌파 건수": q["box_n"],
               "눌림목 뒤 20일 내 하락 전환": round(q["pb_fail"], 3), "눌림목 건수": q["pb_n"],
               "갭 하루 %": round(float(s["tag_daily_mean_pct"][["GAP_UP", "GAP_DOWN"]].sum()), 2),
               "5일 이하 구간 비율": round(s["short_spell_ratio"], 3), "A→B→A 깜빡임 비율": round(s["flicker_ratio"], 3)}
        row.update({REGIME_KO[k]: round(v, 3) for k, v in s["share_mean"].items()})
        rows.append(row)
    return pd.DataFrame(rows)


# ---------- 차트 ----------
def pick_sample(universe: pd.DataFrame, n: int = 50, top: int = 30, seed: int = 7) -> pd.DataFrame:
    """시가총액 상위 top + 나머지에서 시총 구간별로 고르게 n-top개."""
    u = universe.sort_values("marcap", ascending=False).reset_index(drop=True)
    head = u.head(top)
    rest = u.iloc[top:]
    k = n - top
    buckets = np.array_split(rest.index.to_numpy(), k)
    rng = np.random.default_rng(seed)
    pick = [rng.choice(b) for b in buckets if len(b)]
    return pd.concat([head, u.loc[pick]]).reset_index(drop=True)


def _setup_font():
    import matplotlib
    from matplotlib import font_manager

    for f in ("NanumGothic", "Noto Sans CJK KR", "Malgun Gothic", "AppleGothic"):
        if any(f == x.name for x in font_manager.fontManager.ttflist):
            matplotlib.rcParams["font.family"] = f
            break
    matplotlib.rcParams["axes.unicode_minus"] = False


def _shade(ax, r: pd.DataFrame):
    reg = r["regime"]
    blk = (reg != reg.shift()).cumsum()
    for _, g in r.groupby(blk):
        rg = g["regime"].iloc[0]
        if rg in REGIME_COLOR:
            ax.axvspan(g.index[0], g.index[-1] + pd.Timedelta(days=1), color=REGIME_COLOR[rg], alpha=0.28, lw=0)


TAG_MARK = {
    "SURGE": ("^", "#d62728"), "PLUNGE": ("v", "#1f5fbf"), "VOL_SPIKE": ("*", "#9467bd"),
    "HIGH_52W": ("P", "#e377c2"), "LOW_52W": ("X", "#17becf"), "BOX_BREAK": ("D", "#ff7f0e"),
    "PULLBACK": ("o", "#2ca02c"), "REBOUND": ("s", "#8c564b"),
    "GAP_UP": (">", "#bcbd22"), "GAP_DOWN": ("<", "#7f7f7f"),
}


def plot_ticker(r: pd.DataFrame, title: str, path: Path, zoom_days: int = 500):
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import Patch

    _setup_font()
    r = r[r["regime"] != NA]
    if r.empty:
        return
    z = r.iloc[-zoom_days:]
    fig, axes = plt.subplots(3, 1, figsize=(15, 11), gridspec_kw={"height_ratios": [2.2, 3, 1.1]})
    ax0, ax1, ax2 = axes

    _shade(ax0, r)
    ax0.plot(r.index, r["close"], color="black", lw=0.8)
    ax0.set_yscale("log")
    ax0.set_title(f"{title} — 전체 기간 국면 (로그 축)", loc="left", fontsize=12)

    _shade(ax1, z)
    ax1.plot(z.index, z["close"], color="black", lw=1.0, label="종가")
    ax1.plot(z.index, z["ma20"], color="#ff7f0e", lw=0.8, label="MA20")
    ax1.plot(z.index, z["ma60"], color="#2ca02c", lw=0.8, label="MA60")
    ax1.plot(z.index, z["ma120"], color="#7f7f7f", lw=0.8, ls="--", label="MA120")
    span = (z["high"].max() - z["low"].min()) * 0.03
    for i, t in enumerate(TAGS):
        on = z[z[t]]
        if on.empty:
            continue
        m, c = TAG_MARK.get(t, (".", "#333333"))
        y = on["low"] - span * (1 + i % 3) if t in ("PLUNGE", "LOW_52W", "REBOUND", "PULLBACK") else on["high"] + span * (1 + i % 3)
        ax1.scatter(on.index, y, marker=m, color=c, s=28, label=TAG_KO[t], zorder=5)
    ax1.set_title(f"최근 {len(z)}거래일 국면·태그", loc="left", fontsize=11)
    h, l = ax1.get_legend_handles_labels()
    h += [Patch(color=REGIME_COLOR[k], alpha=0.4) for k in REGIMES]
    l += [REGIME_KO[k] for k in REGIMES]
    ax1.legend(h, l, loc="upper left", fontsize=8, ncol=4, framealpha=0.85)

    ax2.plot(z.index, z["adx14"], color="#9467bd", lw=0.9, label="ADX14")
    ax2.axhline(25, color="#9467bd", lw=0.5, ls=":")
    ax2.axhline(20, color="#9467bd", lw=0.5, ls=":")
    ax2b = ax2.twinx()
    ax2b.plot(z.index, z["slope60"], color="#8c564b", lw=0.9, label="기울기60")
    for v in (1.0, 0.3, 0, -0.3, -1.0):
        ax2b.axhline(v, color="#8c564b", lw=0.4, ls=":")
    ax2.set_ylabel("ADX")
    ax2b.set_ylabel("기울기60 (ATR)")
    ax2.legend(loc="upper left", fontsize=8)
    ax2b.legend(loc="upper right", fontsize=8)
    fig.tight_layout()
    fig.savefig(path, dpi=90)
    plt.close(fig)


def plot_share(sh: pd.DataFrame, path: Path):
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    _setup_font()
    w = sh.rolling(5).mean().dropna()
    fig, ax = plt.subplots(figsize=(15, 4.5))
    ax.stackplot(w.index, *[w[k] for k in REGIMES], colors=[REGIME_COLOR[k] for k in REGIMES],
                 labels=[REGIME_KO[k] for k in REGIMES], alpha=0.85)
    ax.set_ylim(0, 1)
    ax.set_title("날짜별 국면 비율 (코스피 보통주, 5일 평균)", loc="left")
    ax.legend(loc="upper left", ncol=5, fontsize=9)
    fig.tight_layout()
    fig.savefig(path, dpi=90)
    plt.close(fig)
