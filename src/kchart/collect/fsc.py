"""공공데이터포털 「금융위원회_주식시세정보」(KRX 출처, 공공누리) 수집 어댑터.

- 엔드포인트: https://apis.data.go.kr/1160100/GetStockSecuritiesInfoService_V2/getStockPriceInfo_V2
  (포털 안내와 다르면 FSC_PRICE_URL 로 바꾼다)
- 인증키: DATA_GO_KR_SERVICE_KEY (포털에서 발급, 일반 인증키(Decoding) 값을 넣는다)
- 갱신: 기준일 D의 데이터가 다음 영업일 13시 이후 올라온다. 그래서 일일 DAG는 14시에 돌고,
  마지막 적재일 이후 비어 있는 날짜를 모두 따라잡는다(catch-up).
- 수정주가: 원천은 비수정 가격이다. 기준가(종가-대비)와 전일 원천 종가의 비율로 조정 이벤트를 찾고
  daily_price(수정주가)를 직접 만든다. 외부 재수집 없이 DB 안에서 다시 계산한다.
"""
from __future__ import annotations

import datetime as dt
import logging
import os
import re
import time

import pandas as pd
import requests

from ..db import upsert
from .universe import classify_security

log = logging.getLogger(__name__)

URL_TEMPLATE = "https://apis.data.go.kr/1160100/GetStockSecuritiesInfoService_{v}/getStockPriceInfo_{v}"
DEFAULT_VER = "V3"     # 2026-12-17 맥 실호출로 V2와 필드·값 동일 확인. V2 로 되돌리려면 FSC_API_VER=V2
DEFAULT_URL = URL_TEMPLATE.format(v=DEFAULT_VER)


def price_url(ver: str | None = None) -> str:
    """FSC_PRICE_URL(전체 주소)이 있으면 그것, 없으면 FSC_API_VER(V2|V3, 기본 V2)로 만든 주소."""
    if ver is None and (url := os.environ.get("FSC_PRICE_URL")):
        return url
    v = (ver or os.environ.get("FSC_API_VER") or DEFAULT_VER).strip().upper()
    if v not in ("V2", "V3"):
        raise ValueError(f"FSC_API_VER 는 V2 또는 V3: {v!r}")
    return URL_TEMPLATE.format(v=v)
PAGE_ROWS = 1000
RANGE_ROWS = 10000     # 1회 최대 건수(활용가이드)
EVENT_TOL = 1e-4      # 기준가/전일종가 비율 허용 오차(원 단위 정수라 사실상 0)

RAW_COLS = ["ticker", "trade_date", "isin", "name", "open", "high", "low", "close", "change_amt",
            "base_price", "change_pct", "volume", "value", "list_shares", "marcap", "src"]
PRICE_COLS = ["ticker", "trade_date", "open", "high", "low", "close", "volume", "value",
              "change_pct", "is_halted", "src"]


# ---------------------------------------------------------------- API
def _key() -> str:
    """Decoding 키를 쓴다. requests 가 params 를 인코딩하므로 Encoding 키(%2B 등)를 그대로 넣으면
    이중 인코딩되어 SERVICE_KEY_IS_NOT_REGISTERED 가 난다. 실수로 넣었으면 여기서 되돌린다."""
    from urllib.parse import unquote
    k = os.environ.get("DATA_GO_KR_SERVICE_KEY", "").strip()
    if not k:
        raise RuntimeError("DATA_GO_KR_SERVICE_KEY 미설정 (공공데이터포털 인증키)")
    return unquote(k) if "%" in k else k


def redact(text) -> str:
    """예외·로그 문자열에서 인증키를 가린다. requests 예외 메시지에는 요청 주소(serviceKey 포함)가 들어간다."""
    return re.sub(r"(?i)(servicekey=)[^&\s'\"]+", r"\1***", str(text))


def _num(v, cast=float):
    if v is None:
        return None
    s = str(v).replace(",", "").strip()
    if s in ("", "-"):
        return None
    try:
        return cast(float(s)) if cast is int else cast(s)
    except ValueError:
        return None


