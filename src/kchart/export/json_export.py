"""화면용 정적 JSON 생성 — 정적 사이트 스레드의 'JSON 스키마 v1'(docs/json-schema.md)에 맞춘다.

출력 (out_dir/site/data/)
  summary.json            홈: 분포, 국면 비중 흐름(breadth), 이벤트·패턴 개수, 오늘 변화 종목, 대표 해설
  patterns.json           패턴 탐색: 형성 중 + 최근 N거래일 안에 완성·무효
  stocks/index.json       전체 종목 화면·검색용 목록(국면 지속일, 52주 위치, 오늘 태그)
  stocks/{ticker}.json    종목 상세

임시 디렉터리에 만든 뒤 통째로 바꿔치기해, 배포 도중 반쯤 쓰인 파일이 나가지 않게 한다.
"""
from __future__ import annotations

import datetime as dt
import decimal
import json
import logging
import math
import shutil
from collections import defaultdict
from pathlib import Path

from ..config import settings

log = logging.getLogger(__name__)

SCHEMA_VER = 2                 # v2: breadth, 국면 지속일, 전체 종목 필드, 현재 국면 해설
BREADTH_DAYS = 60
INDEX_DAYS = 260        # 첫 화면 지수 차트: 최근 약 1년
REGIME_CODES = ("UP_STRONG", "UP_TURN", "RANGE", "DOWN_TURN", "DOWN_STRONG")
PATTERN_KEEP_DAYS = 5          # 완성·무효 패턴을 patterns.json 에 남기는 거래일 수
FEATURED_TOP_N = 50          # 첫 화면 예시 종목 후보: 시가총액 상위 n개
HISTORY_SEGMENTS = 12
HS_LABELS = ["왼쪽 어깨", "저점", "머리", "저점", "오른쪽 어깨"]
KST = dt.timezone(dt.timedelta(hours=9))


# ---------------------------------------------------------------- 공통 유틸
def _default(o):
    if isinstance(o, (dt.date, dt.datetime)):
        return o.isoformat()
    if isinstance(o, decimal.Decimal):
        return float(o)
    raise TypeError(type(o))


def _dump(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":"), default=_default,
                               allow_nan=False), encoding="utf-8")


def _f(v, nd: int | None = None):
    """Decimal/float → float(또는 None). NaN 금지."""
    if v is None:
        return None
    x = float(v)
    if math.isnan(x) or math.isinf(x):
        return None
    return round(x, nd) if nd is not None else x


def _won(v):
    x = _f(v)
    return None if x is None else int(round(x))


def _json_col(v):
    if v is None or isinstance(v, (dict, list)):
        return v
    return json.loads(v)


def _date(v):
    if v is None or isinstance(v, dt.date):
        return v
    return dt.date.fromisoformat(str(v)[:10])


def spark(values: list) -> list:
    """0~100 정규화(소수 1자리)."""
    xs = [_f(v) for v in values]
    vals = [x for x in xs if x is not None]
    if not vals:
        return []
    lo, hi = min(vals), max(vals)
    rng = (hi - lo) or 1.0
    return [None if x is None else round((x - lo) / rng * 100, 1) for x in xs]


def regime_history(rows: list[dict], limit: int = HISTORY_SEGMENTS) -> list[dict]:
    """일별 국면 → [{regime, start, end}] 최신순. 현재 구간 end=None."""
    segs: list[dict] = []
    for r in rows:
        if segs and segs[-1]["regime"] == r["regime"]:
            segs[-1]["_last"] = r["trade_date"]
        else:
            if segs:
                segs[-1]["end"] = segs[-1].pop("_last")
            segs.append({"regime": r["regime"], "start": r["trade_date"], "end": None,
                         "_last": r["trade_date"]})
    if segs:
        segs[-1].pop("_last")
    return list(reversed(segs))[:limit]


