"""과거 해설 백필: 국면 전환·패턴 완성 이벤트를 Claude Message Batches로 한 번에 생성한다.

Max 구독의 월 API 크레딧이 소멸하기 전에 고품질 해설(기본 Opus 5.5)을 확보하는 용도.
결과는 daily_commentary 에 넣고, 입력·출력·검증 결과를 JSONL로도 남겨 나중에 싼 모델 비교의 기준 데이터로 쓴다.

전제: local_validate.py 로 daily_price, daily_regime, daily_tag 가 채워져 있을 것.

    export MARIADB_PORT=3307 MARIADB_PASSWORD=kcpw ANTHROPIC_API_KEY=...
    python scripts/commentary_backfill.py plan   --budget 80          # 패턴 재계산 + 대상 집계 + 시험 5건으로 단가 측정, 돈 거의 안 씀
    python scripts/commentary_backfill.py submit --budget 80          # 최근 날짜부터 예산만큼 배치 제출 (Batches 50% 할인)
    python scripts/commentary_backfill.py collect                      # 끝난 배치 결과를 검증해 DB·JSONL 저장 (다시 실행해도 안전)

상태 파일: out/commentary_backfill/state.json, 데이터: out/commentary_backfill/dataset.jsonl

모델 비교용 전체 백필(이미 해설이 있는 날짜도 다시 생성):
    LLM_CLAUDE_MODEL=claude-haiku-5-5 python scripts/commentary_backfill.py plan --run haiku --all --start 2020-01-02
  - 상태·데이터는 out/commentary_backfill_haiku/ 에 따로 쌓인다.
  - DB 에는 LLM 해설이 아직 없는 (날짜, 종목)만 넣는다. 기존(Sonnet) 해설은 덮어쓰지 않는다.
  - 비교: python scripts/compare_datasets.py out/commentary_backfill/dataset.jsonl out/commentary_backfill_haiku/dataset.jsonl
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import logging
import os
import sys
import time
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import anthropic  # noqa: E402

from chartlab.commentary import (  # noqa: E402
    OUTPUT_SCHEMA, SYSTEM_PROMPT, Commentary, input_hash, template_text, user_prompt, verify,
)
from kchart import commentary as kc  # noqa: E402
from kchart import patterns  # noqa: E402
from kchart.db import connect, upsert  # noqa: E402

log = logging.getLogger("commentary_backfill")
OUT = ROOT / "out" / "commentary_backfill"
STATE = OUT / "state.json"
DATASET = OUT / "dataset.jsonl"

MODEL = os.getenv("LLM_CLAUDE_MODEL", "claude-opus-5-5")
EFFORT = os.getenv("LLM_CLAUDE_EFFORT", "medium")
# 100만 토큰당 표준 단가 (입력, 출력). Batches 는 이 값의 50%
PRICE = {"claude-opus-5-5": (4.0, 20.0), "claude-sonnet-5-5": (2.0, 10.0), "claude-haiku-5-5": (0.10, 0.50)}


def params(inp: dict) -> dict:
    return dict(
        model=MODEL, max_tokens=4000, system=SYSTEM_PROMPT,
        messages=[{"role": "user", "content": user_prompt(inp)}],
        output_config={"effort": EFFORT,
                       "format": {"type": "json_schema", "schema": dict(OUTPUT_SCHEMA, additionalProperties=False)}},
    )


def custom_id(inp: dict) -> str:
    return f"{inp['기준일']}_{inp['종목']['코드']}"


# ------------------------------------------------------------------ 대상
def event_dates(conn, start: dt.date, end: dt.date) -> dict[dt.date, set[str]]:
    out: dict[dt.date, set[str]] = defaultdict(set)
    with conn.cursor() as cur:
        cur.execute(
            """SELECT trade_date, ticker FROM (
                 SELECT trade_date, ticker, regime,
                        LAG(regime) OVER (PARTITION BY ticker ORDER BY trade_date) AS prev
                   FROM daily_regime WHERE trade_date BETWEEN %s AND %s) x
                WHERE prev IS NOT NULL AND regime <> prev AND regime <> 'NA'""",
            (start - dt.timedelta(days=10), end))
        for r in cur.fetchall():
            if r["trade_date"] >= start:
                out[r["trade_date"]].add(r["ticker"])
        cur.execute("SELECT status_date, ticker FROM pattern_track WHERE status = 'CONFIRMED'"
                    " AND status_date BETWEEN %s AND %s", (start, end))
        for r in cur.fetchall():
            out[r["status_date"]].add(r["ticker"])
    return out


def llm_done(conn, start: dt.date, end: dt.date) -> set:
    with conn.cursor() as cur:
        cur.execute("SELECT trade_date, ticker FROM daily_commentary WHERE source = 'llm'"
                    " AND trade_date BETWEEN %s AND %s", (start, end))
        return {(r["trade_date"], r["ticker"]) for r in cur.fetchall()}


def build_inputs(conn, start: dt.date, end: dt.date, include_done: bool = False) -> list[dict]:
    """최근 날짜부터. 이미 LLM 해설이 있는 (날짜, 종목)은 뺀다(include_done 이면 포함: 모델 비교용)."""
    have = set() if include_done else llm_done(conn, start, end)
    inputs = []
    for d, tickers in sorted(event_dates(conn, start, end).items(), reverse=True):
        todo = sorted(t for t in tickers if (d, t) not in have)
        inputs += kc._fetch_inputs(conn, d, todo)
    return inputs


# ------------------------------------------------------------------ 단가 측정
def pilot(client, inputs: list[dict], n: int = 5) -> dict:
    """표준 요금으로 n건 실제 호출해 건당 토큰(생각 토큰 포함)을 잰다."""
    tin = tout = ok = 0
    samples = []
    for inp in inputs[:n]:
        r = client.messages.create(**params(inp))
        tin += r.usage.input_tokens
        tout += r.usage.output_tokens
        text = next((b.text for b in r.content if b.type == "text"), "")
        try:
            out = json.loads(text)
        except json.JSONDecodeError:
            out = {}
        errs = verify(out, inp)
        ok += not errs
        samples.append({"id": custom_id(inp), "out": out, "errors": errs})
    k = max(1, min(n, len(inputs)))
    pin, pout = PRICE.get(MODEL, (4.0, 20.0))
    per_item_batch = (tin / k * pin + tout / k * pout) / 1e6 * 0.5
    return {"avg_in": tin / k, "avg_out": tout / k, "pass": ok, "n": k,
            "usd_per_item_batch": per_item_batch, "samples": samples}


# ------------------------------------------------------------------ 명령
def load_state() -> dict:
    return json.loads(STATE.read_text()) if STATE.exists() else {"batches": [], "pilot": None}


def save_state(st: dict) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(st, ensure_ascii=False, indent=1, default=str))


def cmd_plan(a, conn, client) -> None:
    end = dt.date.fromisoformat(a.end) if a.end else None
    with conn.cursor() as cur:
        cur.execute("SELECT MAX(trade_date) d FROM daily_regime")
        end = end or cur.fetchone()["d"]
    if end is None:
        sys.exit("daily_regime 이 비어 있습니다. local_validate.py 로 먼저 판정하세요.")
    start = dt.date.fromisoformat(a.start) if a.start else end.replace(year=end.year - 3)
    if not a.skip_patterns:
        log.info("패턴 재계산(%s 기준 전체 이력)…", end)
        patterns.track_day(conn, end)
        conn.commit()
    inputs = build_inputs(conn, start, end, a.all)
    log.info("대상 %d건 (%s ~ %s)%s", len(inputs), start, end, " · 기존 해설 포함(비교용)" if a.all else "")
    if not inputs:
        return
    p = pilot(client, inputs)
    st = load_state()
    st.update(pilot=p, start=str(start), end=str(end), model=MODEL, effort=EFFORT, all=a.all)
    save_state(st)
    n_budget = int(a.budget / p["usd_per_item_batch"]) if p["usd_per_item_batch"] else len(inputs)
    print(json.dumps({k: v for k, v in p.items() if k != "samples"}, ensure_ascii=False, indent=1))
    print(f"\n모델 {MODEL} (effort {EFFORT}), 저장 위치 {OUT.relative_to(ROOT)}")
    print(f"시험 {p['n']}건 검증 통과 {p['pass']}건. 배치 단가 약 ${p['usd_per_item_batch']:.4f}/건")
    print(f"전체 {len(inputs)}건 예상 ${len(inputs) * p['usd_per_item_batch']:.1f}, "
          f"예산 ${a.budget}로 최근 {min(n_budget, len(inputs))}건 가능")
    print_samples(p)


def print_samples(p: dict) -> None:
    """실패한 시험 결과를 먼저 모두, 통과한 것은 1건만 보여 준다."""
    fails = [s for s in p["samples"] if s["errors"]]
    oks = [s for s in p["samples"] if not s["errors"]]
    for s in fails + oks[:1]:
        print("-", s["id"], s["out"].get("title"), "|", s["out"].get("body"), "|", s["errors"] or "OK")


def cmd_show(a, conn, client) -> None:
    st = load_state()
    if not st.get("pilot"):
        sys.exit("plan 결과가 없습니다.")
    print_samples(st["pilot"])


def cmd_submit(a, conn, client) -> None:
    st = load_state()
    if not st.get("pilot"):
        sys.exit("먼저 plan 을 실행하세요.")
    start, end = dt.date.fromisoformat(st["start"]), dt.date.fromisoformat(st["end"])
    if st.get("model") and st["model"] != MODEL:
        sys.exit(f"plan 은 {st['model']} 로 했는데 지금 LLM_CLAUDE_MODEL={MODEL} 입니다. 같은 모델로 실행하세요.")
    inputs = build_inputs(conn, start, end, st.get("all", False))
    pending = {cid for b in st["batches"] if not b.get("collected") for cid in b["ids"]}
    inputs = [i for i in inputs if custom_id(i) not in pending]
    n = min(len(inputs), int(a.budget / st["pilot"]["usd_per_item_batch"]))
    inputs = inputs[:n]
    if not inputs:
        print("제출할 대상이 없습니다.")
        return
    OUT.mkdir(parents=True, exist_ok=True)
    for i in range(0, len(inputs), 10000):
        chunk = inputs[i:i + 10000]
        b = client.messages.batches.create(
            requests=[{"custom_id": custom_id(x), "params": params(x)} for x in chunk])
        (OUT / f"inputs_{b.id}.json").write_text(json.dumps(chunk, ensure_ascii=False))
        st["batches"].append({"id": b.id, "ids": [custom_id(x) for x in chunk], "n": len(chunk),
                              "submitted": dt.datetime.now().isoformat(timespec="seconds")})
        save_state(st)
        log.info("배치 %s 제출: %d건", b.id, len(chunk))
    print(f"제출 {n}건, 예상 ${n * st['pilot']['usd_per_item_batch']:.1f}. 보통 1시간 안, 최대 24시간 뒤 collect 하세요.")


def _as_date(v):
    return v if isinstance(v, dt.date) else dt.date.fromisoformat(str(v)[:10])


def cmd_collect(a, conn, client) -> None:
    st = load_state()
    for b in st["batches"]:
        if b.get("collected"):
            continue
        info = client.messages.batches.retrieve(b["id"])
        if info.processing_status != "ended":
            print(f"{b['id']}: {info.processing_status} (처리 중 {info.request_counts.processing}건)")
            continue
        by_id = {custom_id(x): x for x in json.loads((OUT / f"inputs_{b['id']}.json").read_text())}
        rows, stats = [], defaultdict(int)
        with DATASET.open("a", encoding="utf-8") as f:
            for res in client.messages.batches.results(b["id"]):
                inp = by_id.get(res.custom_id)
                if inp is None:
                    continue
                out, usage = {}, None
                if res.result.type == "succeeded":
                    msg = res.result.message
                    usage = {"in": msg.usage.input_tokens, "out": msg.usage.output_tokens}
                    text = next((blk.text for blk in msg.content if blk.type == "text"), "")
                    try:
                        out = json.loads(text)
                    except json.JSONDecodeError:
                        out = {}
                errs = verify(out, inp) if out else [f"batch {res.result.type}"]
                if errs:  # 검증 실패는 템플릿으로 화면에 쓰고, 원문은 데이터셋에 남긴다
                    t = template_text(inp)
                    c = Commentary(inp["종목"]["코드"], inp["기준일"], t["title"], t["body"], "template",
                                   MODEL, 1, input_hash(inp), errs, inp)
                else:
                    c = Commentary(inp["종목"]["코드"], inp["기준일"], out["title"].strip(), out["body"].strip(),
                                   "llm", MODEL, 1, input_hash(inp), [], inp)
                stats[c.source] += 1
                r = c.to_row()
                rows.append([r[k] for k in kc.COLUMNS])
                f.write(json.dumps({"id": res.custom_id, "model": MODEL, "effort": EFFORT, "input": inp,
                                    "output": out, "errors": errs, "usage": usage}, ensure_ascii=False) + "\n")
        if st.get("all"):  # 비교용 전체 백필: 기존 LLM 해설은 덮어쓰지 않는다
            ds = [dt.date.fromisoformat(x[:10]) for x in b["ids"]]
            have = llm_done(conn, min(ds), max(ds))
            ki, kd = kc.COLUMNS.index("ticker"), kc.COLUMNS.index("trade_date")
            rows = [x for x in rows if (_as_date(x[kd]), x[ki]) not in have]
        upsert(conn, "daily_commentary", kc.COLUMNS, rows)
        conn.commit()
        b["collected"] = dt.datetime.now().isoformat(timespec="seconds")
        b["stats"] = dict(stats)
        save_state(st)
        print(f"{b['id']}: 결과 {sum(stats.values())}건 {dict(stats)}, DB 저장 {len(rows)}건"
              + (" (기존 LLM 해설은 보존)" if st.get("all") else ""))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["plan", "show", "submit", "collect"])
    ap.add_argument("--budget", type=float, default=80.0, help="USD, 배치 요금 기준")
    ap.add_argument("--start", help="기본: 마지막 판정일 3년 전")
    ap.add_argument("--end", help="기본: 마지막 판정일")
    ap.add_argument("--skip-patterns", action="store_true")
    ap.add_argument("--run", default="", help="별도 실행 이름(예: haiku). 상태·데이터를 out/commentary_backfill_<이름>/ 에 따로 둔다")
    ap.add_argument("--all", action="store_true", help="plan 전용: 이미 LLM 해설이 있는 날짜도 다시 생성(모델 비교용)")
    a = ap.parse_args()
    global OUT, STATE, DATASET
    if a.run:
        OUT = ROOT / "out" / f"commentary_backfill_{a.run}"
        STATE, DATASET = OUT / "state.json", OUT / "dataset.jsonl"
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    client = anthropic.Anthropic()
    conn = connect()
    try:
        {"plan": cmd_plan, "show": cmd_show, "submit": cmd_submit, "collect": cmd_collect}[a.cmd](a, conn, client)
    finally:
        conn.close()


if __name__ == "__main__":
    main()
