# chartlab: 차트 패턴 탐지 + LLM 해설 (규칙 p0.2)

코드: `src/chartlab/` (순수 계산), DB·DAG 연결: `src/kchart/patterns/`, `src/kchart/commentary/`.

분류 정의서 v0.1의 3단 패턴과 LLM 해설 규칙을 구현한 Python 모듈입니다.
국면(1단)·이벤트(2단)와 데이터 수집은 별도 모듈이 맡고, 여기 입력은 종목별 OHLCV DataFrame입니다.

```
src/chartlab/
  indicators.py   ATR(Wilder 14), MA60, 기울기60, 거래량비 (패턴에 필요한 것만)
  zigzag.py       스윙 고점·저점(좌우 5봉 + 직전 반대 스윙과 1.5 ATR 이상), 확정일 추적
  patterns.py     쌍바닥·쌍봉·헤드앤숄더·삼각수렴, 형성 중/완성/무효, pattern_track 행 출력
  commentary.py   해설 대상 선정, 입력 JSON, 프롬프트, Gemini 클라이언트, 숫자 검증, 템플릿 대체
src/kchart/patterns/__init__.py    track_day: 종목별 전체 이력 재계산 → pattern_track upsert, 사라진 패턴 행 삭제
src/kchart/commentary/__init__.py  generate_day: 대상 선정 → DB 행으로 입력 JSON → Gemini/템플릿 → daily_commentary upsert
tests/test_chartlab_*.py           합성 차트 단위 테스트
tests/test_patterns_commentary_integration.py  MariaDB 통합 테스트 (KCHART_IT=1)
```

## 빠른 사용

```python
from chartlab.patterns import detect_patterns, to_rows, status_on
rows = to_rows(df, detect_patterns(df), "005930")   # df: open/high/low/close/volume, 날짜 인덱스
today = status_on(rows, "2026-12-15")               # 오늘 새로 잡히거나 완성·무효된 패턴

from chartlab.commentary import build_input, generate_commentary, GeminiClient
inp = build_input(ticker=..., name=..., trade_date=..., regime="UP_TURN", prev_regime="RANGE",
                  regime_since=..., indicators={...}, tags=[...], patterns=today)
c = generate_commentary(inp, GeminiClient())        # GEMINI_API_KEY, GEMINI_MODEL 환경변수
```

## 패턴 탐지 요점

- **미래 참조 없음**: 피벗은 좌우 5봉 조건 때문에 5거래일 뒤 확정되고, 패턴은 그 확정일(detected_date)부터만 잡힙니다.
  어느 날로 잘라 돌려도 그날까지의 결과가 같은지 테스트로 확인합니다(`test_no_lookahead`).
- **상태 판정**: 탐지일부터 하루씩 종가와 그날 ATR로 완성(넥라인·추세선 ±0.5 ATR 돌파)·무효를 정합니다.
- **중복 방지**: 같은 패턴 종류에서 살아 있는 후보와 피벗을 공유하는 새 후보는 버립니다. 삼각수렴은 살아 있는 것이 있으면 새로 잡지 않습니다.
- **임계값**: `patterns.P` 딕셔너리 한 곳. 정의서 v0.1 값 그대로이고 검증 단계에서 조정합니다.
- **속도**: 10년(2,500봉) 한 종목 약 0.1초. 매일 전체 이력을 다시 계산해 upsert 합니다.

### p0.2 검수 변경 (정의서 v0.1 대비)

기술적 분석 관점(Edwards & Magee, Bulkowski)으로 검수해 아래를 바꿨습니다. 정의서 v0.1의 값은 출발값이었고, 이 변경도 50종목 눈 검증에서 다시 봅니다.

| 항목 | v0.1 | p0.2 | 이유 |
|---|---|---|---|
| 쌍바닥·쌍봉 넥라인 깊이 | 2 ATR | 4 ATR | ATR% 2~3% 종목에서 2 ATR은 4~6% 반등이라 노이즈. 고전 정의는 두 바닥 사이에 뚜렷한(대략 10% 안팎) 반등을 요구 |
| 완성(돌파) 여유 | 0.25 ATR | 0.5 ATR | 0.25 ATR(약 0.5%)은 장중 흔들림 수준. 종가 기준 1~1.5% 확인 돌파 |
| 헤드앤숄더 선행 조건 | 왼쪽 어깨 날 기울기60 > 0 | 왼쪽 어깨 전 60일 저점 대비 5 ATR 이상 상승 | 기울기 부호만으로는 '반전할 상승'이 없던 횡보에서도 잡힘. 쌍봉 선행 조건과 같은 기준 |
| 해설 금지어 | 매수·매도·목표가·전망 등 | + 신호, 여력, 바닥 확인, 추세 반전, 진입, 청산, 비중, 주목, 유효 등 | 패턴 '완성'이 매매 신호로 읽히지 않게 |

