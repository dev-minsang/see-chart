"""공공데이터포털 「금융위원회_지수시세정보」 코스피 지수 일봉 수집.

- 엔드포인트: https://apis.data.go.kr/1160100/GetMarketIndexInfoService_V3/getStockMarketIndex_V3 (주식시세처럼 버전이 붙는다)
  (포털 안내와 다르면 FSC_INDEX_URL 로 바꾼다)
- 인증키는 주식시세와 같은 DATA_GO_KR_SERVICE_KEY. 다만 포털에서 이 서비스를 따로 활용신청해야 한다.
- 지수 이름은 idxNm(코스피). 응답 필드는 주식시세와 같은 이름을 쓴다:
  basDt, idxNm, clpr, vs, fltRt, mkp, hipr, lopr, trqu, trPrc.
- 2026-12-18 작성 시점에는 실제 호출로 확인하지 못했다. 키가 있는 환경에서
  `python -m kchart.collect.fsc_index` 로 먼저 응답을 확인한다.
"""
from __future__ import annotations

import datetime as dt
import logging
import os
import time

import requests

from ..db import upsert
from .fsc import _items, _key, _num, price_url, redact

log = logging.getLogger(__name__)

DEFAULT_URL = "https://apis.data.go.kr/1160100/GetMarketIndexInfoService_V3/getStockMarketIndex_V3"
INDEX_NAME = "KOSPI"
API_NAME = "코스피"      # idxNm 에 넘기는 값
ROWS = 1000
INITIAL_DAYS = 400       # 테이블이 비어 있을 때 거슬러 올라갈 달력일 수(약 1년 반)
COLS = ["index_name", "trade_date", "open", "high", "low", "close", "change_amt", "change_pct",
        "volume", "value", "src"]


def index_url() -> str:
    return os.environ.get("FSC_INDEX_URL") or DEFAULT_URL


def fetch_range(start: dt.date, end: dt.date, session: requests.Session | None = None) -> list[dict]:
    """기간 조회(beginBasDt 이상, endBasDt 미만). 지수는 하루 1건이라 1회에 1,000건이면 넉넉하다."""
    s = session or requests
    cond = {"beginBasDt": start.strftime("%Y%m%d"),
            "endBasDt": (end + dt.timedelta(days=1)).strftime("%Y%m%d")}
    out, page = [], 1
    while True:
        params = {"serviceKey": _key(), "resultType": "json", "numOfRows": ROWS, "pageNo": page,
                  "idxNm": API_NAME, **cond}
        for attempt in range(3):
            try:
                r = s.get(index_url(), params=params, timeout=60)
                r.raise_for_status()
                items, total = _items(r.json())
                break
            except (requests.RequestException, ValueError) as e:
                if attempt == 2:
                    raise
                log.warning("FSC 지수 %s p%s 실패(%s/3): %s", cond, page, attempt + 1, redact(e))
                time.sleep(3 * (attempt + 1))
        out += items
        if page * ROWS >= total or not items:
            return out
        page += 1


def parse_items(items: list[dict]) -> list[tuple]:
    """응답 항목 → market_index_daily 행. 종가가 없거나 다른 지수(idxNm 불일치)는 건너뛴다."""
    rows = []
    for it in items:
        if (it.get("idxNm") or API_NAME).strip() != API_NAME:
            continue
        close = _num(it.get("clpr"))
        if close is None or not it.get("basDt"):
            continue
        rows.append((INDEX_NAME, dt.datetime.strptime(str(it["basDt"]), "%Y%m%d").date(),
                     _num(it.get("mkp")), _num(it.get("hipr")), _num(it.get("lopr")), close,
                     _num(it.get("vs")), _num(it.get("fltRt")), _num(it.get("trqu"), int),
                     _num(it.get("trPrc"), int), "fsc"))
    return rows


def load_index(conn, as_of: dt.date, session: requests.Session | None = None) -> int:
    """마지막 적재일 다음 날부터 as_of 까지 받아 적재한다. 비어 있으면 INITIAL_DAYS 만큼."""
    with conn.cursor() as cur:
        cur.execute("SELECT MAX(trade_date) AS d FROM market_index_daily WHERE index_name = %s", (INDEX_NAME,))
        last = cur.fetchone()["d"]
    start = last + dt.timedelta(days=1) if last else as_of - dt.timedelta(days=INITIAL_DAYS)
    if start > as_of:
        return 0
    rows = parse_items(fetch_range(start, as_of, session))
    return upsert(conn, "market_index_daily", COLS, rows) if rows else 0


CANDIDATE_URLS = [      # 2026-12-18 맥 실호출: 버전 없는 주소는 NO_OPENAPI_SERVICE(없는 서비스), V2 는 키 미등록(서비스는 있음)
    "https://apis.data.go.kr/1160100/GetMarketIndexInfoService_V3/getStockMarketIndex_V3",
    "https://apis.data.go.kr/1160100/GetMarketIndexInfoService_V2/getStockMarketIndex_V2",
    "https://apis.data.go.kr/1160100/service/GetMarketIndexInfoService/getStockMarketIndex",
]


def probe() -> None:
    """키 확인용: 후보 주소를 차례로 불러 상태 코드와 응답 앞부분을 보여 준다(인증키는 가린다).
    응답이 오는 주소를 찾으면 FSC_INDEX_URL 에 그 주소를 넣는다."""
    today = dt.date.today()
    base = {"serviceKey": _key(), "resultType": "json", "numOfRows": 3, "pageNo": 1, "idxNm": API_NAME,
            "beginBasDt": (today - dt.timedelta(days=10)).strftime("%Y%m%d"),
            "endBasDt": (today + dt.timedelta(days=1)).strftime("%Y%m%d")}
    # 대조군: 이미 쓰고 있는 주식시세 API 를 같은 키로 불러, 키 자체가 정상인지 먼저 가른다.
    # (일반 인증키는 계정 하나로 모든 서비스에 쓰고, 서비스마다 활용신청만 따로 한다)
    try:
        c = requests.get(price_url(), params={"serviceKey": base["serviceKey"], "resultType": "json",
                                              "numOfRows": 1, "pageNo": 1, "mrktCls": "KOSPI",
                                              "basDt": (today - dt.timedelta(days=3)).strftime("%Y%m%d")}, timeout=30)
        print(f"[대조] 주식시세 API [{c.status_code}] -> 키 {'정상' if c.ok else '문제 가능성'}")
    except Exception as e:      # noqa: BLE001
        print(f"[대조] 주식시세 API 오류: {redact(e)}")
    for url in [index_url()] + [u for u in CANDIDATE_URLS if u != index_url()]:
        try:
            r = requests.get(url, params=base, timeout=30)
            body = redact(r.text[:300].replace("\n", " "))
            print(f"[{r.status_code}] {url}\n    {body}")
            if r.ok:
                items, total = _items(r.json())
                print(f"    -> 총 {total}건, 마지막 항목:",
                      {k: items[-1].get(k) for k in ("basDt", "idxNm", "clpr", "vs", "fltRt")} if items else "없음")
                return
        except Exception as e:      # noqa: BLE001
            print(f"[오류] {url}\n    {redact(e)}")
    print("응답이 오는 주소를 찾지 못했습니다. 위 응답 내용을 확인하세요.")


if __name__ == "__main__":
    probe()
