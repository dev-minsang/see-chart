# 정적 화면 (site/)

코스피 보통주 일봉의 현재 국면 진단을 보여주는 정적 사이트입니다. API 서버 없이 배치가 만든 JSON(`site/data/`)을 읽고, Cloudflare Pages(무료)에 그대로 올립니다. 빌드 도구와 외부 라이브러리는 쓰지 않습니다(바닐라 JS 모듈 + canvas 차트).

## 구성

```
site/                     # 배포 폴더 그대로
  index.html              # 홈: 국면 분포, 이벤트·패턴 필터, 전환 종목 표, AI 해설
  stock.html?t=000030     # 종목 상세: 일봉 캔들 + 이평선 + 국면 띠 + 패턴 좌표, 해설, 근거 지표, 국면 이력
  patterns.html#TRIANGLE  # 패턴 탐색: 패턴별 형성 중·완성·무효 종목
  guide.html              # 분류 기준(정의서 v0.1 요약)
  assets/                 # app.css, common.js, chart.js, 화면별 js
  data/                   # 화면용 JSON (배치 산출물, 지금은 샘플)
tools/make_sample_data.py # 샘플 JSON 생성기 (가상 종목 30개)
docs/json-schema.md       # 화면용 JSON 스키마 v1
```

## 디자인 버전

디자인은 폴더 단위로 따로 관리합니다. 같은 `data/`(화면용 JSON 스키마 v1)를 읽으므로 배치·배포는 그대로이고, 머리글 칩과 바닥글 링크로 같은 화면을 다른 버전으로 바로 열 수 있습니다.

| 버전 | 위치 | 기준 목업 | 특징 |
| --- | --- | --- | --- |
| v1 | `site/` (`/index.html`) | 2026-12-16 목업 A안 | 결론 문장 + 국면 카드 + 전환 종목 표 |
| v2 | `site/v2/` (`/v2/index.html`) | 2026-12-17 목업 "다섯 안 비교와 추천 조합" | A안 뼈대에 B안 국면 지도(목록/지도 토글, 색=국면/등락률), D안 고밀도 표와 기준 시각(데스크톱), E안 카드 피드(모바일, 아바타 대신 국면 색 띠), C안 차트 직접 라벨·국면 전환 주석 |

- v2는 `site/v2/assets/v2.css`가 v1의 `app.css`를 `@import`한 뒤 바뀐 부분만 덧씌웁니다. 차트 라이브러리는 `site/assets/vendor`를 함께 씁니다.
- JS는 버전마다 따로 둡니다(`site/v2/assets/*.js`는 v1에서 갈라진 사본). 한 버전을 고치거나 지워도 다른 버전에 영향이 없습니다.
- 하나로 정하면: v2를 기본으로 하려면 `site/v2/` 내용을 `site/`로 옮기고 경로(`../data`, `../../assets/...`)를 되돌리면 됩니다.

## 로컬 실행

```bash
pip install numpy pandas
python tools/make_sample_data.py --out site/data --days 500
cd site && python -m http.server 8000   # v1 http://localhost:8000 · v2 http://localhost:8000/v2/
```

`file://`로 직접 열면 fetch가 막히므로 꼭 로컬 서버로 엽니다.

## 배포

배치의 `kchart.deploy.publish`가 매일 `site/`(저장소의 `site/data` 샘플과 `.gitkeep` 제외)에 배치가 만든 `data/`를 합쳐 Cloudflare Pages Direct Upload(`wrangler pages deploy`, 프로젝트 기본 이름 `see-chart`)로 올립니다. 화면 코드는 상대 경로만 쓰므로 호스트가 바뀌어도 그대로 동작합니다.

- `site/_headers`: 캐시 정책. `data/`는 매일 바뀌므로 5분, 화면 파일은 1시간, `favicon.svg`는 1일.
- `site/404.html`: 없는 주소로 들어오면 보여 줄 안내 화면. 화면용 JSON은 `kchart.export.json_export`가 [json-schema.md](json-schema.md) 모양으로 만듭니다.

## 표시 원칙

- 디자인 토큰은 2026-12-16 목업 기준(Pretendard, 라이트·다크 모드). 상승 빨강, 하락 파랑, 국면 색은 대세 상승 진빨강·상승 전환 주황·횡보 회색·하락 전환 하늘·대세 하락 진파랑. 색 값은 `site/assets/app.css`의 CSS 변수에 있습니다.
- 모든 화면 하단에 투자 권유 아님 고지. 패턴은 목표가를 표시하지 않습니다.
- 광고는 넣지 않습니다(무광고 결정, 2026-12-15).
- 모든 화면 바닥글과 종목 차트 아래에 시세 출처를 표시합니다. "출처: {name}" 형식이며 JSON의 `data_source`({name, url, note})에서 읽습니다. 공공데이터포털 금융위원회_주식시세정보를 쓰면 name은 "금융위원회, 공공데이터포털"(공공누리 제1유형), 없으면 "표기 준비 중"으로 보입니다. 출처별 표기 문구는 라이선스 확인 결과에 맞춰 배치 설정에서 바꿉니다.
- 샘플 데이터(`sample: true`)일 때는 "샘플 데이터" 배지가 보입니다. 샘플 종목명은 모두 가상입니다.