랜덤워크 10년치 40종목 기준 종목당 완성 건수: 쌍바닥 5.8→2.7, 쌍봉 5.0→2.2, 헤드앤숄더 1.0→1.0, 삼각수렴 7.5→6.6.

정의서와 다르거나 정의서가 정하지 않아 정한 것:
1. 쌍바닥·쌍봉은 지그재그에서 바로 이어진 L-H-L(H-L-H)만 봅니다. 간격은 정의서대로 15~120거래일.
2. 삼각수렴은 마지막으로 이어진 고점·저점 2~3개씩(번갈아 나온 것)으로 선을 긋고, 선에서 0.75 ATR 넘게 벗어난 점이 있으면 버립니다. 탐지일 종가가 이미 선 밖이면 잡지 않습니다.
3. pattern_track에 `detected_date` 컬럼과 `UNIQUE(ticker, pattern, start_date, rule_ver)`를 더했습니다 (sql/001_schema.sql).

## LLM 해설 요점

- **대상**: 전날 대비 국면이 바뀐 종목 + 오늘 패턴이 완성된 종목 (`select_targets`).
- **입력**: 반올림까지 끝낸 값만 담은 JSON. 가격은 1,000원 이상 정수, 비율은 소수 1~2자리.
- **검증** (`verify`): 제목 40자 이내, 본문 2~3문장, 금지어(매수·매도·목표가·전망·추천·예상 등),
  만·억 단위 변환 금지, 모든 숫자·날짜가 입력 JSON 값과 일치(글에 쓴 자릿수만큼 반올림 허용).
  MA20, 60일선, 52주, ATR(14) 같은 지표 이름 속 숫자는 세지 않습니다.
- **실패 처리**: 검증 오류를 프롬프트에 붙여 최대 3번 생성, 그래도 실패하면 템플릿 문장(항상 검증 통과).
  하루 한도 초과·네트워크 오류도 템플릿으로 대체하고 `source` 컬럼에 남깁니다.
- **재실행 안전**: 입력 JSON 해시가 같은 해설은 다시 부르지 않습니다 (`kchart.commentary._done_hashes`).

### LLM 선택 (2026-12 기준)

**운영 모델(2026-12-17 사용자 결정): Claude Haiku 5.5 한 모델만**(`LLM_PROVIDER=claude`, `LLM_CLAUDE_MODEL=claude-haiku-5-5`, effort medium). 품질 통일을 위해 다른 모델로 넘어가지 않고, 한도·장애 시 템플릿 문장. 월 약 700건 × 건당 약 $0.0003 ≈ 월 $0.2. 근거: 지능 지수 v5에서 하루 31건을 혼자 소화할 수 있는 후보 중 Haiku(36)가 같은 가격의 GPT-6 Luna(28), 무료 Mistral Large 4(26)·Groq 모델보다 높음. Gemini 무료는 모델당 하루 약 20회라 단독 불가. `LLM_PROVIDER=auto`는 Gemini → Mistral → Groq → OpenRouter → OpenAI → Claude 순서로 키가 있는 것을 차례로 쓰는 대체 모드(지금은 안 씀). 2023-12~2026-12 과거 해설은 Sonnet 5.5 배치로 만들었고, 그 결과(`dataset.jsonl`)를 모델 비교 기준으로 씁니다.

- **Claude (기본 `claude-haiku-5-5`, effort low)**: Gemini 무료 한도를 넘은 날에만 쓰는 유료 대체. 하루 40회를 전부 Haiku로 해도 월 $0.3 안팎. 해설 전용 워크스페이스에 지출 한도를 걸어 두세요. Opus·Sonnet은 안전 분류기 거절 시 서버 측 대체(`fallbacks="default"`)를 켭니다.
  더 아끼려면 `LLM_CLAUDE_MODEL=claude-sonnet-5-5`(월 $5~8) 또는 `claude-haiku-5-5`(월 $0.3).
- **Gemini (기본 `gemini-4-hydrogen`)**: 무료 구간이 있는 모델 중 종합 지능 지수가 가장 높음(low 52). 모델별 한도는 AI Studio(https://aistudio.google.com/rate-limit)에서 확인. Google AI Plus 구독은 API 크레딧 대상이 아닙니다. 무료 구간 입력·출력은 Google 제품 개선에 쓰일 수 있습니다(넣는 값은 공개 시세 지표뿐).
- 환경변수 이름은 Claude Code 자체 변수(`CLAUDE_EFFORT` 등)와 겹치지 않게 `LLM_CLAUDE_*`를 씁니다.

## 남은 일

- 실제 코스피 데이터로 패턴 빈도와 눈 검증 (랜덤워크 10년치에서도 종목당 쌍바닥 완성 약 6개, 삼각수렴 완성 약 7.5개가 나옵니다. 의미 있는지는 검증 단계 '패턴 결과'로 봐야 합니다).
- 실제 LLM 호출 시험 (API 키 필요): 50종목 샘플로 검증 통과율 비교. 금지어 목록은 실제 출력 보며 늘리기.
