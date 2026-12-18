# 화면용 JSON 스키마 v2

v2(2026-12-17)는 v1에 필드만 더했습니다. v1 필드는 그대로라 예전 화면도 읽을 수 있습니다.

| 파일 | 더한 필드 | 화면 |
| --- | --- | --- |
| `summary.json` | `breadth`: 최근 60거래일 `[{d, UP_STRONG, UP_TURN, RANGE, DOWN_TURN, DOWN_STRONG}]` 날짜순 종목 수 | 홈 결론 문장(상승 쪽 비중의 5거래일 전 대비 변화), 국면 비중 흐름 그래프 |
| `summary.json` | `changes[].changed`(오늘 국면 전환 여부), `changes[].days`(국면 지속 거래일) | 홈의 "국면이 바뀐 종목"과 "오늘의 이벤트" 분리 |
| `stocks/index.json` | 종목별 `cl` 종가, `d` 국면 지속 거래일, `s` 국면 시작일, `p52` 52주 저점~고점 위치(0~100), `mc` 시가총액(억 원, 전체 종목 기본 정렬), `tg` 오늘 태그 | 전체 종목 화면(목록·국면 지도), 홈 내 종목 |
| `stocks/{ticker}.json` | `regime.days`. `commentary`는 오늘 것이 없으면 현재 국면이 시작된 뒤 가장 최근의 검증된 해설이고 `commentary.today`(bool)로 구분 | 종목 화면 해설 상시 노출 |
| `index.json`(선택) | `{name, asof, d: [날짜], c: [종가], chg: 전일 대비 %}` 최근 약 260거래일 코스피 지수 일봉. 지수 수집이 안 된 날에는 파일이 없고 화면은 이 구역을 그리지 않는다 | 첫 화면 코스피 지수 차트(3개월·6개월·1년) |


배치(Airflow)가 MariaDB의 `daily_regime`, `daily_tag`, `pattern_track`에서 매일 장 마감 뒤 만들어 `site/data/`에 쓰는 파일입니다. 화면은 이 파일만 읽고, API 서버는 없습니다.

| 파일 | 용도 | 크기(샘플 기준) | 화면 |
| --- | --- | --- | --- |
| `summary.json` | 오늘 분포, 이벤트·패턴 개수, 전환·이벤트 종목 목록, 대표 해설 | 종목 800개 기준 약 100KB 예상 | 홈 |
| `patterns.json` | 패턴별 형성 중·오늘 완성·오늘 무효 종목 | 수십 KB | 패턴 탐색 |
| `stocks/index.json` | 검색용 전체 종목 목록(코드, 이름, 국면, 등락률) | 종목당 약 50B | 머리글 검색, 홈 국면 필터 |
| `stocks/{ticker}.json` | 종목 상세: 시세·이평선·일별 국면 열 배열, 근거 지표, 패턴 좌표, 해설 | 최근 500거래일 기준 약 45KB | 종목 상세 |

공통 규칙
- 모든 파일에 `schema_ver`(정수), `rule_ver`(판정 규칙 버전), `asof`(YYYY-MM-DD)를 둡니다. `sample: true`면 화면에 "샘플 데이터" 배지가 뜹니다.
- `summary.json`, `patterns.json`, `stocks/{ticker}.json`에 `data_source`({"name": "...", "url": "...|null", "note": "...|null"})를 둡니다. 화면 바닥글과 종목 차트 아래 출처 표기에 그대로 씁니다.
- 코드값은 영문 대문자(`UP_STRONG` 등)로 두고 한글 라벨은 화면(`assets/common.js`)이 붙입니다.
- `NaN`은 쓰지 않습니다. 값이 없으면 `null`.
- 가격은 원 단위 정수, 비율은 % 값(소수 1~2자리).

## 코드값

- 국면 `regime`: `UP_STRONG` 대세 상승, `UP_TURN` 상승 전환, `RANGE` 횡보, `DOWN_TURN` 하락 전환, `DOWN_STRONG` 대세 하락, `NA` 데이터 부족
- 태그 `tag`: `SURGE`, `PLUNGE`, `VOL_SPIKE`, `HIGH_52W`, `LOW_52W`, `BOX_BREAK`, `PULLBACK`, `REBOUND`, `GAP_UP`(상승 갭), `GAP_DOWN`(하락 갭) — 갭 두 개는 규칙 v0.2에서 추가
- 패턴 `pattern`: `DOUBLE_BOTTOM`, `DOUBLE_TOP`, `HEAD_SHOULDERS`, `TRIANGLE`
- 패턴 상태 `status`: `FORMING`, `CONFIRMED`, `INVALID`

## summary.json

```json
{
  "schema_ver": 1, "rule_ver": "v0.1", "asof": "2026-12-15",
  "generated_at": "2026-12-15T18:40:00+09:00", "sample": false,
  "universe": 812,                      // 판정 대상 종목 수
  "regime_changed": 31,                 // 오늘 국면이 바뀐 종목 수
  "regime_counts": {"UP_STRONG": 118, "UP_TURN": 86, "RANGE": 362, "DOWN_TURN": 97, "DOWN_STRONG": 149},
  "tag_counts": {"SURGE": 9, "PLUNGE": 6, "...": 0},
  "pattern_counts": {"DOUBLE_BOTTOM": {"FORMING": 9, "CONFIRMED": 2, "INVALID": 1}, "...": {}},
                                        // CONFIRMED·INVALID는 오늘 바뀐 것만
  "changes": [                          // 오늘 국면 전환, 태그, 패턴 상태 변경이 있는 종목
    {"ticker": "000010", "name": "가나전자", "regime": "UP_TURN", "prev_regime": "RANGE",
     "chg_pct": 6.2, "close": 18450,
     "tags": ["BOX_BREAK", "VOL_SPIKE"],
     "patterns": [{"pattern": "DOUBLE_BOTTOM", "status": "CONFIRMED"}],
     "spark60": [12.5, 14.0, "..."],    // 최근 60일 종가를 0~100으로 정규화
     "headline": "박스권 상단을 거래량과 함께 돌파"}   // 해설 제목, 없으면 null
  ],
  "featured": {"ticker": "000010", "name": "가나전자", "title": "...", "body": "..."}  // 홈 우측 해설, 없으면 null
}
```

