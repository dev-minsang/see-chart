"""코스피 국면 분류 검증 실행.

    python scripts/run_validation.py --cache data/prices --out out/validation
    python scripts/run_validation.py --synthetic 60 --out out/synthetic   # 네트워크 없이 동작 확인
"""
from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from kospi_regime import collect, pipeline, validate  # noqa: E402
from kospi_regime.config import DEFAULT_RULES, REGIME_KO, RULE_VER, TAG_KO, V02_CANDIDATE  # noqa: E402

SWEEP = {
    "대세 ADX 진입 20/이탈 15": dict(strong_adx_in=20, strong_adx_out=15),
    "대세 ADX 진입 30/이탈 25": dict(strong_adx_in=30, strong_adx_out=25),
    "대세 기울기 진입 0.7": dict(strong_slope_in=0.7),
    "대세 기울기 진입 1.5": dict(strong_slope_in=1.5),
    "확인일 2일": dict(confirm_days=2),
    "확인일 5일": dict(confirm_days=5),
    "급변 즉시전환 끔": dict(shock_immediate=False),
    # v0.2 후보 (해외 문헌 대조 문서) — 하나씩, 그리고 전체
    "v0.2 #1 대세에 MA200 방향": dict(strong_ma200=True),
    "v0.2 #2 대세에 52주 위치 75%": dict(strong_52w_pos=0.75),
    "v0.2 #3 최소 유지 5일": dict(min_hold_days=5),
    "v0.2 #3 최소 유지 10일": dict(min_hold_days=10),
    "v0.2 #3 최소 유지 20일": dict(min_hold_days=20),
    "v0.2 #4 돌파 관통 0.25 ATR": dict(box_break_atr=0.25),
    "v0.2 #5 눌림목 ADX≥25·깊이≤4 ATR": dict(pullback_adx_min=25.0, pullback_max_depth_atr=4.0),
    "v0.2 #6 갭 0.5 ATR": dict(gap_atr=0.5),
    "v0.2 후보 전체": {k: v for k, v in V02_CANDIDATE.to_dict().items() if k != "rule_ver"},
}


def synthetic(n: int) -> tuple[dict, pd.DataFrame]:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
    import numpy as np
    from regime_synth import make

    rng = np.random.default_rng(1)
    prices, rows = {}, []
    for i in range(n):
        segs = [(int(rng.integers(80, 300)), float(rng.normal(0, 0.002))) for _ in range(14)]
        t = f"{i:05d}0"
        prices[t] = make(seed=i, n=2600, drifts=segs)
        rows.append((t, f"합성{i:02d}", float(rng.lognormal(27, 1))))
    return prices, pd.DataFrame(rows, columns=["ticker", "name", "marcap"])


def from_db() -> tuple[dict, pd.DataFrame, str]:
    from kchart.db import connect

    conn = connect()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT MAX(trade_date) d FROM daily_price")
            last = cur.fetchone()["d"]
            cur.execute("SELECT ticker, name, marcap FROM stock_master"
                        " WHERE sec_type='COMMON' AND exclude_reason IS NULL AND is_active=1")
            uni = pd.DataFrame(cur.fetchall(), columns=["ticker", "name", "marcap"])
            cur.execute("SELECT ticker FROM daily_price WHERE trade_date=%s AND is_halted=1", (last,))
            halted = {r["ticker"] for r in cur.fetchall()}
            cur.execute("SELECT ticker, trade_date, open, high, low, close, volume, value, is_halted FROM daily_price"
                        " ORDER BY ticker, trade_date")
            px = pd.DataFrame(cur.fetchall())
    finally:
        conn.close()
    uni = uni[~uni["ticker"].isin(halted)]
    uni["marcap"] = pd.to_numeric(uni["marcap"]).fillna(0)
    px["trade_date"] = pd.to_datetime(px["trade_date"])
    num = ["open", "high", "low", "close", "volume", "value"]
    px[num] = px[num].astype(float)
    px.loc[px["is_halted"] == 1, "volume"] = 0
    prices = {t: g.set_index("trade_date")[num] for t, g in px.groupby("ticker") if t in set(uni["ticker"])}
    return prices, uni, str(last)