def _items(payload: dict) -> tuple[list[dict], int]:
    resp = payload.get("response", payload)
    head = resp.get("header", {})
    if head.get("resultCode") not in (None, "00"):
        raise RuntimeError(f"FSC API 오류 {head.get('resultCode')}: {head.get('resultMsg')}")
    body = resp.get("body", {}) or {}
    items = (body.get("items") or {})
    items = items.get("item", []) if isinstance(items, dict) else items
    if isinstance(items, dict):  # 1건이면 객체로 온다
        items = [items]
    return list(items or []), int(body.get("totalCount") or 0)


def fetch_day(d: dt.date, session: requests.Session | None = None, market: str = "KOSPI") -> list[dict]:
    """기준일 d의 시장 전 종목. 휴장일이거나 아직 갱신 전이면 빈 리스트."""
    return _fetch({"basDt": d.strftime("%Y%m%d")}, session, market, PAGE_ROWS)


def fetch_range(start: dt.date, end: dt.date, session: requests.Session | None = None,
                market: str = "KOSPI") -> list[dict]:
    """기간 조회(beginBasDt~endBasDt). 1회 최대 10,000건이라 코스피 약 10거래일씩 받는다(백필용)."""
    return _fetch({"beginBasDt": start.strftime("%Y%m%d"),
                   "endBasDt": (end + dt.timedelta(days=1)).strftime("%Y%m%d")},  # endBasDt 는 미만 조건
                  session, market, RANGE_ROWS)


def _fetch(cond: dict, session, market: str, rows: int, url: str | None = None) -> list[dict]:
    s = session or requests
    url = url or price_url()
    out, page = [], 1
    while True:
        params = {"serviceKey": _key(), "resultType": "json", "numOfRows": rows, "pageNo": page,
                  "mrktCls": market, **cond}
        for attempt in range(3):
            try:
                r = s.get(url, params=params, timeout=60)
                r.raise_for_status()
                items, total = _items(r.json())
                break
            except (requests.RequestException, ValueError) as e:
                if attempt == 2:
                    raise
                log.warning("FSC %s p%s 실패(%s/3): %s", cond, page, attempt + 1, redact(e))
                time.sleep(3 * (attempt + 1))
        out += items
        if page * rows >= total or not items:
            return out
        page += 1


def parse_items(items: list[dict]) -> list[dict]:
    rows = []
    for it in items:
        t = str(it.get("srtnCd", "")).strip().lstrip("A")
        close = _num(it.get("clpr"))
        if len(t) != 6 or close is None:
            continue
        vs = _num(it.get("vs")) or 0.0
        rows.append({
            "ticker": t, "trade_date": dt.datetime.strptime(str(it["basDt"]), "%Y%m%d").date(),
            "isin": it.get("isinCd"), "name": (it.get("itmsNm") or "").strip(),
            "open": _num(it.get("mkp")) or 0.0, "high": _num(it.get("hipr")) or 0.0,
            "low": _num(it.get("lopr")) or 0.0, "close": close, "change_amt": vs,
            "base_price": close - vs, "change_pct": _num(it.get("fltRt")),
            "volume": _num(it.get("trqu"), int) or 0, "value": _num(it.get("trPrc"), int),
            "list_shares": _num(it.get("lstgStCnt"), int), "marcap": _num(it.get("mrktTotAmt"), int),
            "src": "fsc",
        })
    return rows


# ---------------------------------------------------------------- 수정주가 계산
def adjusted_frame(raw: pd.DataFrame) -> tuple[pd.DataFrame, list[dict]]:
    """한 종목 원천 시계열(trade_date 오름차순) → (수정 OHLC, 조정 이벤트 목록).

    계수 f_d = 기준가_d / 원천종가_{d-1}. 날짜 t의 수정가격 = 원천가격_t × Π_{d>t} f_d.
    """
    raw = raw.sort_values("trade_date").reset_index(drop=True)
    prev_close = raw["close"].shift(1)
    factor = (raw["base_price"] / prev_close).where(prev_close > 0).fillna(1.0)
    factor = factor.where((factor - 1).abs() > EVENT_TOL, 1.0)
    # 각 행 이후(자신 제외)의 누적 계수
    cum_after = factor[::-1].cumprod()[::-1].shift(-1).fillna(1.0)
    adj = raw.copy()
    for c in ("open", "high", "low", "close"):
        adj[c] = (raw[c] * cum_after).round(2)
    events = [{"trade_date": raw.loc[i, "trade_date"], "prev_close": float(prev_close[i]),
               "base_price": float(raw.loc[i, "base_price"]), "ratio": round(float(factor[i]), 6)}
              for i in factor.index if factor[i] != 1.0]
    return adj, events