정렬: 국면이 바뀐 종목 먼저, 그다음 등락률 절댓값 큰 순. 배치가 정렬해서 내보냅니다.

## patterns.json

```json
{
  "schema_ver": 1, "rule_ver": "v0.1", "asof": "2026-12-15",
  "patterns": {
    "DOUBLE_BOTTOM": [
      {"ticker": "000060", "name": "카타게임즈", "status": "CONFIRMED", "status_date": "2026-12-15",
       "today": true,                   // status_date == asof
       "subtype": null,                 // 삼각수렴만: SYMMETRIC | ASCENDING | DESCENDING
       "neck_dist_pct": 0.9,            // 종가의 넥라인 대비 거리(%), 삼각수렴은 null
       "days": 67,                      // 형성 기간(거래일)
       "regime": "UP_TURN", "prev_regime": "UP_TURN",
       "spark": [ "..." ]}              // 형성 기간 종가 0~100 정규화
    ]
  }
}
```

포함 범위: 형성 중인 패턴 전부 + 최근 며칠 안에 완성·무효가 된 패턴(보존 기간은 배치 설정, 우선 5거래일 권장).

## stocks/index.json

```json
{"schema_ver": 1, "asof": "2026-12-15",
 "stocks": [{"t": "000010", "n": "가나전자", "r": "UP_TURN", "c": 6.2}]}
```

## stocks/{ticker}.json

```json
{
  "schema_ver": 1, "rule_ver": "v0.1", "asof": "2026-12-15", "sample": false,
  "ticker": "000030", "name": "마바해운", "market": "KOSPI",
  "last": {"close": 18450, "chg_pct": -3.1, "volume": 812345},
  "regime": {"code": "DOWN_TURN", "prev": "UP_STRONG", "since": "2026-12-15",
             "candidate": null,         // 전환 후보(확인 대기 중) 국면 코드
             "changed_today": true},
  "tags_today": ["PLUNGE"],
  "patterns": [{
    "pattern": "HEAD_SHOULDERS", "status": "FORMING", "subtype": null,
    "start_date": "2026-06-10", "status_date": "2026-11-26", "days": 132,
    "neckline": 17900, "neck_dist_pct": 3.0, "breakout": null,   // 완성 시 UP | DOWN
    "points": [{"d": "2026-08-31", "p": 21500, "label": "왼쪽 어깨"}],  // 차트 위 점과 이름표
    "lines":  [{"name": "neckline", "from": {"d": "...", "p": 17800}, "to": {"d": "...", "p": 17900}}],
                                        // name: neckline(점선) | upper | lower(삼각수렴 실선)
    "rule_ver": "v0.1"
  }],
  "indicators": {"ma20": 18800, "ma60": 19100, "ma120": 17600, "atr14": 520.5, "atr_pct": 2.82,
                 "adx14": 18.4, "slope60": 0.21, "vol_ratio": 0.7, "hi250": 21900, "lo250": 14200},
  "commentary": {                       // 오늘 해설, 없으면 null (국면 전환·패턴 완성 종목만 생성)
    "date": "2026-12-15", "title": "...", "body": "...",
    "facts": {"close": 18450, "chg_pct": -3.1, "vol_ratio": 0.7, "adx": 18.4, "slope60": 0.21, "ma60_gap_pct": -3.4},
                                        // LLM 입력값. 본문 숫자 대조에 쓴 값 그대로
    "source": "llm",                    // llm | template(검증 실패 시 템플릿 대체)
    "verified": true
  },
  "regime_history": [{"regime": "DOWN_TURN", "start": "2026-12-15", "end": null}],  // 최신순, 최대 12개
  "series": {                           // 열 배열, 길이 모두 같음, 오래된 날짜 먼저
    "d": ["2025-01-02", "..."], "o": [], "h": [], "l": [], "c": [], "v": [],
    "ma20": [], "ma60": [], "ma120": [],   // 계산 전 구간은 null
    "regime": []                        // 그날 확정 국면 코드 (차트 배경·아래 띠)
  }
}
```

결정 사항
- 종목 파일의 시세는 최근 500거래일(약 2년)만 넣습니다. 10년 전체는 DB에 두고, 화면에서 필요해지면 `stocks/{ticker}.full.json`을 따로 만듭니다.
- 열 배열은 행 배열보다 30~40% 작고 차트에서 바로 씁니다.
- 해설 숫자 검증은 배치가 끝내고 `verified`만 내보냅니다. 화면은 검증되지 않은 해설(`verified: false`)을 내보내지 않는다는 전제입니다.

## MariaDB → JSON 매핑 메모

| JSON | 원천 |
| --- | --- |
| `regime.*`, `indicators.*` | `daily_regime` (asof 행) |
| `series.regime` | `daily_regime.regime` (최근 500일) |
| `tags_today`, `tag_counts` | `daily_tag` (asof) |
| `patterns[]` | `pattern_track` (status = FORMING 또는 status_date가 최근 N일) |
| `series.o/h/l/c/v` | 수정주가 일봉 테이블 |
| `commentary` | 해설 테이블(새로 필요: ticker, trade_date, title, body, facts JSON, source, verified) |