def html_table(df: pd.DataFrame, fmt: str = "{:.1%}") -> str:
    return df.to_html(float_format=lambda v: fmt.format(v), border=0, classes="t")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache", default="data/prices")
    ap.add_argument("--out", default="out/validation")
    ap.add_argument("--years", type=int, default=10)
    ap.add_argument("--start", default=None, help="통계 집계 시작일 (기본: 오늘-years)")
    ap.add_argument("--no-fetch", action="store_true")
    ap.add_argument("--no-sweep", action="store_true")
    ap.add_argument("--synthetic", type=int, default=0)
    ap.add_argument("--from-db", action="store_true",
                    help="daily_price(수정주가)와 stock_master 에서 읽는다 (MARIADB_* 환경변수). 수집처와 무관")
    a = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    out = Path(a.out)
    (out / "charts").mkdir(parents=True, exist_ok=True)

    if a.synthetic:
        prices, uni = synthetic(a.synthetic)
        asof = "synthetic"
    elif a.from_db:
        prices, uni, asof = from_db()
        logging.info("DB에서 %d종목 읽음 (마지막 거래일 %s)", len(prices), asof)
    else:
        uni, asof = collect.fetch_universe()
        uni = uni[~uni["halted"]]
        logging.info("universe %d tickers (listing %s)", len(uni), asof)
        prices = collect.load_cached(a.cache) if a.no_fetch else collect.fetch_prices(uni["ticker"].tolist(), a.cache, a.years)
        prices = {t: p for t, p in prices.items() if t in set(uni["ticker"])}
    uni.to_csv(out / "universe.csv", index=False)

    start = a.start or (pd.Timestamp.today() - pd.DateOffset(years=a.years)).strftime("%Y-%m-%d")
    logging.info("classify %d tickers", len(prices))
    res = pipeline.run_many(prices, DEFAULT_RULES, start=start)
    res.to_parquet(out / "results.parquet") if _has_parquet() else res.to_csv(out / "results.csv.gz", index=False)

    s = validate.summary(res)
    chk = validate.checks(s)
    sh = validate.regime_share(res)
    validate.plot_share(sh, out / "regime_share.png")

    sample = validate.pick_sample(uni[uni["ticker"].isin(prices)], 50)
    names = dict(zip(uni["ticker"], uni["name"]))
    by_t = {t: g.set_index("trade_date") for t, g in res[res["ticker"].isin(sample["ticker"])].groupby("ticker")}
    sheet = []
    for _, row in sample.iterrows():
        t = row["ticker"]
        if t not in by_t:
            continue
        validate.plot_ticker(by_t[t], f"{names.get(t, t)} ({t})", out / "charts" / f"{t}.png")
        g = by_t[t]
        sheet.append({"ticker": t, "name": names.get(t, t), "현재 국면": REGIME_KO[g["regime"].iloc[-1]],
                      "국면 시작일": g["regime_since"].iloc[-1], "전환 횟수": int((g["regime"] != g["regime"].shift()).sum() - 1),
                      "납득(O/X)": "", "어긋난 구간·메모": ""})
    pd.DataFrame(sheet).to_csv(out / "eye_check_50.csv", index=False, encoding="utf-8-sig")

    sw = None if a.no_sweep else validate.sweep(prices, DEFAULT_RULES, SWEEP, start)
    if sw is not None:
        sw.to_csv(out / "sweep.csv", index=False, encoding="utf-8-sig")

    # ---------- HTML 리포트 ----------
    ko = lambda d: d.rename(index=REGIME_KO, columns=REGIME_KO)  # noqa: E731
    share_tbl = pd.DataFrame({"평균": s["share_mean"], "최소": s["share_min"], "최대": s["share_max"]}).T
    tag_tbl = pd.DataFrame({"하루 평균 %": s["tag_daily_mean_pct"], "하루 p95 %": s["tag_daily_p95_pct"]}).T.rename(columns=TAG_KO)
    parts = [
        f"<h1>코스피 국면 분류 검증 ({RULE_VER})</h1>",
        f"<p>종목 {s['n_tickers']}개 · 기간 {s['period'][0]:%Y-%m-%d} ~ {s['period'][1]:%Y-%m-%d} · 목록 기준일 {asof}</p>",
        "<h2>통과 기준</h2>", chk.to_html(index=False, border=0, classes="t"),
        "<h2>국면 분포</h2>", html_table(ko(share_tbl)), '<img src="regime_share.png">',
        "<h3>연도별 평균</h3>", html_table(ko(s["share_by_year"])),
        "<h2>전환 빈도·깜빡임</h2>",
        f"<p>종목당 연간 전환 중앙값 <b>{s['trans_per_year_median']:.1f}회</b> · 5일 이하로 끝난 구간 {s['short_spell_ratio']:.1%} · "
        f"A→B→A(10일 이하) 깜빡임 {s['flicker_ratio']:.1%}</p>",
        html_table(s["trans_per_year_q"].to_frame("전환/년").T, "{:.1f}"),
        "<h3>국면별 구간 길이 중앙값(거래일)</h3>", html_table(ko(s["spell_days_median"].to_frame("일").T), "{:.0f}"),
        "<h3>전환 행렬 (행: 이전 → 열: 이후)</h3>", html_table(ko(s["transition_matrix"]), "{:.0f}"),
        "<h2>태그 빈도 (그날 판정 종목 중 %)</h2>", html_table(tag_tbl, "{:.2f}"),
    ]
    if sw is not None:
        parts += ["<h2>임계값 민감도</h2>", sw.to_html(index=False, border=0, classes="t")]
    parts += ["<h2>대표 50종목</h2>", "<p>eye_check_50.csv 에 납득 여부를 적어 주세요.</p>"]
    parts += [f'<h3>{r["name"]} ({r["ticker"]}) — 현재 {r["현재 국면"]}</h3><img src="charts/{r["ticker"]}.png">' for r in sheet]
    css = "<style>body{font-family:sans-serif;max-width:1400px;margin:auto}img{max-width:100%}.t td,.t th{padding:3px 8px;text-align:right}</style>"
    (out / "report.html").write_text(f"<!doctype html><meta charset=utf-8>{css}" + "\n".join(parts), encoding="utf-8")
    print(chk.to_string(index=False))
    if sw is not None:
        print(sw.to_string(index=False))
    logging.info("done → %s", out / "report.html")


def _has_parquet() -> bool:
    try:
        import pyarrow  # noqa: F401

        return True
    except ImportError:
        return False


if __name__ == "__main__":
    main()
