"""LLM 해설: chartlab.commentary 를 DB에 연결한다.

결과는 daily_commentary(trade_date, ticker) 에 upsert. 환경변수(.env):
LLM_PROVIDER(auto|claude|gemini), ANTHROPIC_API_KEY, LLM_CLAUDE_MODEL, LLM_CLAUDE_EFFORT, LLM_CLAUDE_MAX_CALLS,
GEMINI_API_KEY, GEMINI_MODEL, GEMINI_RPM, GEMINI_MAX_CALLS
auto 는 Gemini 무료 먼저, 한도 초과면 Claude(Haiku). 키가 하나도 없으면 템플릿 문장만 쓴다(source='template').

규칙(정의서 v0.1)
- 대상: 전 거래일 대비 국면이 바뀐 종목 + 그날 완성된 패턴.
- 입력은 근거 지표 JSON 하나. 본문 숫자는 입력 JSON과 대조, 어긋나면 재생성(최대 3회) 또는 템플릿.
- 같은 입력(input_hash)으로 이미 LLM 해설이 있으면 다시 부르지 않는다(재실행 안전).
"""
from __future__ import annotations

import datetime as dt
import json
import logging

from chartlab.commentary import build_input, generate_commentary, input_hash, make_client

from ..db import upsert

log = logging.getLogger(__name__)

PROMPT_VER = "p0.1"
COLUMNS = ["trade_date", "ticker", "title", "body", "source", "model", "attempts",
           "input_hash", "input_json", "verify_errors"]


