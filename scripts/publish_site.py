"""정적 사이트 수동 내보내기·미리보기·배포 (맥·VM 공통, tools 컨테이너에서 실행).

  python scripts/publish_site.py export            # DB → out/batch/site/data (실데이터 JSON)
  python scripts/publish_site.py preview [--port]  # site/ + 생성 data/ 를 합쳐 로컬 http 서버로 확인
  python scripts/publish_site.py deploy            # export 후 Cloudflare Pages 로 올림
  python scripts/publish_site.py deploy --skip-export  # 이미 만든 data/ 그대로 올림

기준일은 기본으로 DB 의 마지막 거래일(daily_price MAX(trade_date)). --date 로 지정 가능.
Airflow kospi_daily 의 export_json → publish 와 같은 함수를 부른다.
"""
from __future__ import annotations

import argparse
import datetime as dt
import functools
import http.server
import json
import logging
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from kchart.config import settings  # noqa: E402
from kchart.db import connect  # noqa: E402

log = logging.getLogger("publish_site")
SITE_DIR = ROOT / "site"


def last_trade_date(conn, upto: dt.date | None) -> dt.date:
    with conn.cursor() as cur:
        cur.execute("SELECT MAX(trade_date) AS d FROM daily_price WHERE trade_date <= %s",
                    (upto or dt.date.today(),))
        d = cur.fetchone()["d"]
    if not d:
        raise SystemExit("daily_price 가 비어 있습니다. 먼저 make validate 로 시세를 적재하세요.")
    return d


def data_dir() -> Path:
    return Path(settings().out_dir) / "site" / "data"


def do_export(date: dt.date | None) -> dt.date:
    from kchart.export import export_all
    conn = connect()
    try:
        as_of = last_trade_date(conn, date)
        out = export_all(conn, as_of)
    finally:
        conn.close()
    summary = json.loads((data_dir() / "summary.json").read_text())
    with_comment = sum(1 for c in summary.get("changes", []) if c.get("headline"))
    print(f"내보내기 완료: 기준일 {as_of}, 종목 {out['stocks']}개, 오늘 변화 {out['changes']}건"
          f"(해설 붙은 것 {with_comment}건) → {out['path']}")
    print(f"코스피 지수: {out['index_days']}거래일" if out.get("index_days")
          else "코스피 지수: 없음(index.json 생략). market_index_daily 가 비었거나 sql/003 미적용인지 확인하세요.")
    if out["stocks"] == 0:
        raise SystemExit("내보낸 종목이 0개입니다. stock_master·daily_price 를 확인하세요.")
    return as_of


def current_asof() -> dt.date:
    f = data_dir() / "summary.json"
    if not f.exists():
        raise SystemExit(f"{f} 없음: 먼저 export 를 실행하세요.")
    return dt.date.fromisoformat(json.loads(f.read_text())["asof"][:10])


def do_preview(port: int) -> None:
    from kchart.deploy.publish import _assemble
    dest = Path(settings().out_dir) / "preview"
    if dest.exists():
        shutil.rmtree(dest)
    _assemble(SITE_DIR, data_dir(), dest)
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(dest))
    print(f"미리보기: http://localhost:{port}  (기준일 {current_asof()}, 끝내려면 Ctrl+C)")
    with http.server.ThreadingHTTPServer(("0.0.0.0", port), handler) as srv:
        try:
            srv.serve_forever()
        except KeyboardInterrupt:
            pass


def do_deploy(skip_export: bool, date: dt.date | None) -> None:
    import os
    from kchart.deploy.publish import publish
    missing = [k for k in ("CLOUDFLARE_API_TOKEN", "CLOUDFLARE_ACCOUNT_ID", "CF_PAGES_PROJECT")
               if not os.environ.get(k)]
    if os.environ.get("DEPLOY_TARGET", "cloudflare").lower() == "cloudflare" and missing:
        raise SystemExit(f".env 에 {', '.join(missing)} 값이 비어 있습니다(README '정적 사이트 배포' 참고).")
    as_of = current_asof() if skip_export else do_export(date)
    res = publish(as_of, SITE_DIR)
    if not res.get("published"):
        raise SystemExit("배포가 건너뛰어졌습니다. 위 경고를 확인하세요.")
    project = res.get("project")
    print(f"배포 완료: {res.get('url')}")
    if project:
        print(f"본 주소: https://{project}.pages.dev (반영까지 1~2분)")


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("export")
    e.add_argument("--date", type=dt.date.fromisoformat)
    p = sub.add_parser("preview")
    p.add_argument("--port", type=int, default=8000)
    d = sub.add_parser("deploy")
    d.add_argument("--date", type=dt.date.fromisoformat)
    d.add_argument("--skip-export", action="store_true")
    a = ap.parse_args()
    if a.cmd == "export":
        do_export(a.date)
    elif a.cmd == "preview":
        do_preview(a.port)
    else:
        do_deploy(a.skip_export, a.date)
    return 0


if __name__ == "__main__":
    sys.exit(main())