def run_days(regimes: list) -> int:
    """일별 국면 목록(오래된 순)에서 마지막 국면이 이어진 거래일 수. 비어 있거나 마지막이 None이면 0."""
    if not regimes or regimes[-1] is None:
        return 0
    n, cur = 0, regimes[-1]
    for r in reversed(regimes):
        if r != cur:
            break
        n += 1
    return n


def breadth_series(rows: list[dict]) -> list[dict]:
    """[{trade_date, regime, n}] → 날짜순 [{d, UP_STRONG: n, ...}]. 없는 국면은 0."""
    by_d: dict = {}
    for r in rows:
        if r["regime"] not in REGIME_CODES:
            continue
        day = by_d.setdefault(r["trade_date"], {k: 0 for k in REGIME_CODES})
        day[r["regime"]] += int(r["n"])
    return [{"d": d, **by_d[d]} for d in sorted(by_d)]


def pos52(close, lo, hi):
    """52주 저점~고점 사이 위치(0~100). 계산 불가면 None."""
    c, lo, hi = _f(close), _f(lo), _f(hi)
    if c is None or lo is None or hi is None or hi <= lo:
        return None
    return round(max(0.0, min(1.0, (c - lo) / (hi - lo))) * 100, 1)


def pattern_view(p: dict, close: float | None, dates: list[dt.date] | None = None) -> dict:
    """pattern_track.points(chartlab 형식: pivots/lines/metrics/evidence) → 화면 스키마 patterns[] 원소."""
    pts = _json_col(p["points"]) or {}
    lines_src = pts.get("lines") or {}
    metrics = pts.get("metrics") or {}
    pivots = pts.get("pivots") or []
    labels = HS_LABELS if p["pattern"] == "HEAD_SHOULDERS" and len(pivots) == 5 else None
    points = [{"d": pv.get("date"), "p": _won(pv.get("price")),
               "label": labels[i] if labels else ("고점" if pv.get("kind") == "H" else "저점")}
              for i, pv in enumerate(pivots)]
    last_day = p["status_date"] if p["status"] != "FORMING" else (dates[-1] if dates else p["end_date"])

    lines, neckline = [], None
    for name in ("neckline", "upper", "lower"):
        v = lines_src.get(name)
        if v is None:
            continue
        if isinstance(v, list) and len(v) == 2:
            a, b = v
            lines.append({"name": name, "from": {"d": a["date"], "p": _won(a["price"])},
                          "to": {"d": b["date"], "p": _won(b["price"])}})
            if name == "neckline":
                neckline = _won(b["price"])
        else:  # 수평 넥라인(쌍바닥·쌍봉): 첫 피벗부터 마지막 날까지
            neckline = _won(v)
            start = pivots[0]["date"] if pivots else p["start_date"]
            lines.append({"name": "neckline", "from": {"d": start, "p": neckline},
                          "to": {"d": last_day, "p": neckline}})

    breakout = None
    if p["status"] == "CONFIRMED":
        if p["pattern"] == "DOUBLE_BOTTOM":
            breakout = "UP"
        elif p["pattern"] in ("DOUBLE_TOP", "HEAD_SHOULDERS"):
            breakout = "DOWN"
        else:
            breakout = (pts.get("evidence") or {}).get("direction") or metrics.get("direction")

    days = None
    if dates:
        sd, ld = _date(p["start_date"]), _date(last_day)
        span = [d for d in dates if sd <= d <= ld]
        days = len(span) or None

    sub = metrics.get("subtype")
    return {
        "pattern": p["pattern"], "status": p["status"],
        "subtype": {"SYM": "SYMMETRIC", "ASC": "ASCENDING", "DESC": "DESCENDING"}.get(sub, sub),
        "start_date": p["start_date"], "status_date": p["status_date"], "days": days,
        "neckline": neckline,
        "neck_dist_pct": round((close - neckline) / neckline * 100, 1) if neckline and close else None,
        "breakout": breakout, "points": points, "lines": lines, "rule_ver": p["rule_ver"],
    }


