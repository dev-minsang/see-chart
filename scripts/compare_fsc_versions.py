"""금융위원회_주식시세정보 V2 와 V3 응답 비교. 키는 환경변수(DATA_GO_KR_SERVICE_KEY)로만 읽고 출력하지 않는다.

    make fsc-compare                       # 최근 영업일 + 2020-01-02 + 기간 조회(005930) 비교
    make fsc-compare ARGS="--day 20261216"

판단 기준: V3 가 호출되고, 필드가 V2 의 상위집합이며, 같은 날·같은 종목의 가격·대비(vs)·거래량이 모두 같고,
2020-01-02 데이터와 기간 조회가 되면 FSC_API_VER=V3 로 바꿔도 된다.
"""
from __future__ import annotations

import argparse
import datetime as dt
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from kchart.collect import fsc  # noqa: E402

COMPARE = ["clpr", "vs", "fltRt", "mkp", "hipr", "lopr", "trqu", "trPrc", "lstgStCnt", "mrktTotAmt", "itmsNm"]


def fetch(ver: str, cond: dict, rows: int = 1000) -> tuple[list[dict], str | None]:
    try:
        return fsc._fetch(cond, None, "KOSPI", rows, url=fsc.price_url(ver)), None
    except Exception as e:  # noqa: BLE001
        return [], f"{type(e).__name__}: {str(e)[:200]}"


def num(v):
    try:
        return float(str(v).replace(",", ""))
    except (TypeError, ValueError):
        return v


def compare_day(day: str) -> bool:
    print(f"\n[{day}] 일자 조회")
    a, ea = fetch("V2", {"basDt": day})
    b, eb = fetch("V3", {"basDt": day})
    print(f"  V2 {len(a)}건{' 오류 ' + ea if ea else ''} / V3 {len(b)}건{' 오류 ' + eb if eb else ''}")
    if not b:
        return False
    fa, fb = set(a[0]) if a else set(), set(b[0])
    print(f"  V3 에만 있는 필드: {sorted(fb - fa) or '없음'}")
    print(f"  V3 에 없는 V2 필드: {sorted(fa - fb) or '없음'}")
    if not a:
        return not (fa - fb)
    ma, mb = {x["srtnCd"]: x for x in a}, {x["srtnCd"]: x for x in b}
    only_a, only_b = sorted(set(ma) - set(mb)), sorted(set(mb) - set(ma))
    print(f"  종목 차이: V2에만 {len(only_a)} {only_a[:5]}, V3에만 {len(only_b)} {only_b[:5]}")
    diffs = [(t, k, ma[t].get(k), mb[t].get(k)) for t in set(ma) & set(mb) for k in COMPARE
             if k in mb[t] and num(ma[t].get(k)) != num(mb[t].get(k))]
    print(f"  값이 다른 칸: {len(diffs)}개" + (f", 예: {diffs[:5]}" if diffs else ""))
    try:
        fsc.parse_items(b)
        print("  V3 응답을 어댑터(parse_items)로 변환: 성공")
    except Exception as e:  # noqa: BLE001
        print(f"  V3 응답 변환 실패: {e}")
        return False
    return not (fa - fb) and not only_a and not diffs


def compare_range() -> bool:
    print("\n[기간 조회] 005930, 2020-01-02 ~ 2020-01-31")
    cond = {"likeSrtnCd": "005930", "beginBasDt": "20200102", "endBasDt": "20200201"}
    a, ea = fetch("V2", cond, 100)
    b, eb = fetch("V3", cond, 100)
    print(f"  V2 {len(a)}건{' 오류 ' + ea if ea else ''} / V3 {len(b)}건{' 오류 ' + eb if eb else ''}")
    return bool(b) and len(a) == len(b)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--day", help="YYYYMMDD, 기본: 최근 영업일")
    a = ap.parse_args()
    day = a.day
    if not day:
        d = dt.date.today() - dt.timedelta(days=1)
        for _ in range(10):
            if d.weekday() < 5 and fsc.fetch_day(d):
                break
            d -= dt.timedelta(days=1)
        day = d.strftime("%Y%m%d")
    ok = [compare_day(day), compare_day("20200102"), compare_range()]
    print("\n결론: " + ("V3 로 바꿔도 됨 → .env 에 FSC_API_VER=V3" if all(ok)
                       else "V3 전환 보류(위 차이 확인). V2 는 그대로 사용"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