def _price_rows(df: pd.DataFrame) -> list[tuple]:
    rows = []
    for r in df.itertuples(index=False):
        halted = 1 if int(r.volume or 0) == 0 else 0
        o, h, l = float(r.open), float(r.high), float(r.low)
        if halted or o <= 0:
            o = h = l = float(r.close)
        rows.append((r.ticker, r.trade_date, o, h, l, float(r.close), int(r.volume or 0),
                     None if pd.isna(r.value) else int(r.value),
                     None if pd.isna(r.change_pct) else float(r.change_pct), halted, "fsc"))
    return rows


def rebuild_adjusted(conn, ticker: str) -> int:
    """원천 전체로 한 종목의 daily_price 를 다시 만든다(DB 안에서만, 외부 호출 없음)."""
    with conn.cursor() as cur:
        cur.execute("SELECT ticker, trade_date, open, high, low, close, base_price, change_pct, volume, value"
                    " FROM daily_price_raw WHERE ticker = %s ORDER BY trade_date", (ticker,))
        rows = cur.fetchall()
    if not rows:
        return 0
    raw = pd.DataFrame(rows)
    for c in ("open", "high", "low", "close", "base_price", "change_pct"):
        raw[c] = raw[c].astype(float)
    adj, events = adjusted_frame(raw)
    n = upsert(conn, "daily_price", PRICE_COLS, _price_rows(adj))
    if events:
        upsert(conn, "adjust_event", ["ticker", "detected_date", "prev_close_db", "prev_close_krx", "ratio",
                                      "reloaded_at"],
               [(ticker, e["trade_date"], e["prev_close"], e["base_price"], e["ratio"], dt.datetime.now())
                for e in events])
    return n


# ---------------------------------------------------------------- 적재
def _upsert_master(conn, rows: list[dict], d: dt.date) -> None:
    m = [(r["ticker"], r["name"], "KOSPI", *classify_security(r["ticker"], r["name"]), d, 1, r["marcap"])
         for r in rows]
    upsert(conn, "stock_master",
           ["ticker", "name", "market", "sec_type", "exclude_reason", "last_seen_date", "is_active", "marcap"],
           m, update_columns=["name", "sec_type", "exclude_reason", "last_seen_date", "is_active", "marcap"])
    with conn.cursor() as cur:
        cur.execute("UPDATE stock_master SET is_active = 0 WHERE last_seen_date < %s AND is_active = 1", (d,))


def load_raw_day(conn, d: dt.date, session=None) -> list[dict]:
    rows = parse_items(fetch_day(d, session))
    if rows:
        upsert(conn, "daily_price_raw", RAW_COLS, [tuple(r[c] for c in RAW_COLS) for r in rows])
    return rows


def apply_day(conn, d: dt.date, rows: list[dict]) -> list[str]:
    """원천 하루치를 수정주가 테이블에 반영. 조정 이벤트 종목은 전체 재계산하고 목록을 돌려준다."""
    with conn.cursor() as cur:
        cur.execute("SELECT MAX(trade_date) p FROM daily_price_raw WHERE trade_date < %s", (d,))
        prev = cur.fetchone()["p"]
        prev_close = {}
        if prev:
            cur.execute("SELECT ticker, close FROM daily_price_raw WHERE trade_date = %s", (prev,))
            prev_close = {r["ticker"]: float(r["close"]) for r in cur.fetchall()}
    adjusted, plain = [], []
    for r in rows:
        pc = prev_close.get(r["ticker"])
        if pc and abs(r["base_price"] / pc - 1) > EVENT_TOL:
            adjusted.append(r["ticker"])
        else:
            plain.append(r)
    if plain:
        df = pd.DataFrame(plain)
        upsert(conn, "daily_price", PRICE_COLS, _price_rows(df))
    for t in adjusted:
        rebuild_adjusted(conn, t)
    with conn.cursor() as cur:
        cur.executemany("UPDATE stock_master SET first_trade_date = %s WHERE ticker = %s"
                        " AND (first_trade_date IS NULL OR first_trade_date > %s)",
                        [(d, r["ticker"], d) for r in rows])
    if adjusted:
        log.info("%s 조정 이벤트 %s건: %s", d, len(adjusted), adjusted[:20])
    return adjusted


