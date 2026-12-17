"""LLM 해설 생성 (분류 정의서 v0.1 'LLM 해설 규칙').

1. 대상 선정: 그날 국면이 바뀌었거나 패턴이 완성된 종목만 (select_targets).
2. 입력: 계산된 값만 담은 JSON 하나 (build_input). 차트 이미지·뉴스 없음.
3. 생성: Claude Haiku 5.5(콘솔 크레딧) 또는 Gemini 3.8 Flash 무료 구간, JSON 출력 강제 (make_client).
4. 검증: 본문·제목의 모든 숫자가 입력 JSON 값과 맞는지, 금지어·길이 (verify).
   실패하면 오류를 알려주고 재생성, 그래도 실패하면 템플릿 문장 (template_text).
"""
from __future__ import annotations

import hashlib
import logging
import json
import os
import re
import time
from dataclasses import dataclass, field
from typing import Iterable, Protocol

log = logging.getLogger(__name__)

REGIME_KO = {
    "UP_STRONG": "대세 상승", "UP_TURN": "상승 전환", "RANGE": "횡보",
    "DOWN_TURN": "하락 전환", "DOWN_STRONG": "대세 하락", "NA": "데이터 부족",
}
TAG_KO = {
    "SURGE": "급등", "PLUNGE": "급락", "VOL_SPIKE": "거래량 폭증", "HIGH_52W": "52주 신고가",
    "LOW_52W": "52주 신저가", "BOX_BREAK": "박스권 돌파", "PULLBACK": "눌림목", "REBOUND": "기술적 반등",
}
PATTERN_KO = {"DOUBLE_BOTTOM": "쌍바닥", "DOUBLE_TOP": "쌍봉", "HEAD_SHOULDERS": "헤드앤숄더", "TRIANGLE": "삼각수렴"}
STATUS_KO = {"FORMING": "형성 중", "CONFIRMED": "완성", "INVALID": "무효"}

# 예측·추천으로 읽힐 표현. 정의서: 매수·매도·목표가·전망 금지. 검증 단계에서 늘린다.
BANNED = ["매수", "매도", "목표가", "전망", "추천", "유망", "기대", "예상", "상승할", "하락할",
          "오를 것", "내릴 것", "반등할", "수익", "손절", "기회", "확실", "급등주", "투자하",
          # p0.2: 패턴 완성을 '신호'로 읽히게 하는 표현
          "신호", "여력", "바닥을 확인", "바닥 확인", "천장을 확인", "추세 반전", "저점 매수", "고점 매도",
          "진입", "청산", "비중", "주목", "유효"]
TITLE_MAX = 40
SENT_MIN, SENT_MAX = 2, 3

# 지표 이름 속 숫자는 인용 숫자로 세지 않는다 (MA20, 60일선, 52주 신고가, ATR(14) 등)
_NAME_NUM = re.compile(
    r"(MA|EMA)\s?\d+|(ATR|ADX)\s*\(\s*\d+\s*\)|(ATR|ADX)14|\d+\s*일\s*(이동\s*평균선?|이평선?|선|평균)|52\s*주"
    # 지표 계산 기간(5·14·20·60·120·250일)은 '60일 추세 기울기'처럼 어떤 말이 붙어도 이름으로 본다
    r"|(?<![\d.,])(5|14|20|60|120|250)\s*일(?!\s*(?:전|후|동안|연속|째|만에))"
    # '이격도20', '기울기60'처럼 지표 이름에 붙은 기간
    r"|(?<=[가-힣A-Za-z])(5|14|20|60|120|250)(?![\d.,])"
)
_DATE_ISO = re.compile(r"(\d{4})[-./](\d{1,2})[-./](\d{1,2})")
_DATE_KO = re.compile(r"(?:(\d{4})\s*년\s*)?(\d{1,2})\s*월\s*(\d{1,2})\s*일")
_NUM = re.compile(r"[-+−]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?")


# ------------------------------------------------------------------ 대상 선정
def select_targets(regimes: Iterable[dict], pattern_rows_today: Iterable[dict]) -> set[str]:
    """regimes: {'ticker','regime','prev_regime'} (전날 대비), pattern_rows_today: patterns.status_on() 결과."""
    out = {r["ticker"] for r in regimes if r.get("prev_regime") and r["regime"] != r["prev_regime"]}
    out |= {r["ticker"] for r in pattern_rows_today if r["status"] == "CONFIRMED"}
    return out


