"""공공데이터포털 「금융위원회_주식시세정보」 첫 확인. VM에서 키를 넣은 뒤 한 번 실행한다.

    docker compose -f docker/docker-compose.yml run --rm --no-deps airflow-scheduler \
        python /opt/kchart/scripts/check_fsc.py

확인하는 것
1. 키·엔드포인트가 맞는지 (최근 영업일 호출이 성공하고 건수가 수백 건인지)
2. 수정주가 계산에 쓰는 vs(전일 대비) 등 필드가 응답에 있는지
3. 과거 데이터가 언제부터 있는지 (2016년 날짜와 연도별 첫 영업일 탐색)
"""
from __future__ import annotations

import datetime as dt
import sys

sys.path.insert(0, "/opt/kchart/src")

from kchart.collect import fsc  # noqa: E402

NEED = ["basDt", "srtnCd", "itmsNm", "clpr", "vs", "fltRt", "mkp", "hipr", "lopr", "trqu", "trPrc", "mrktTotAmt"]


def probe(d: dt.date) -> list[dict]:
    try:
        return fsc.fetch_day(d)
    except Exception as e:  # noqa: BLE001
        print(f"  {d}: 호출 실패 {e}")
        return []


def first_trading_day_with_data(year: int) -> dt.date | None:
    d = dt.date(year, 1, 2)
    for _ in range(10):
        if d.weekday() < 5 and probe(d):
            return d
        d += dt.timedelta(days=1)
    return None


def main() -> int:
    print("1) 최근 영업일 호출")
    d = dt.date.today() - dt.timedelta(days=1)
    items = []
    for _ in range(10):
        if d.weekday() < 5:
            items = probe(d)
            if items:
                break
        d -= dt.timedelta(days=1)
    if not items:
        print("  최근 10일 안에 데이터가 없음: 키(Decoding 값), 활용신청 승인, FSC_PRICE_URL 을 확인")
        return 1
    print(f"  {d}: {len(items)}건 (KOSPI)")

    print("2) 필드 확인")
    missing = [k for k in NEED if k not in items[0]]
    print(f"  응답 필드: {sorted(items[0].keys())}")
    print("  누락 필드: " + (", ".join(missing) if missing else "없음"))
    rows = fsc.parse_items(items)
    sample = next((r for r in rows if r["ticker"] == "005930"), rows[0])
    print(f"  예시 {sample['ticker']} {sample['name']}: 종가 {sample['close']}, 대비 {sample['change_amt']},"
          f" 기준가 {sample['base_price']}")

    print("3) 과거 데이터 시작 시점")
    ok_2016 = first_trading_day_with_data(2016)
    print(f"  2016년: {'있음 (' + str(ok_2016) + ')' if ok_2016 else '없음'}")
    if not ok_2016:
        for y in range(2017, dt.date.today().year + 1):
            f = first_trading_day_with_data(y)
            if f:
                print(f"  데이터가 처음 있는 연도: {y} ({f}) → 백필 years 를 {dt.date.today().year - y} 이하로")
                break
    return 1 if missing else 0


if __name__ == "__main__":
    raise SystemExit(main())