def data_source() -> dict:
    """시세 출처 표기(화면 바닥글·차트 아래). 문구는 라이선스 검토 결론에 맞춰 환경변수로 바꾼다."""
    import os
    defaults = {
        "fsc": ("금융위원회, 공공데이터포털",
                "https://www.data.go.kr/data/15094808/openapi.do"),
        "naver": ("네이버 금융 (개발용)", None),
        "pykrx": ("한국거래소(KRX) (개발용)", None),
    }
    src = os.environ.get("KCHART_PRICE_SOURCE", "naver").lower()
    name, url = defaults.get(src, (src, None))
    return {
        "name": os.environ.get("KCHART_DATA_SOURCE_NAME") or name,
        "url": os.environ.get("KCHART_DATA_SOURCE_URL") or url,
        "note": os.environ.get("KCHART_DATA_SOURCE_NOTE") or None,
    }


# ---------------------------------------------------------------- 본체
def export_all(conn, as_of: dt.date, out_dir: Path | None = None, sample: bool = False) -> dict:
    s = settings()
    out_dir = Path(out_dir or s.out_dir)
    final = out_dir / "site" / "data"
    tmp = out_dir / "site" / f".data.tmp-{as_of:%Y%m%d}"
    if tmp.exists():
        shutil.rmtree(tmp)

    with conn.cursor() as cur:
        cur.execute("SELECT DISTINCT trade_date FROM daily_price WHERE trade_date <= %s"
                    " ORDER BY trade_date DESC LIMIT %s", (as_of, max(s.detail_days, 60)))
        tdays = sorted(r["trade_date"] for r in cur.fetchall())
        detail_days = tdays[-s.detail_days:]
        since = detail_days[0] if detail_days else as_of
        prev_day = tdays[-2] if len(tdays) >= 2 else None
        keep_from = tdays[-PATTERN_KEEP_DAYS] if len(tdays) >= PATTERN_KEEP_DAYS else since
        spark_from = tdays[-60] if len(tdays) >= 60 else since

        cur.execute("""
            SELECT m.ticker, m.name, m.market, m.marcap, o.close, o.change_pct, o.volume, o.is_halted,
                   r.regime, r.regime_since, r.candidate, r.ma20, r.ma60, r.ma120, r.atr14,
                   r.adx14, r.slope60, r.vol_ratio, r.rule_ver, pr.regime AS prev_regime
              FROM stock_master m
              JOIN daily_price o ON o.ticker = m.ticker AND o.trade_date = %s
              LEFT JOIN daily_regime r  ON r.ticker = m.ticker AND r.trade_date = %s
              LEFT JOIN daily_regime pr ON pr.ticker = m.ticker AND pr.trade_date = %s
             WHERE m.exclude_reason IS NULL AND m.is_active = 1
             ORDER BY m.ticker""", (as_of, as_of, prev_day))
        stocks = list(cur.fetchall())

        cur.execute("SELECT ticker, tag FROM daily_tag WHERE trade_date = %s", (as_of,))
        tags_today = defaultdict(list)
        for r in cur.fetchall():
            tags_today[r["ticker"]].append(r["tag"])

        cur.execute("""SELECT pattern_id, ticker, pattern, status, start_date, end_date, detected_date,
                              status_date, points, rule_ver
                         FROM pattern_track
                        WHERE status = 'FORMING' OR status_date >= %s""", (keep_from,))
        patterns = list(cur.fetchall())

        cur.execute("""SELECT ticker, title, body, source, input_json, verify_errors
                         FROM daily_commentary WHERE trade_date = %s""", (as_of,))
        comments = {r["ticker"]: r for r in cur.fetchall()}

        breadth_from = tdays[-BREADTH_DAYS] if len(tdays) >= BREADTH_DAYS else since
        cur.execute("""SELECT r.trade_date, r.regime, COUNT(*) AS n
                         FROM daily_regime r JOIN stock_master m ON m.ticker = r.ticker
                        WHERE m.exclude_reason IS NULL AND m.is_active = 1
                          AND r.trade_date BETWEEN %s AND %s
                        GROUP BY r.trade_date, r.regime""", (breadth_from, as_of))
        breadth = breadth_series(cur.fetchall())

        cur.execute("""SELECT ticker, close FROM daily_price
                        WHERE trade_date BETWEEN %s AND %s ORDER BY ticker, trade_date""", (spark_from, as_of))
        closes60 = defaultdict(list)
        for r in cur.fetchall():
            closes60[r["ticker"]].append(r["close"])

        try:   # 지수 테이블이 없거나 비어 있어도 나머지 내보내기는 계속한다
            cur.execute("""SELECT trade_date, close, change_pct FROM market_index_daily
                            WHERE index_name = 'KOSPI' AND trade_date <= %s
                            ORDER BY trade_date DESC LIMIT %s""", (as_of, INDEX_DAYS))
            index_rows = sorted(cur.fetchall(), key=lambda r: r["trade_date"])
        except Exception as e:     # noqa: BLE001 - 테이블이 아직 없을 수 있다(sql/003 미적용)
            log.warning("지수 조회 실패(index.json 생략): %s", e)
            index_rows = []

    rule_ver = next((st["rule_ver"] for st in stocks if st["rule_ver"]), None)
    head = {"schema_ver": SCHEMA_VER, "rule_ver": rule_ver, "asof": as_of, "data_source": data_source()}
    by_t = {st["ticker"]: st for st in stocks}
    pats_by_t = defaultdict(list)
    for p in patterns:
        if p["ticker"] in by_t:
            pats_by_t[p["ticker"]].append(p)

    def changed(st) -> bool:
        return bool(st["regime"] and st["prev_regime"] and st["regime"] != st["prev_regime"])

    def verified(c) -> bool:
        # 템플릿 대체본은 항상 검증 통과. LLM 본문은 검증 오류가 없을 때만
        return c["source"] != "llm" or _json_col(c["verify_errors"]) in (None, [], {})

    # ---- stocks/{ticker}.json
    latest_comment: dict[str, dict] = {}   # 종목별 현재 국면의 최근 검증 해설(첫 화면 예시용)
    pattern_index: dict[str, list] = defaultdict(list)
    ext: dict[str, dict] = {}       # 종목별 국면 지속일·52주 위치 (summary·index에 쓴다)
    with conn.cursor() as cur:
        for st in stocks:
            t = st["ticker"]
            cur.execute("""SELECT o.trade_date, o.open, o.high, o.low, o.close, o.volume,
                                  r.ma20, r.ma60, r.ma120, r.regime
                             FROM daily_price o
                             LEFT JOIN daily_regime r ON r.ticker = o.ticker AND r.trade_date = o.trade_date
                            WHERE o.ticker = %s AND o.trade_date BETWEEN %s AND %s
                            ORDER BY o.trade_date""", (t, since, as_of))
            rows = cur.fetchall()
            cur.execute("""SELECT trade_date, regime FROM daily_regime
                            WHERE ticker = %s AND trade_date <= %s ORDER BY trade_date""", (t, as_of))
            regime_rows = cur.fetchall()
            hist = regime_history(regime_rows)
            run = run_days([r["regime"] for r in regime_rows])
            run_start = hist[0]["start"] if hist else None
            cur.execute("""SELECT MAX(high) hi, MIN(low) lo FROM (
                             SELECT high, low FROM daily_price WHERE ticker = %s AND trade_date <= %s
                             ORDER BY trade_date DESC LIMIT 250) x""", (t, as_of))
            hl = cur.fetchone()

            dates = [r["trade_date"] for r in rows]
            close = _f(st["close"])
            pviews = [pattern_view(p, close, dates) for p in pats_by_t[t]]
            for p, v in zip(pats_by_t[t], pviews):
                sd, ld = _date(p["start_date"]), _date(v["status_date"])
                cs = [r["close"] for r in rows
                      if r["trade_date"] >= sd and (v["status"] == "FORMING" or r["trade_date"] <= ld)]
                pattern_index[p["pattern"]].append({
                    "ticker": t, "name": st["name"], "status": v["status"], "status_date": v["status_date"],
                    "today": _date(v["status_date"]) == as_of, "subtype": v["subtype"],
                    "neck_dist_pct": v["neck_dist_pct"] if p["pattern"] != "TRIANGLE" else None,
                    "days": v["days"], "regime": st["regime"] or "NA", "prev_regime": st["prev_regime"],
                    "spark": spark(cs),
                })

            # 해설: 오늘 것이 없으면 현재 국면이 시작된 뒤 가장 최근의 검증된 해설
            c, c_date = comments.get(t), as_of
            if not (c and verified(c)) and run_start:
                cur.execute("""SELECT trade_date, title, body, source, input_json, verify_errors
                                 FROM daily_commentary WHERE ticker = %s AND trade_date BETWEEN %s AND %s
                                ORDER BY trade_date DESC LIMIT 5""", (t, run_start, as_of))
                c = next((x for x in cur.fetchall() if verified(x)), None)
                c_date = c["trade_date"] if c else None
            if c and verified(c):
                latest_comment[t] = c
            ext[t] = {"d": run or None, "days": run or None, "s": run_start,
                      "p52": pos52(st["close"], hl["lo"], hl["hi"])}
            atr = _f(st["atr14"])
            _dump(tmp / "stocks" / f"{t}.json", {
                **head, "sample": sample, "ticker": t, "name": st["name"], "market": st["market"],
                "last": {"close": _won(st["close"]), "chg_pct": _f(st["change_pct"], 2),
                         "volume": st["volume"]},
                "regime": {"code": st["regime"] or "NA", "prev": st["prev_regime"],
                           "since": st["regime_since"], "candidate": st["candidate"],
                           "changed_today": changed(st), "days": run or None},
                "tags_today": sorted(tags_today.get(t, [])),
                "patterns": pviews,
                "indicators": {
                    "ma20": _won(st["ma20"]), "ma60": _won(st["ma60"]), "ma120": _won(st["ma120"]),
                    "atr14": _f(atr, 1), "atr_pct": round(atr / close * 100, 2) if atr and close else None,
                    "adx14": _f(st["adx14"], 1), "slope60": _f(st["slope60"], 2),
                    "vol_ratio": _f(st["vol_ratio"], 2), "hi250": _won(hl["hi"]), "lo250": _won(hl["lo"]),
                },
                "commentary": None if not c or not verified(c) else {
                    "date": c_date, "today": c_date == as_of, "title": c["title"], "body": c["body"],
                    "facts": _json_col(c["input_json"]),
                    "source": "llm" if c["source"] == "llm" else "template", "verified": True,
                },
                "regime_history": hist,
                "series": {
                    "d": dates,
                    "o": [_won(r["open"]) for r in rows], "h": [_won(r["high"]) for r in rows],
                    "l": [_won(r["low"]) for r in rows], "c": [_won(r["close"]) for r in rows],
                    "v": [r["volume"] for r in rows],
                    "ma20": [_won(r["ma20"]) for r in rows], "ma60": [_won(r["ma60"]) for r in rows],
                    "ma120": [_won(r["ma120"]) for r in rows],
                    "regime": [r["regime"] for r in rows],
                },
            })

    # ---- summary.json
    regime_counts, tag_counts = defaultdict(int), defaultdict(int)
    pattern_counts: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for st in stocks:
        regime_counts[st["regime"] or "NA"] += 1
        for t in tags_today.get(st["ticker"], []):
            tag_counts[t] += 1
    for p in patterns:
        if p["ticker"] in by_t and (p["status"] == "FORMING" or p["status_date"] == as_of):
            pattern_counts[p["pattern"]][p["status"]] += 1

    changes = []
    for st in stocks:
        t = st["ticker"]
        pat_today = [{"pattern": p["pattern"], "status": p["status"]}
                     for p in pats_by_t[t] if p["status_date"] == as_of]
        if not (changed(st) or tags_today.get(t) or pat_today):
            continue
        c = comments.get(t)
        ex = ext.get(t, {})
        changes.append({
            "ticker": t, "name": st["name"], "regime": st["regime"] or "NA",
            "prev_regime": st["prev_regime"], "chg_pct": _f(st["change_pct"], 2), "close": _won(st["close"]),
            "tags": sorted(tags_today.get(t, [])), "patterns": pat_today,
            "spark60": spark(closes60.get(t, [])),
            "headline": c["title"] if c and verified(c) else None,
            "changed": changed(st), "days": ex.get("days"),
        })
    changes.sort(key=lambda x: (not changed(by_t[x["ticker"]]), -abs(x["chg_pct"] or 0)))

    # 첫 화면 예시 종목: 시가총액 상위 종목 중 현재 국면의 검증된 해설이 있는 첫 종목.
    # (등락폭 큰 '바뀐 종목'을 고르면 매일 급등 소형주가 걸려 추천처럼 읽히므로 쓰지 않는다)
    featured = None
    for st in sorted(stocks, key=lambda x: -(x.get("marcap") or 0))[:FEATURED_TOP_N]:
        c = latest_comment.get(st["ticker"])
        if c and st["regime"]:
            featured = {"ticker": st["ticker"], "name": st["name"], "title": c["title"], "body": c["body"]}
            break

    if index_rows:
        _dump(tmp / "index.json", {
            "schema_ver": SCHEMA_VER, "asof": index_rows[-1]["trade_date"], "name": "코스피",
            "data_source": data_source(),
            "d": [r["trade_date"] for r in index_rows],
            "c": [_f(r["close"], 2) for r in index_rows],
            "chg": _f(index_rows[-1]["change_pct"], 2)})
    _dump(tmp / "summary.json", {
        **head, "generated_at": dt.datetime.now(KST).isoformat(timespec="seconds"), "sample": sample,
        "universe": sum(1 for st in stocks if (st["regime"] or "NA") != "NA"),
        "regime_changed": sum(1 for st in stocks if changed(st)),
        "regime_counts": dict(regime_counts), "tag_counts": dict(tag_counts),
        "pattern_counts": {k: dict(v) for k, v in pattern_counts.items()},
        "breadth": breadth, "changes": changes, "featured": featured,
    })

    # ---- stocks/index.json
    _dump(tmp / "stocks" / "index.json", {
        "schema_ver": SCHEMA_VER, "asof": as_of,
        # t 코드, n 이름, r 국면, c 등락률, cl 종가, d 국면 지속 거래일, s 국면 시작일,
        # p52 52주 저점~고점 위치(0~100), mc 시가총액(억 원), tg 오늘 태그
        "stocks": [{"t": st["ticker"], "n": st["name"], "r": st["regime"] or "NA",
                    "c": _f(st["change_pct"], 2), "cl": _won(st["close"]),
                    **{k: ext.get(st["ticker"], {}).get(k) for k in ("d", "s", "p52")},
                    "mc": round(st["marcap"] / 1e8) if st.get("marcap") else None,
                    "tg": sorted(tags_today.get(st["ticker"], []))} for st in stocks],
    })

    # ---- patterns.json
    order = {"CONFIRMED": 0, "FORMING": 1, "INVALID": 2}
    for lst in pattern_index.values():
        lst.sort(key=lambda x: (not x["today"], order[x["status"]], x["ticker"]))
    _dump(tmp / "patterns.json", {**head, "patterns": {
        k: pattern_index.get(k, []) for k in ("DOUBLE_BOTTOM", "DOUBLE_TOP", "HEAD_SHOULDERS", "TRIANGLE")}})

    if final.exists():
        old = final.with_name(".data.old")
        if old.exists():
            shutil.rmtree(old)
        final.rename(old)
        tmp.rename(final)
        shutil.rmtree(old)
    else:
        tmp.rename(final)
    log.info("JSON 생성: %s종목, 기준일 %s", len(stocks), as_of)
    return {"stocks": len(stocks), "patterns": len(patterns), "changes": len(changes), "path": str(final),
            "index_days": len(index_rows)}