def select_targets(conn, trade_date: dt.date) -> list[dict]:
    """국면이 바뀐 종목 + 그날 완성된 패턴. (UNION 은 문자열 리터럴과 ENUM 의 collation 충돌이 나서 두 번 조회)"""
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT t.ticker, CONCAT(p.regime, '>', t.regime) AS trigger_ref
              FROM daily_regime t
              JOIN daily_regime p
                ON p.ticker = t.ticker
               AND p.trade_date = (SELECT MAX(trade_date) FROM daily_regime
                                    WHERE ticker = t.ticker AND trade_date < t.trade_date)
             WHERE t.trade_date = %s AND t.regime <> p.regime AND t.regime <> 'NA'
            """,
            (trade_date,),
        )
        out = [{**r, "trigger_type": "REGIME_CHANGE"} for r in cur.fetchall()]
        cur.execute(
            "SELECT ticker, CAST(pattern_id AS CHAR) AS trigger_ref FROM pattern_track"
            " WHERE status_date = %s AND status = 'CONFIRMED'",
            (trade_date,),
        )
        out += [{**r, "trigger_type": "PATTERN_CONFIRMED"} for r in cur.fetchall()]
    return out


def _f(v):
    return None if v is None else float(v)


def _s(v):
    return None if v is None else str(v)[:10]


def make_input(trade_date: dt.date, ticker: str, name: str, regime: dict, prev_regime: str | None,
               price: dict, tags: list[dict], patterns: list[dict]) -> dict:
    """DB 행 → chartlab 입력 JSON (DB 없이 테스트하는 순수 함수).

    regime: daily_regime 행, price: daily_price 행, tags: daily_tag 행, patterns: 오늘 상태가 바뀐 pattern_track 행.
    daily_regime 에 없는 atr_pct, dist_ma20_atr 은 여기서 계산한다.
    """
    close, atr, ma20 = _f(price.get("close")), _f(regime.get("atr14")), _f(regime.get("ma20"))
    ind = {
        "close": close, "change_pct": _f(price.get("change_pct")),
        "ma20": ma20, "ma60": _f(regime.get("ma60")), "ma120": _f(regime.get("ma120")),
        "atr14": atr, "adx14": _f(regime.get("adx14")), "slope60": _f(regime.get("slope60")),
        "vol_ratio": _f(regime.get("vol_ratio")),
        "atr_pct": atr / close * 100 if atr and close else None,
        "dist_ma20_atr": (close - ma20) / atr if atr and close is not None and ma20 is not None else None,
    }
    tag_in = [{"tag": t["tag"], "evidence": _json(t.get("evidence")) or {}} for t in tags]
    pat_in = [{"pattern": p["pattern"], "status": p["status"], "start_date": _s(p["start_date"]),
               "end_date": _s(p["end_date"]), "status_date": _s(p["status_date"]),
               "points": _json(p["points"]) or {}} for p in patterns]
    return build_input(ticker=ticker, name=name, trade_date=_s(trade_date), regime=regime["regime"],
                       prev_regime=prev_regime, regime_since=_s(regime.get("regime_since")),
                       indicators=ind, tags=tag_in, patterns=pat_in)


def _json(v):
    if v is None or isinstance(v, (dict, list)):
        return v
    return json.loads(v)


def _fetch_inputs(conn, trade_date: dt.date, tickers: list[str]) -> list[dict]:
    if not tickers:
        return []
    ph = ", ".join(["%s"] * len(tickers))
    with conn.cursor() as cur:
        cur.execute(f"SELECT * FROM daily_regime WHERE trade_date = %s AND ticker IN ({ph})", (trade_date, *tickers))
        regimes = {r["ticker"]: r for r in cur.fetchall()}
        cur.execute(
            f"""SELECT r.ticker, r.regime FROM daily_regime r
                 WHERE r.ticker IN ({ph}) AND r.trade_date = (SELECT MAX(trade_date) FROM daily_regime
                                                         WHERE ticker = r.ticker AND trade_date < %s)""",
            (*tickers, trade_date))
        prev = {r["ticker"]: r["regime"] for r in cur.fetchall()}
        cur.execute(f"SELECT * FROM daily_price WHERE trade_date = %s AND ticker IN ({ph})", (trade_date, *tickers))
        prices = {r["ticker"]: r for r in cur.fetchall()}
        cur.execute(f"SELECT ticker, name FROM stock_master WHERE ticker IN ({ph})", tuple(tickers))
        names = {r["ticker"]: r["name"] for r in cur.fetchall()}
        cur.execute(f"SELECT * FROM daily_tag WHERE trade_date = %s AND ticker IN ({ph})", (trade_date, *tickers))
        tags: dict[str, list] = {}
        for r in cur.fetchall():
            tags.setdefault(r["ticker"], []).append(r)
        # 오늘 상태가 정해진 패턴(완성·무효) + 오늘 새로 잡힌 형성 중 패턴
        cur.execute(
            f"""SELECT * FROM pattern_track WHERE ticker IN ({ph}) AND
                 ((status <> 'FORMING' AND status_date = %s) OR (status = 'FORMING' AND detected_date = %s))""",
            (*tickers, trade_date, trade_date))
        pats: dict[str, list] = {}
        for r in cur.fetchall():
            pats.setdefault(r["ticker"], []).append(r)
    out = []
    for tk in tickers:
        if tk not in regimes or tk not in prices:
            log.warning("해설 입력 부족(국면 또는 일봉 없음): %s", tk)
            continue
        out.append(make_input(trade_date, tk, names.get(tk, tk), regimes[tk], prev.get(tk),
                              prices[tk], tags.get(tk, []), pats.get(tk, [])))
    return out


def _done_hashes(conn, trade_date: dt.date) -> set[str]:
    with conn.cursor() as cur:
        cur.execute("SELECT input_hash FROM daily_commentary WHERE trade_date = %s AND source = 'llm'", (trade_date,))
        return {r["input_hash"] for r in cur.fetchall()}


def generate_day(conn, trade_date: dt.date, client=None) -> int:
    tickers = sorted({t["ticker"] for t in select_targets(conn, trade_date)})
    inputs = _fetch_inputs(conn, trade_date, tickers)
    done = _done_hashes(conn, trade_date)
    if client is None:
        client = make_client()
    if client is None:
        log.warning("LLM API 키 없음(ANTHROPIC_API_KEY, GEMINI_API_KEY): 템플릿 문장만 생성")
    rows, stats = [], {}
    for inp in inputs:
        if input_hash(inp) in done:
            continue
        c = generate_commentary(inp, client)
        stats[c.source] = stats.get(c.source, 0) + 1
        r = c.to_row()
        rows.append([r[k] for k in COLUMNS])
    n = upsert(conn, "daily_commentary", COLUMNS, rows)
    log.info("commentary.generate_day %s: 대상 %d, 생성 %d, 출처별 %s", trade_date, len(tickers), n, stats)
    return n
