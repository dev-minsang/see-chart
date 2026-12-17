"""해설 모델 비교: 백필 데이터(Sonnet 5.5 배치 결과)와 같은 입력을 다른 모델에 넣어 본다.

    python scripts/compare_models.py --models z-ai/glm-5.3:free nvidia/nemotron-3-ultra-550b-a55b:free --n 20

- 입력: out/commentary_backfill/dataset.jsonl (collect 가 만든 것). 국면·이벤트·패턴 종류가 고르게 섞이도록 뽑는다.
- 모델 이름: 'gemini-...' Gemini, 'claude-...' Claude, 'groq:모델' 'mistral:모델' 'openrouter:모델'(접두어 없고 '/' 있으면 OpenRouter).
- 비교 기준은 '첫 시도 검증 통과율'. 재시도 없이 한 번씩만 불러서 무료 한도(OpenRouter 하루 50회)를 아낀다.
- 결과: out/model_compare/{날짜시각}/results.jsonl, report.md (같은 입력의 Sonnet 문장과 나란히)
"""
from __future__ import annotations

import argparse
import collections
import datetime as dt
import json
import random
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from chartlab.commentary import (  # noqa: E402
    COMPAT, SYSTEM_PROMPT, ClaudeClient, CompatClient, GeminiClient, QuotaExceeded, user_prompt, verify,
)

DATASET = ROOT / "out" / "commentary_backfill" / "dataset.jsonl"


def client_for(model: str):
    if model.startswith("gemini"):
        return GeminiClient(model=model)
    if model.startswith("claude"):
        return ClaudeClient(model=model)
    prov, _, name = model.partition(":")
    if prov in COMPAT:  # groq:openai/gpt-oss-120b, mistral:mistral-large-latest, openrouter:z-ai/glm-5.3:free
        return CompatClient(provider=prov, model=name or None)
    return CompatClient(provider="openrouter", model=model)


def kind(inp: dict) -> str:
    """표본 층: 국면 변경 / 패턴 완성 / 기타"""
    g = inp.get("국면") or {}
    if g.get("이전") and g.get("이전") != g.get("현재"):
        return f"국면:{g.get('현재')}"
    if inp.get("패턴"):
        return "패턴"
    return "기타"


def sample(rows: list[dict], n: int, seed: int) -> list[dict]:
    rows = [r for r in rows if not r["errors"]]  # 기준 문장이 통과한 것만
    by = collections.defaultdict(list)
    for r in rows:
        by[kind(r["input"])].append(r)
    rnd = random.Random(seed)
    for v in by.values():
        rnd.shuffle(v)
    out, keys = [], sorted(by)
    while len(out) < n and any(by.values()):
        for k in keys:
            if by[k] and len(out) < n:
                out.append(by[k].pop())
    return out


def main() -> None:
    import logging
    logging.basicConfig(level=logging.WARNING, format="%(asctime)s %(message)s")
    ap = argparse.ArgumentParser()
    ap.add_argument("--models", nargs="+", required=True)
    ap.add_argument("--n", type=int, default=20)
    ap.add_argument("--seed", type=int, default=7)
    a = ap.parse_args()
    if not DATASET.exists():
        sys.exit(f"{DATASET} 가 없습니다. make commentary-collect 를 먼저 하세요.")
    rows = [json.loads(x) for x in DATASET.read_text().splitlines() if x.strip()]
    picks = sample(rows, a.n, a.seed)
    out_dir = ROOT / "out" / "model_compare" / dt.datetime.now().strftime("%Y%m%d_%H%M")
    out_dir.mkdir(parents=True, exist_ok=True)
    res: dict[str, list[dict]] = {}
    with (out_dir / "results.jsonl").open("w") as f:
        for m in a.models:
            c = client_for(m)
            print(f"{m}: 분당 {getattr(c, "rpm", 60)}회 간격으로 호출(20건이면 약 {20 // getattr(c, "rpm", 60) + 1}분)", flush=True)
            res[m] = []
            for i, r in enumerate(picks, 1):
                t0 = time.monotonic()
                try:
                    o = c.generate(SYSTEM_PROMPT, user_prompt(r["input"]))
                    errs = verify(o, r["input"])
                except QuotaExceeded as e:
                    print(f"{m}: 한도 도달 또는 키 오류({i - 1}건에서 멈춤) {str(e)[:160]}")
                    break
                except Exception as e:  # noqa: BLE001
                    o, errs = {}, [f"호출 오류 {e!r}"[:200]]
                if not o and not errs:
                    errs = ["빈 응답"]
                rec = {"model": m, "id": r["id"], "output": o, "errors": errs, "sec": round(time.monotonic() - t0, 1)}
                res[m].append(rec)
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
                print(f"{m} {i}/{len(picks)} {'OK' if not errs else errs[:2]}", flush=True)

    base = {r["id"]: r for r in picks}
    lines = [f"# 해설 모델 비교 ({dt.date.today()})", "",
             f"기준: Sonnet 5.5 배치 결과(검증 통과) {len(picks)}건, 첫 시도만.", "",
             "| 모델 | 호출 | 첫 시도 통과 | 통과율 | 평균 초 |", "|---|---|---|---|---|"]
    for m, rs in res.items():
        ok = sum(not r["errors"] for r in rs)
        sec = sum(r["sec"] for r in rs) / len(rs) if rs else 0
        lines.append(f"| {m} | {len(rs)} | {ok} | {ok / len(rs):.0%} | {sec:.1f} |" if rs else f"| {m} | 0 | - | - | - |")
    lines.append("")
    errc = collections.Counter(e.split("'")[0].strip() for rs in res.values() for r in rs for e in r["errors"])
    if errc:
        lines += ["## 실패 사유", ""] + [f"- {k}: {v}" for k, v in errc.most_common()] + [""]
    lines += ["## 문장 비교", ""]
    for pid, b in base.items():
        lines += [f"### {pid}", "", f"- **Sonnet 5.5**: {b['output'].get('title')} / {b['output'].get('body')}"]
        for m, rs in res.items():
            r = next((x for x in rs if x["id"] == pid), None)
            if r:
                tag = "" if not r["errors"] else f" ❌ {r['errors']}"
                lines.append(f"- **{m}**: {r['output'].get('title')} / {r['output'].get('body')}{tag}")
        lines.append("")
    (out_dir / "report.md").write_text("\n".join(lines))
    print("\n".join(lines[:6 + len(res)]))
    print(f"\n리포트: {out_dir / 'report.md'}")


if __name__ == "__main__":
    main()