# ------------------------------------------------------------------ 입력 JSON
def _num(v, nd):
    if v is None:
        return None
    v = round(float(v), nd)
    return int(v) if nd == 0 else v


def _price(v):
    # 1,000원 이상은 원 단위 정수, 미만은 소수 2자리
    return None if v is None else _num(v, 0 if abs(v) >= 1000 else 2)


def build_input(*, ticker: str, name: str, trade_date: str, regime: str, prev_regime: str | None,
                regime_since: str | None, indicators: dict, tags: list[dict] | None = None,
                patterns: list[dict] | None = None) -> dict:
    """해설 입력 JSON. 여기에 있는 숫자만 LLM이 인용할 수 있다.

    indicators: close, change_pct, ma20, ma60, ma120, atr14, atr_pct, adx14, slope60, vol_ratio, dist_ma20_atr
    tags: [{'tag': 'SURGE', 'evidence': {...}}]   (daily_tag 행)
    patterns: patterns.to_rows() 행 중 오늘 상태가 바뀐 것
    """
    ind = indicators
    data = {
        "종목": {"코드": ticker, "이름": name},
        "기준일": trade_date,
        "국면": {"현재": REGIME_KO.get(regime, regime),
                "이전": REGIME_KO.get(prev_regime, prev_regime) if prev_regime else None,
                "현재_국면_시작일": regime_since},
        "지표": {
            "종가": _price(ind.get("close")),
            "등락률_pct": _num(ind.get("change_pct"), 1),
            "MA20": _price(ind.get("ma20")), "MA60": _price(ind.get("ma60")), "MA120": _price(ind.get("ma120")),
            "ATR14": _price(ind.get("atr14")),
            "ATR_pct": _num(ind.get("atr_pct"), 1),
            "ADX14": _num(ind.get("adx14"), 1),
            "기울기60_ATR배": _num(ind.get("slope60"), 2),
            "거래량비": _num(ind.get("vol_ratio"), 1),
            "이격도20_ATR배": _num(ind.get("dist_ma20_atr"), 1),
        },
        "이벤트": [],
        "패턴": [],
    }
    for t in tags or []:
        ev = {k: (_num(v, 2) if isinstance(v, (int, float)) else v) for k, v in (t.get("evidence") or {}).items()}
        data["이벤트"].append({"이름": TAG_KO.get(t["tag"], t["tag"]), "근거": ev})
    for p in patterns or []:
        pts = p["points"]
        item = {
            "이름": PATTERN_KO.get(p["pattern"], p["pattern"]),
            "상태": STATUS_KO.get(p["status"], p["status"]),
            "시작일": p["start_date"], "상태일": p["status_date"],
            "형성_거래일수": _days(p),
        }
        lines = pts.get("lines", {})
        if isinstance(lines.get("neckline"), (int, float)):
            item["넥라인"] = _price(lines["neckline"])
        ev = pts.get("evidence") or {}
        if ev.get("vol_ratio") is not None:
            item["완성일_거래량비"] = _num(ev["vol_ratio"], 1)
        if ev.get("direction"):
            item["돌파_방향"] = "상방" if ev["direction"] == "UP" else "하방"
        sub = pts.get("metrics", {}).get("subtype")
        if sub:
            item["유형"] = {"SYMMETRIC": "대칭", "ASCENDING": "상승형", "DESCENDING": "하락형"}[sub]
        data["패턴"].append(item)
    _drop_none(data)
    return data


def _days(p):
    import pandas as pd
    return int(len(pd.bdate_range(p["start_date"], p["end_date"])) - 1)


def _drop_none(d):
    if isinstance(d, dict):
        for k in [k for k, v in d.items() if v is None]:
            del d[k]
        for v in d.values():
            _drop_none(v)
    elif isinstance(d, list):
        for v in d:
            _drop_none(v)


