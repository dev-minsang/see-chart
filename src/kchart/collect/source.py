"""수집처 선택. DAG는 이 모듈만 부른다. 수집처를 바꿀 때는 여기에 분기 하나를 더하면 된다.

KCHART_PRICE_SOURCE
- fsc   : 공공데이터포털 「금융위원회_주식시세정보」(KRX 출처). 공개 서비스용. DATA_GO_KR_SERVICE_KEY 필요.
          D일 데이터가 다음 영업일 13시 이후 올라와서 일일 배치는 14시에 비어 있는 날을 따라잡는다.
- naver : 네이버 차트 수정주가 + FDR 상장 목록 캐시. 개발·검증용(허락된 경로 아님).
- pykrx : KRX 정보데이터시스템. KRX_ID/KRX_PW 필요. 개발·검증용.
"""
from __future__ import annotations

import datetime as dt
import os

from ..config import settings


def name() -> str:
    return os.environ.get("KCHART_PRICE_SOURCE", "naver").lower()


def schedule_cron() -> str:
    """일일 DAG 실행 시각(KST)."""
    return "0 14 * * *" if name() == "fsc" else "0 18 * * 1-5"


def active_tickers(conn) -> list[str]:
    with conn.cursor() as cur:
        cur.execute("SELECT ticker FROM stock_master WHERE is_active = 1 AND exclude_reason IS NULL ORDER BY ticker")
        return [r["ticker"] for r in cur.fetchall()]


# ---------------------------------------------------------------- 일일
def is_trading_day(d: dt.date) -> bool:
    if name() == "pykrx":
        from . import krx
        return krx.is_trading_day(d)
    from .naver import is_trading_day_naver
    return is_trading_day_naver(d)


def refresh_master(conn, d: dt.date) -> int:
    if name() == "pykrx":
        from .universe import refresh_master as run
    else:
        from .universe import refresh_master_fdr as run
    return run(conn, d)


def load_day(conn, d: dt.date) -> dict:
    s = settings()
    if name() == "pykrx":
        from .ohlcv import load_day as run
        return run(conn, d)
    from .naver import load_day_naver
    return load_day_naver(conn, d, active_tickers(conn), s.adjust_tolerance, s.krx_sleep)


def load_new(conn, run_date: dt.date) -> dict:
    """새 거래일 적재. 반환: {'dates': [새로 적재한 거래일], 'adjusted': [재계산 종목], 'rows': n}
    dates 가 비면 오늘은 할 일이 없다(휴장 또는 아직 미갱신)."""
    if name() == "fsc":
        from . import fsc
        return fsc.load_new(conn, run_date)
    if not is_trading_day(run_date):
        return {"dates": [], "adjusted": [], "rows": 0}
    refresh_master(conn, run_date)
    conn.commit()
    out = load_day(conn, run_date)
    if not out["trading_day"]:
        raise RuntimeError(f"{run_date}: 영업일인데 일봉이 비어 있음(원천 반영 지연?). 재시도")
    return {"dates": [run_date], "adjusted": out["adjusted"], "rows": out["rows"],
            "missing": out.get("missing", [])}


def load_histories(conn, tickers: list[str], start: dt.date, end: dt.date) -> int:
    """조정 이벤트 종목의 이력 다시 맞추기. fsc 는 원천이 DB에 있어 외부 호출 없이 재계산."""
    if name() == "fsc":
        from .fsc import rebuild_adjusted
        n = 0
        for t in tickers:
            n += rebuild_adjusted(conn, t)
        return n
    if name() == "pykrx":
        from .ohlcv import load_histories as run
        return run(conn, tickers, start, end)
    from .naver import load_histories_naver
    return load_histories_naver(conn, tickers, start, end, settings().krx_sleep)


# ---------------------------------------------------------------- 백필
def plan_backfill(conn, start: dt.date, end: dt.date, tickers: list[str], batch_size: int) -> list[list[str]]:
    """매핑 태스크 단위. fsc 는 날짜 묶음(하루 1회 호출로 전 종목), 나머지는 종목 묶음."""
    if name() == "fsc":
        # 금융위 주식시세는 2020-01-02부터 있음(2026-12 실호출 확인). 그 이전은 호출해도 0건
        floor = dt.date.fromisoformat(os.environ.get("FSC_DATA_START", "2020-01-02"))
        start = max(start, floor)
        days = [start + dt.timedelta(days=i) for i in range((end - start).days + 1)]
        days = [d.isoformat() for d in days if d.weekday() < 5]
        size = batch_size * 4   # 날짜 하나가 API 1~2회라 종목 묶음보다 크게
        return [days[i:i + size] for i in range(0, len(days), size)]
    if name() == "pykrx":
        from . import krx
        refresh_master(conn, krx.nearest_trading_day(end))
    else:
        refresh_master(conn, end)   # FDR 목록은 end 이전 가장 가까운 날을 스스로 찾는다
    conn.commit()
    tickers = tickers or active_tickers(conn)
    return [tickers[i:i + batch_size] for i in range(0, len(tickers), batch_size)]


def load_backfill_unit(conn, unit: list[str], start: dt.date, end: dt.date) -> int:
    if name() == "fsc":
        from .fsc import backfill_dates
        return backfill_dates(conn, [dt.date.fromisoformat(x) for x in unit])
    return load_histories(conn, unit, start, end)


def finalize_backfill(conn, tickers: list[str] | None) -> int:
    """백필 끝 정리. fsc 는 원천으로 마스터·수정주가를 종목별로 다시 만든다."""
    if name() == "fsc":
        from .fsc import finalize_backfill as run
        return run(conn, tickers)
    return 0