def last_loaded(conn) -> dt.date | None:
    with conn.cursor() as cur:
        cur.execute("SELECT MAX(trade_date) d FROM daily_price_raw")
        return cur.fetchone()["d"]


def load_new(conn, run_date: dt.date, max_back: int = 14) -> dict:
    """마지막 적재일 다음 날 ~ run_date 전날까지 비어 있는 날을 모두 적재(catch-up).
    반환: {'dates': [적재한 거래일...], 'adjusted': [...], 'rows': n}"""
    last = last_loaded(conn) or (run_date - dt.timedelta(days=max_back))
    d = max(last + dt.timedelta(days=1), run_date - dt.timedelta(days=max_back))
    dates, adjusted, n = [], set(), 0
    with requests.Session() as s:
        while d < run_date:
            if d.weekday() < 5:
                rows = load_raw_day(conn, d, s)
                if rows:
                    _upsert_master(conn, rows, d)
                    adjusted.update(apply_day(conn, d, rows))
                    conn.commit()
                    dates.append(d)
                    n += len(rows)
            d += dt.timedelta(days=1)
    return {"dates": dates, "adjusted": sorted(adjusted), "rows": n}


# ---------------------------------------------------------------- 백필
def backfill_dates(conn, dates: list[dt.date], sleep: float = 0.1, chunk_days: int = 14) -> int:
    """원천만 적재(수정주가 계산은 finalize 에서 종목별로 한 번에).
    기간 조회로 약 2주씩 묶어 받는다(코스피 하루 약 950건 × 10거래일 ≈ 1회 10,000건)."""
    dates = sorted(d for d in dates if d.weekday() < 5)
    n = 0
    with requests.Session() as s:
        i = 0
        while i < len(dates):
            start = dates[i]
            end = min(start + dt.timedelta(days=chunk_days - 1), dates[-1])
            rows = parse_items(fetch_range(start, end, s))
            if rows:
                upsert(conn, "daily_price_raw", RAW_COLS, [tuple(r[c] for c in RAW_COLS) for r in rows])
            conn.commit()
            n += len(rows)
            while i < len(dates) and dates[i] <= end:
                i += 1
            time.sleep(sleep)
    return n


def finalize_backfill(conn, tickers: list[str] | None = None) -> int:
    """원천 전체로 마스터와 수정주가를 다시 만든다."""
    with conn.cursor() as cur:
        cur.execute("SELECT MAX(trade_date) d FROM daily_price_raw")
        last = cur.fetchone()["d"]
        if last is None:
            return 0
        cur.execute("SELECT ticker, name, marcap FROM daily_price_raw WHERE trade_date = %s", (last,))
        _upsert_master(conn, cur.fetchall(), last)
        cur.execute("SELECT ticker, MIN(trade_date) f FROM daily_price_raw GROUP BY ticker")
        firsts = cur.fetchall()
        cur.executemany("UPDATE stock_master SET first_trade_date = %s WHERE ticker = %s",
                        [(r["f"], r["ticker"]) for r in firsts])
        if tickers is None:
            cur.execute("SELECT ticker FROM stock_master WHERE is_active = 1 AND exclude_reason IS NULL")
            tickers = [r["ticker"] for r in cur.fetchall()]
    conn.commit()
    n = 0
    for t in tickers:
        n += rebuild_adjusted(conn, t)
        conn.commit()
    return n
