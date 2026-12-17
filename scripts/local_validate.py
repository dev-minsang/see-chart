"""로컬 PC(맥)에서 Airflow 없이: 시세 백필 → 수정주가 계산 → 국면 판정 → 검증 리포트.

준비 (저장소 루트에서, 한 번만):
    docker run -d --name kc-maria -e MARIADB_ROOT_PASSWORD=root -e MARIADB_DATABASE=kchart \
      -e MARIADB_USER=kchart -e MARIADB_PASSWORD=kcpw -p 127.0.0.1:3307:3306 \
      -v "$PWD/sql:/docker-entrypoint-initdb.d:ro" mariadb:11.8 --collation-server=utf8mb4_unicode_ci
    python3 -m venv .venv && . .venv/bin/activate && pip install -e '.[validation]'

실행:
    export MARIADB_PORT=3307 MARIADB_PASSWORD=kcpw KCHART_PRICE_SOURCE=fsc DATA_GO_KR_SERVICE_KEY='<Decoding 키>'
    python scripts/local_validate.py                  # 전체 (fsc: 2020-01-02 ~ 어제, 2주 단위 약 180회 호출)
    python scripts/local_validate.py --skip-load      # 적재는 끝났고 판정·리포트만 다시

결과: out/validation/report.html, eye_check_50.csv, sweep.csv, charts/*.png
중간에 끊겨도 다시 실행하면 이미 받은 날짜는 건너뛴다.
"""
from __future__ import annotations

import argparse
import datetime as dt
import logging
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from kchart import classify  # noqa: E402
from kchart.collect import source  # noqa: E402
from kchart.db import connect  # noqa: E402

log = logging.getLogger("local_validate")


def loaded_dates(conn) -> set[dt.date]:
    with conn.cursor() as cur:
        try:
            cur.execute("SELECT DISTINCT trade_date FROM daily_price_raw")
        except Exception:  # noqa: BLE001  fsc 가 아니면 원천 테이블이 비어 있거나 없음
            conn.rollback()
            return set()
        return {r["trade_date"] for r in cur.fetchall()}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--years", type=int, default=10)
    ap.add_argument("--end", default=None, help="기본: 어제")
    ap.add_argument("--skip-load", action="store_true")
    ap.add_argument("--no-sweep", action="store_true")
    ap.add_argument("--out", default=str(ROOT / "out" / "validation"))
    a = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")

    end = dt.date.fromisoformat(a.end) if a.end else dt.date.today() - dt.timedelta(days=1)
    start = end.replace(year=end.year - a.years)
    conn = connect()
    t0 = time.time()
    try:
        if not a.skip_load:
            units = source.plan_backfill(conn, start, end, [], 25)
            done = loaded_dates(conn)
            for i, unit in enumerate(units, 1):
                if source.name() == "fsc":
                    unit = [d for d in unit if dt.date.fromisoformat(d) not in done]
                    if not unit:
                        continue
                n = source.load_backfill_unit(conn, unit, start, end)
                conn.commit()
                log.info("적재 %d/%d (%s..%s) %d행 · %.0f초", i, len(units), unit[0], unit[-1], n, time.time() - t0)
            log.info("수정주가·마스터 정리: %d행", source.finalize_backfill(conn, None))
            conn.commit()
        with conn.cursor() as cur:  # end 가 휴장일이거나 원천 미갱신이면 마지막 적재일로
            cur.execute("SELECT MAX(trade_date) d FROM daily_price WHERE trade_date <= %s", (end,))
            end = cur.fetchone()["d"] or end
        log.info("국면 판정 시작 (~%s)", end)
        n = classify.classify_range(conn, start, end)
        log.info("국면 판정 %d행 · %.0f초", n, time.time() - t0)
    finally:
        conn.close()

    cmd = [sys.executable, str(ROOT / "scripts" / "run_validation.py"), "--from-db", "--out", a.out,
           "--start", start.isoformat()]
    if a.no_sweep:
        cmd.append("--no-sweep")
    subprocess.run(cmd, check=True)
    print(f"\n리포트: {Path(a.out) / 'report.html'}")


if __name__ == "__main__":
    main()
