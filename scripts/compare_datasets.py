"""두 백필 결과(JSONL)를 같은 (날짜, 종목) 기준으로 비교한다. API 호출 없음.

    python scripts/compare_datasets.py out/commentary_backfill/dataset.jsonl out/commentary_backfill_haiku/dataset.jsonl

출력: 콘솔 요약 + out/model_compare/datasets_{A}_vs_{B}.md (지표 표 + 무작위 30건 문장 나란히)
"""
from __future__ import annotations

import argparse
import collections
import json
import random
import re
import statistics as stt
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from chartlab.commentary import extract_numbers  # noqa: E402


def load(path: Path) -> dict[str, dict]:
    rows = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            r = json.loads(line)
            rows[r["id"]] = r  # 같은 id 가 여러 번이면 마지막 것
    return rows


def kind(inp: dict) -> str:
    g = inp.get("국면") or {}
    if g.get("이전") and g.get("이전") != g.get("현재"):
        return "국면 변경"
    if any(p.get("상태") == "완성" for p in inp.get("패턴", [])):
        return "패턴 완성"
    return "기타"


def stats(rows: list[dict]) -> dict:
    ok = [r for r in rows if not r["errors"]]
    bodies = [r["output"].get("body", "") for r in ok]
    nums = [len(extract_numbers(b, set())[0]) for b in bodies]
    sents = [len([x for x in re.split(r"(?<=[.!?])\s+", b) if x.strip()]) for b in bodies]
    outs = [r["usage"]["out"] for r in rows if r.get("usage")]
    errc = collections.Counter(e.split("'")[0].strip() for r in rows for e in r["errors"])
    return {
        "건수": len(rows),
        "검증 통과율": f"{len(ok) / len(rows):.1%}" if rows else "-",
        "본문 평균 글자": round(stt.mean(len(b) for b in bodies)) if bodies else 0,
        "본문 평균 문장": round(stt.mean(sents), 2) if sents else 0,
        "인용 숫자 평균": round(stt.mean(nums), 2) if nums else 0,
        "출력 토큰 평균(생각 포함)": round(stt.mean(outs)) if outs else 0,
        "주요 실패": ", ".join(f"{k} {v}" for k, v in errc.most_common(3)) or "없음",
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("a", type=Path)
    ap.add_argument("b", type=Path)
    ap.add_argument("--n", type=int, default=30, help="나란히 볼 표본 수")
    ap.add_argument("--seed", type=int, default=7)
    x = ap.parse_args()
    for f in (x.a, x.b):
        if not f.exists():
            sys.exit(f"{f} 가 없습니다. 그 백필의 collect 를 먼저 하세요(예: NAME=haiku make commentary-collect). "
                     "배치가 아직 처리 중이면 끝난 뒤 다시 실행하세요.")
    A, B = load(x.a), load(x.b)
    common = sorted(set(A) & set(B))
    if not common:
        sys.exit("겹치는 (날짜, 종목)이 없습니다.")
    ma = next(iter(A.values()))["model"]
    mb = next(iter(B.values()))["model"]
    lines = [f"# 백필 비교: {ma} vs {mb}", "",
             f"겹치는 건수 {len(common):,} (A 전체 {len(A):,}, B 전체 {len(B):,})", ""]
    for label, ids in [("전체", common)] + [
            (k, [i for i in common if kind(A[i]["input"]) == k]) for k in ("국면 변경", "패턴 완성")]:
        if not ids:
            continue
        sa, sb = stats([A[i] for i in ids]), stats([B[i] for i in ids])
        lines += [f"## {label} ({len(ids):,}건)", "", f"| 지표 | {ma} | {mb} |", "|---|---|---|"]
        lines += [f"| {k} | {sa[k]} | {sb[k]} |" for k in sa] + [""]
    both = [i for i in common if not A[i]["errors"] and not B[i]["errors"]]
    pick = random.Random(x.seed).sample(both, min(x.n, len(both)))
    lines += [f"## 문장 비교 (둘 다 통과한 것 중 무작위 {len(pick)}건)", ""]
    for i in sorted(pick):
        lines += [f"### {i} · {A[i]['input']['종목']['이름']} · {kind(A[i]['input'])}", "",
                  f"- **{ma}**: {A[i]['output']['title']} / {A[i]['output']['body']}",
                  f"- **{mb}**: {B[i]['output']['title']} / {B[i]['output']['body']}", ""]
    out = ROOT / "out" / "model_compare" / f"datasets_{ma}_vs_{mb}.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines), encoding="utf-8")
    end = next(k for k, l in enumerate(lines) if l.startswith("## 국면") or l.startswith("## 문장"))
    print("\n".join(lines[:end]))
    print(f"리포트: {out}")


if __name__ == "__main__":
    main()