def input_hash(inp: dict) -> str:
    return hashlib.sha256(json.dumps(inp, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:16]


# ------------------------------------------------------------------ 숫자 검증
def _walk_values(d):
    if isinstance(d, dict):
        for v in d.values():
            yield from _walk_values(v)
    elif isinstance(d, list):
        for v in d:
            yield from _walk_values(v)
    else:
        yield d


def allowed_values(inp: dict):
    nums, dates = set(), set()
    for v in _walk_values(inp):
        if isinstance(v, bool) or v is None:
            continue
        if isinstance(v, (int, float)):
            nums.add(float(v))
            nums.add(abs(float(v)))  # "3.2% 내렸다"처럼 부호를 말로 옮기는 경우
        elif isinstance(v, str):
            m = _DATE_ISO.fullmatch(v.strip())
            if m:
                dates.add((int(m[1]), int(m[2]), int(m[3])))
            else:
                for n in _NUM.findall(v):  # 문자열 안 숫자(종목 코드 등)
                    nums.add(_to_float(n))
    return nums, dates


def _to_float(s: str) -> float:
    return float(s.replace(",", "").replace("−", "-").replace("+", ""))


def _key_names(d) -> set[str]:
    """입력 JSON 키 중 숫자가 든 것(기울기60_ATR배, ATR14 등). 모델이 키 이름을 그대로 써도 숫자로 세지 않는다."""
    out = set()
    if isinstance(d, dict):
        for k, v in d.items():
            if re.search(r"\d", k):
                out.add(k)
            out |= _key_names(v)
    elif isinstance(d, list):
        for v in d:
            out |= _key_names(v)
    return out


def extract_numbers(text: str, names: Iterable[str] = ()):
    """(숫자 목록, 날짜 목록, 남은 문자열). 날짜와 지표 이름 속 숫자는 따로 뺀다."""
    dates = []
    t = text
    for nm in sorted(names, key=len, reverse=True):
        t = t.replace(nm, " ")
    for m in _DATE_ISO.finditer(t):
        dates.append((int(m[1]), int(m[2]), int(m[3])))
    t = _DATE_ISO.sub(" ", t)
    for m in _DATE_KO.finditer(t):
        dates.append((int(m[1]) if m[1] else None, int(m[2]), int(m[3])))
    t = _DATE_KO.sub(" ", t)
    t = _NAME_NUM.sub(" ", t)
    return [m for m in _NUM.findall(t)], dates, t


def _num_ok(token: str, allowed: set[float]) -> bool:
    x = _to_float(token)
    dec = len(token.split(".")[1]) if "." in token else 0
    tol = 0.5 * 10 ** (-dec) + 1e-9   # 글에 적힌 자릿수만큼 반올림 허용 (3.42 -> "3.4")
    return any(abs(abs(x) - abs(v)) <= tol for v in allowed)


def verify(out: dict, inp: dict) -> list[str]:
    errs = []
    title, body = (out.get("title") or "").strip(), (out.get("body") or "").strip()
    if not title or not body:
        return ["title/body 비어 있음"]
    if len(title) > TITLE_MAX:
        errs.append(f"제목 {len(title)}자 > {TITLE_MAX}자")
    n_sent = len([s for s in re.split(r"(?<=[.!?。])\s+", body) if s.strip()])
    if not (SENT_MIN <= n_sent <= SENT_MAX):
        errs.append(f"본문 {n_sent}문장 (2~3문장이어야 함)")
    # '국면 진입'은 국면 변화 설명이라 허용. '진입'의 매매 의미만 막는다.
    plain = re.sub(r"국면\s*(?:으로|에)?\s*진입", "국면 변경", title + " " + body)
    for w in BANNED:
        if w in plain:
            errs.append(f"금지 표현 '{w}'")
    if re.search(r"\d\s*(만|억|천)\s*원?", title + " " + body):
        errs.append("숫자를 만·억 단위로 바꿔 씀 (입력 표기 그대로 써야 함)")
    nums, dates = allowed_values(inp)
    names = _key_names(inp)
    for text in (title, body):
        toks, ds, _ = extract_numbers(text, names)
        for tk in toks:
            if not _num_ok(tk, nums):
                errs.append(f"입력에 없는 숫자 '{tk}'")
        for y, mth, d in ds:
            if not any((y is None or y == Y) and mth == M and d == D for Y, M, D in dates):
                errs.append(f"입력에 없는 날짜 {y or ''}-{mth}-{d}")
    return errs


# ------------------------------------------------------------------ 프롬프트
SYSTEM_PROMPT = """너는 주식 차트의 '현재 국면'을 설명하는 해설 작성자다. 예측이나 투자 조언을 하지 않는다.

규칙
1. 사용자 메시지의 JSON에 있는 값만 쓴다. JSON에 없는 숫자, 날짜, 사실(뉴스, 실적, 업종 이야기)을 만들지 않는다.
2. 숫자는 JSON에 적힌 값을 그대로 쓴다. 계산(차이, 비율, 합)을 하지 말고, '만 원'·'억'처럼 단위를 바꾸지 않는다. 가격 뒤에는 '원'을 붙인다.
3. 미래를 말하지 않는다. '매수', '매도', '목표가', '전망', '추천', '기대', '예상', '~할 것' 같은 표현을 쓰지 않는다. '진입', '청산', '신호' 같은 매매 용어도 쓰지 않고, 국면 변화는 '바뀌었다', '들어섰다'로 쓴다.
4. title: 40자 이내 한 줄. 무엇이 바뀌었는지(국면 전환이나 패턴 완성)를 담는다.
5. body: 2~3문장, 평서문(~습니다). 첫 문장은 무엇이 바뀌었는지, 다음 문장은 그 판단의 근거 지표 1~3개.
6. JSON 키 이름(밑줄이 든 '기울기60_ATR배' 같은 것)을 글에 그대로 쓰지 않는다. 지표는 이렇게 부른다:
   MA20·MA60·MA120 → 20일·60일·120일 이동평균, 기울기60_ATR배 → 60일 추세 기울기, 이격도20_ATR배 → 20일선 이격도,
   ADX14 → ADX(추세 강도), ATR14 → ATR(평균 변동폭), 거래량비 → 거래량비(20일 평균 대비). 풀이 괄호는 처음 한 번만 쓴다.
   '기울기'와 '이격도' 값 뒤에는 단위로 'ATR 배'를 붙인다.
7. JSON 객체 {"title": ..., "body": ...} 만 출력한다."""


def user_prompt(inp: dict, feedback: list[str] | None = None) -> str:
    s = "다음 JSON만 근거로 해설을 써라.\n```json\n" + json.dumps(inp, ensure_ascii=False, indent=1) + "\n```"
    if feedback:
        s += "\n\n직전 답이 검증에서 떨어졌다. 아래 문제를 고쳐 다시 써라:\n- " + "\n- ".join(feedback)
    return s


OUTPUT_SCHEMA = {
    "type": "object",
    "properties": {"title": {"type": "string"}, "body": {"type": "string"}},
    "required": ["title", "body"],
}


# ------------------------------------------------------------------ LLM 클라이언트
class LLMClient(Protocol):
    model: str

    def generate(self, system: str, user: str) -> dict: ...


class QuotaExceeded(RuntimeError):
    pass


@dataclass
class GeminiClient:
    """google-genai SDK. 무료 구간 한도는 AI Studio(https://aistudio.google.com/rate-limit)에서 프로젝트별로 확인.

    무료 구간 입력·출력은 Google 제품 개선에 쓰일 수 있다. 여기 넣는 값은 공개 시세 지표뿐이라 문제 없다.
    """
    model: str = field(default_factory=lambda: os.getenv("GEMINI_MODEL", "gemini-4-hydrogen"))
    api_key: str | None = field(default_factory=lambda: os.getenv("GEMINI_API_KEY"))
    rpm: int = field(default_factory=lambda: int(os.getenv("GEMINI_RPM", "4")))  # AI Studio 값보다 낮게(Hydrogen 무료 5)
    max_calls: int = field(default_factory=lambda: int(os.getenv("GEMINI_MAX_CALLS", "18")))  # 하루 상한(RPD보다 작게, Hydrogen 무료 20)
    temperature: float = 0.3
    _client: object = None
    _last: float = 0.0
    calls: int = 0

    def _c(self):
        if self._client is None:
            from google import genai
            self._client = genai.Client(api_key=self.api_key)
        return self._client

    def generate(self, system: str, user: str) -> dict:
        from google.genai import errors, types
        if self.calls >= self.max_calls:
            raise QuotaExceeded("배치 호출 상한 도달")
        wait = 60.0 / self.rpm - (time.monotonic() - self._last)
        if wait > 0:
            time.sleep(wait)
        cfg = types.GenerateContentConfig(
            system_instruction=system, temperature=self.temperature, max_output_tokens=2048,
            thinking_config=types.ThinkingConfig(thinking_level="low"),  # 생각 토큰이 출력 한도를 먹어 빈 응답이 나던 문제
            response_mime_type="application/json", response_json_schema=OUTPUT_SCHEMA,
        )
        for attempt in range(4):
            self._last = time.monotonic()
            self.calls += 1
            try:
                resp = self._c().models.generate_content(model=self.model, contents=user, config=cfg)
                return json.loads(resp.text or "")
            except errors.ClientError as e:
                if getattr(e, "code", None) == 429:
                    if "per day" in str(e).lower() or "daily" in str(e).lower():
                        raise QuotaExceeded(str(e)) from e
                    w = min(60, 15 * 2 ** attempt)
                    log.warning("%s 분당 한도, %d초 대기", self.model, w)
                    time.sleep(w)
                    continue
                raise
            except errors.ServerError:
                time.sleep(min(60, 5 * 2 ** attempt))
            except json.JSONDecodeError:
                return {}
        raise RuntimeError("Gemini 호출 재시도 초과")


# OpenAI 호환 무료 경로. (2026-12-17 결정, 성능·한도 기준: Gemini → Mistral → Groq → OpenRouter → Claude Haiku)
#  - mistral: Mistral Large 무료(Experiment) 등급. 초당 1회·월 약 10억 토큰, 전화 인증 1회. 입력 학습 기본 사용(콘솔에서 끌 수 있음)
#  - groq: gpt-oss-120b 무료. 분당 30회·하루 1,000회·모델별 하루 20만 토큰. 매우 빠름
#  - openrouter: ':free' 모델. 분당 20회·하루 50회(크레딧 $10 구매 이력 있으면 1,000회). 목록이 자주 바뀜
COMPAT = {
    "mistral": {"url": "https://api.mistral.ai/v1/chat/completions", "key": "MISTRAL_API_KEY",
                "model": "mistral-large-latest", "rpm": 30, "max_calls": 500, "extra": {}},
    "groq": {"url": "https://api.groq.com/openai/v1/chat/completions", "key": "GROQ_API_KEY",
             "model": "openai/gpt-oss-120b", "rpm": 20, "max_calls": 900, "extra": {"reasoning_effort": "low"}},
    # openai: 유료만(무료 API 없음). GPT-6 Luna $0.10/$0.50, GPT-6.1 Terra $1/$5. 추론 모델이라 temperature 없음, max_completion_tokens
    "openai": {"url": "https://api.openai.com/v1/chat/completions", "key": "OPENAI_API_KEY",
               "model": "gpt-6-luna", "rpm": 60, "max_calls": 2000,
               "extra": {"reasoning_effort": "low"}, "drop": ["temperature", "max_tokens"],
               "add": {"max_completion_tokens": 2000}},
    "openrouter": {"url": "https://openrouter.ai/api/v1/chat/completions", "key": "OPENROUTER_API_KEY",
                   "model": "z-ai/glm-5.3:free", "rpm": 15, "max_calls": 45,
                   "extra": {"reasoning": {"effort": "low", "exclude": True}}},
}


@dataclass
class CompatClient:
    """OpenAI 호환 REST(Mistral·Groq·OpenRouter). 환경변수 {PROVIDER}_API_KEY, {PROVIDER}_MODEL, {PROVIDER}_RPM, {PROVIDER}_MAX_CALLS."""
    provider: str = "openrouter"
    model: str | None = None
    api_key: str | None = None
    rpm: int | None = None
    max_calls: int | None = None
    _last: float = 0.0
    calls: int = 0

    def __post_init__(self):
        c, P = COMPAT[self.provider], self.provider.upper()
        self.model = self.model or os.getenv(f"{P}_MODEL", c["model"])
        self.api_key = self.api_key or os.getenv(c["key"])
        self.rpm = self.rpm or int(os.getenv(f"{P}_RPM", c["rpm"]))
        self.max_calls = self.max_calls or int(os.getenv(f"{P}_MAX_CALLS", c["max_calls"]))

    @staticmethod
    def _parse(text: str) -> dict:
        t = (text or "").strip()
        m = re.search(r"\{.*\}", t, re.S)  # 코드 블록·앞뒤 설명이 붙어도 JSON 부분만
        try:
            return json.loads(m.group(0)) if m else {}
        except json.JSONDecodeError:
            return {}

    def generate(self, system: str, user: str) -> dict:
        import requests
        c = COMPAT[self.provider]
        if not self.api_key:
            raise QuotaExceeded(f"{c['key']} 없음")
        if self.calls >= self.max_calls:
            raise QuotaExceeded("배치 호출 상한 도달")
        body = {
            "model": self.model,
            "messages": [{"role": "system", "content": system + "\n\n출력은 {\"title\": ..., \"body\": ...} JSON 하나만."},
                         {"role": "user", "content": user}],
            "max_tokens": 1500, "temperature": 0.3,
            "response_format": {"type": "json_object"},
            **c["extra"],
        }
        for k in c.get("drop", []):
            body.pop(k, None)
        body.update(c.get("add", {}))
        headers = {"Authorization": f"Bearer {self.api_key}"}
        for attempt in range(4):
            wait = 60.0 / self.rpm - (time.monotonic() - self._last)
            if wait > 0:
                time.sleep(wait)
            self._last = time.monotonic()
            self.calls += 1
            r = requests.post(c["url"], json=body, headers=headers, timeout=120)
            if r.status_code == 429:
                msg = r.text.lower()
                if any(k in msg for k in ("per-day", "per day", "tokens per day", "(tpd)", "(rpd)", "monthly")):
                    raise QuotaExceeded(r.text[:200])
                w = min(60, 5 * 2 ** attempt)
                log.warning("%s 분당 한도, %d초 대기", self.model, w)
                time.sleep(w)
                continue
            if r.status_code >= 500:
                time.sleep(min(60, 5 * 2 ** attempt))
                continue
            if r.status_code in (401, 402, 403, 404):  # 키 없음·잘못됨, 모델 내려감: 오늘은 다음 단계로
                raise QuotaExceeded(f"{self.provider} {r.status_code}: {r.text[:200]}")
            r.raise_for_status()
            data = r.json()
            if "error" in data:
                raise RuntimeError(str(data["error"])[:200])
            return self._parse(data["choices"][0]["message"].get("content") or "")
        raise RuntimeError(f"{self.provider} 호출 재시도 초과")


def OpenRouterClient(**kw) -> CompatClient:  # noqa: N802 (이전 이름 호환)
    return CompatClient(provider="openrouter", **kw)


@dataclass
class ClaudeClient:
    """Anthropic SDK. Claude Console(platform.claude.com) API 키가 필요하다.

    Claude Max 구독에 딸린 월 $100 API 크레딧은 Console 조직에 연결해야 들어오고, 매 결제 주기 끝에 소멸(이월 없음).
    기본 claude-haiku-5-5 (입력 $0.1 / 출력 $0.5 per 1M), effort low. Gemini 무료 한도를 넘을 때만 쓰여 월 $1 미만.
    더 아끼려면 LLM_CLAUDE_MODEL=claude-sonnet-5-5 ($2/$10) 또는 claude-haiku-5-5 ($0.10/$0.50).
    JSON 스키마 출력(structured outputs). temperature 는 최신 API에서 받지 않으므로 보내지 않는다.
    Opus·Sonnet 5.5 는 안전 분류기 거절 시 서버 측 대체 모델로 다시 돌리는 fallbacks 를 켠다(Haiku 는 미지원).
    """
    model: str = field(default_factory=lambda: os.getenv("LLM_CLAUDE_MODEL", "claude-haiku-5-5"))
    max_calls: int = field(default_factory=lambda: int(os.getenv("LLM_CLAUDE_MAX_CALLS", "500")))
    effort: str = field(default_factory=lambda: os.getenv("LLM_CLAUDE_EFFORT", "medium"))
    _client: object = None
    calls: int = 0

    def _c(self):
        if self._client is None:
            import anthropic
            self._client = anthropic.Anthropic(max_retries=3)  # ANTHROPIC_API_KEY. SDK가 429·5xx 재시도
        return self._client

    def generate(self, system: str, user: str) -> dict:
        import anthropic
        if self.calls >= self.max_calls:
            raise QuotaExceeded("배치 호출 상한 도달")
        self.calls += 1
        schema = dict(OUTPUT_SCHEMA, additionalProperties=False)
        kw = dict(model=self.model, max_tokens=4000, system=system,
                  messages=[{"role": "user", "content": user}],
                  output_config={"effort": self.effort, "format": {"type": "json_schema", "schema": schema}})
        try:
            if "haiku" in self.model:
                resp = self._c().messages.create(**kw)
            else:
                resp = self._c().beta.messages.create(
                    betas=["server-side-fallback-2026-07-01"], fallbacks="default", **kw)
        except anthropic.RateLimitError as e:
            raise QuotaExceeded(f"Claude 한도: {e}") from e
        except anthropic.BadRequestError as e:
            if "credit" in str(e).lower():  # 크레딧 소진
                raise QuotaExceeded(f"Claude 크레딧: {e}") from e
            raise
        if resp.stop_reason in ("refusal", "max_tokens"):
            return {}
        text = next((b.text for b in resp.content if b.type == "text"), "")
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            return {}


@dataclass
class FallbackClient:
    """앞 클라이언트가 한도·크레딧 초과(QuotaExceeded)면 그날 남은 호출은 다음 클라이언트로."""
    clients: list

    @property
    def model(self) -> str:
        return self.clients[0].model

    def generate(self, system: str, user: str) -> dict:
        while True:
            try:
                return self.clients[0].generate(system, user)
            except QuotaExceeded:
                if len(self.clients) == 1:
                    raise
                self.clients.pop(0)


def make_client() -> LLMClient | None:
    """환경변수로 고른다. LLM_PROVIDER=claude|gemini|mistral|groq|openrouter|openai|auto(기본).

    auto: Gemini 무료 → Mistral 무료 → Groq 무료 → OpenRouter 무료 → Claude 유료(기본 Haiku). 키가 있는 것만 쓴다.
    둘 다 없으면 None(템플릿만). (2026-12-17 결정: Gemini 무료 + Haiku 유료)
    """
    prov = os.getenv("LLM_PROVIDER", "auto").lower()
    has_c, has_g = bool(os.getenv("ANTHROPIC_API_KEY")), bool(os.getenv("GEMINI_API_KEY"))
    if prov in COMPAT:
        return CompatClient(provider=prov) if os.getenv(COMPAT[prov]["key"]) else None
    if prov == "claude":
        return ClaudeClient() if has_c else None
    if prov == "gemini":
        return GeminiClient(model=os.getenv("GEMINI_MODEL", "gemini-4-hydrogen").split(",")[0].strip()) if has_g else None
    gems = [m.strip() for m in os.getenv("GEMINI_MODEL", "gemini-4-hydrogen,gemini-3.8-flash").split(",") if m.strip()]
    chain = ([GeminiClient(model=m) for m in gems] if has_g else []) \
        + [CompatClient(provider=p) for p in ("mistral", "groq", "openrouter", "openai") if os.getenv(COMPAT[p]["key"])] \
        + ([ClaudeClient()] if has_c else [])
    if not chain:
        return None
    return chain[0] if len(chain) == 1 else FallbackClient(chain)


# ------------------------------------------------------------------ 템플릿 대체문
def _has_batchim(word: str) -> bool:
    ch = word.strip()[-1:]
    if not ch:
        return False
    if "가" <= ch <= "힣":
        return (ord(ch) - 0xAC00) % 28 != 0
    return ch in "013678LMNlmn"  # 영문·숫자 끝은 읽는 소리 기준 근사


def josa(word: str, pair: str) -> str:
    """josa('횡보', '으로/로') -> '횡보로'"""
    a, b = pair.split("/")
    if pair == "으로/로":
        ch = word.strip()[-1:]
        rieul = "가" <= ch <= "힣" and (ord(ch) - 0xAC00) % 28 == 8
        return word + (b if (not _has_batchim(word) or rieul) else a)
    return word + (a if _has_batchim(word) else b)


def template_text(inp: dict) -> dict:
    name = inp["종목"]["이름"]
    g = inp["국면"]
    ind = inp["지표"]
    pats = [p for p in inp.get("패턴", []) if p.get("상태") == "완성"]
    if g.get("이전") and g["이전"] != g["현재"]:
        title = f"{name}, {g['이전']}에서 {josa(g['현재'], '으로/로')}"
        first = f"{name}의 국면이 {g['이전']}에서 {josa(g['현재'], '으로/로')} 바뀌었습니다."
    elif pats:
        title = f"{name}, {pats[0]['이름']} 패턴 완성"
        first = f"{name} 차트에서 {pats[0]['이름']} 패턴이 완성됐습니다."
    else:
        title = f"{name}, 현재 {g['현재']} 국면"
        first = f"{josa(name, '은/는')} 현재 {g['현재']} 국면입니다."
    parts = []
    if "종가" in ind and "MA60" in ind:
        parts.append(f"종가 {ind['종가']:,}원, 60일 이동평균 {ind['MA60']:,}원")
    if "ADX14" in ind:
        parts.append(f"ADX {ind['ADX14']}")
    if "거래량비" in ind:
        parts.append(f"거래량비 {ind['거래량비']}")
    second = "판단 근거는 " + ", ".join(parts) + "입니다." if parts else "판단 근거는 계산된 지표입니다."
    return {"title": title[:TITLE_MAX], "body": f"{first} {second}"}


# ------------------------------------------------------------------ 실행
@dataclass
class Commentary:
    ticker: str
    trade_date: str
    title: str
    body: str
    source: str            # llm | template | template_quota | template_error
    model: str | None
    attempts: int
    input_hash: str
    errors: list[str]
    input_json: dict

    def to_row(self) -> dict:
        return {
            "trade_date": self.trade_date, "ticker": self.ticker, "title": self.title, "body": self.body,
            "source": self.source, "model": self.model, "attempts": self.attempts,
            "input_hash": self.input_hash,
            "input_json": json.dumps(self.input_json, ensure_ascii=False),
            "verify_errors": json.dumps(self.errors, ensure_ascii=False) if self.errors else None,
        }


def generate_commentary(inp: dict, client: LLMClient | None, max_attempts: int = 3) -> Commentary:
    tk, dt, h = inp["종목"]["코드"], inp["기준일"], input_hash(inp)
    errs: list[str] = []
    attempts = 0
    if client is not None:
        feedback = None
        for attempts in range(1, max_attempts + 1):
            try:
                out = client.generate(SYSTEM_PROMPT, user_prompt(inp, feedback))
            except QuotaExceeded as e:
                t = template_text(inp)
                return Commentary(tk, dt, t["title"], t["body"], "template_quota", client.model, attempts, h, [str(e)], inp)
            except Exception as e:  # 네트워크 등. 배치를 멈추지 않는다
                t = template_text(inp)
                return Commentary(tk, dt, t["title"], t["body"], "template_error", client.model, attempts, h, [repr(e)], inp)
            errs = verify(out, inp)
            if not errs:
                return Commentary(tk, dt, out["title"].strip(), out["body"].strip(), "llm", client.model, attempts, h, [], inp)
            feedback = errs
    t = template_text(inp)
    assert not verify(t, inp), verify(t, inp)
    return Commentary(tk, dt, t["title"], t["body"], "template", getattr(client, "model", None), attempts, h, errs, inp)


def run_batch(inputs: list[dict], client: LLMClient | None, done_hashes: set[str] = frozenset()) -> list[Commentary]:
    """done_hashes: 이미 생성한 (입력 해시). 재실행해도 같은 입력은 다시 부르지 않는다."""
    out = []
    for inp in inputs:
        if input_hash(inp) in done_hashes:
            continue
        out.append(generate_commentary(inp, client))
    return out
