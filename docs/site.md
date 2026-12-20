# 정적 화면 (site/)

코스피 보통주 일봉의 현재 국면 진단을 보여주는 정적 사이트입니다. API 서버 없이 배치가 만든 JSON(`site/data/`)을 읽고, Cloudflare Pages(무료)에 그대로 올립니다. 빌드 도구와 외부 라이브러리는 쓰지 않습니다(바닐라 JS 모듈 + canvas 차트).

## 구성

```
site/                     # 배포 폴더 그대로
  index.html              # 랜딩: 한 줄 소개, 큰 검색창, 코스피 지수 차트(index.json 이 있을 때), 국면 5가지와 종목 수, 예시 종목 해설, 진단 방식 3줄
  /stocks?regime=..      # 전체 종목: 국면 탭, 이벤트·국면 기간(전환 첫날 포함)·내 종목 필터, 목록/국면 지도 (필터는 주소에 남음)
  stock.html?t=000030     # 종목 상세(한 단): 국면+기간+해설 첫 문장 → 차트 → 해설(검증 표 접힘) → 판정 근거(접힘) → 패턴(있을 때만) → 국면 이력
  patterns.html#TRIANGLE  # 패턴 탐색: 메뉴에는 없고 바닥글 링크로만
  guide.html              # 판정 기준: 메뉴에는 없고 종목 상세·바닥글 링크로

머리글 메뉴는 로고(→랜딩)·검색·전체 종목뿐이다(2026-12-18 단순화 기획안).
  assets/                 # app.css, readable.css(읽기 쉬운 화면 덮어쓰기 층), common.js, chart.js, 화면별 js
  data/                   # 화면용 JSON (배치 산출물, 지금은 샘플)
tools/make_sample_data.py # 샘플 JSON 생성기 (가상 종목 30개)
docs/json-schema.md       # 화면용 JSON 스키마 v2
```

## 로컬 실행

```bash
pip install numpy pandas
python tools/make_sample_data.py --out site/data --days 500
cd site && python -m http.server 8000   # http://localhost:8000
```

`file://`로 직접 열면 fetch가 막히므로 꼭 로컬 서버로 엽니다.

## 배포

배치의 `kchart.deploy.publish`가 매일 `site/`(저장소의 `site/data` 샘플과 `.gitkeep` 제외)에 배치가 만든 `data/`를 합쳐 Cloudflare Pages Direct Upload(`wrangler pages deploy`, 프로젝트 기본 이름 `see-chart`)로 올립니다. 화면 코드는 상대 경로만 쓰므로 호스트가 바뀌어도 그대로 동작합니다.

- `site/_headers`: 캐시 정책. `data/`는 매일 바뀌므로 5분, `assets/` 화면 파일은 매번 재검증(max-age=0, must-revalidate. JS 모듈 내부 import 에는 버전 쿼리가 전달되지 않기 때문이고, 바뀌지 않았으면 ETag 로 304), `assets/vendor/`와 `favicon.svg`는 1일. Cloudflare 는 일치하는 규칙의 같은 헤더를 합치므로 두 규칙은 `! Cache-Control` 로 먼저 떼어 낸다.
- `site/404.html`: 없는 주소로 들어오면 보여 줄 안내 화면. 화면용 JSON은 `kchart.export.json_export`가 [json-schema.md](json-schema.md) 모양으로 만듭니다.

## 표시 원칙

- 읽기 쉬운 화면(2026-12-18): 한 열(최대 720px), 큰 글자·큰 숫자, 테두리 없는 둥근 카드, 44px 이상 누르는 영역, 쉬운 말투. `assets/readable.css` 가 `app.css` 뒤에서 토큰과 화면별 규칙을 덮어쓴다.

- 디자인 토큰은 2026-12-16 목업 기준(IBM Plex Sans KR, 라이트·다크 모드. jsDelivr의 @fontsource 에서 400·500·700을 불러오고 실패하면 Pretendard·시스템 글꼴). 상승 빨강, 하락 파랑, 국면 색은 대세 상승 진빨강·상승 전환 주황·횡보 회색·하락 전환 하늘·대세 하락 진파랑. 색 값은 `site/assets/app.css`의 CSS 변수에 있습니다.
- 모든 화면 하단에 투자 권유 아님 고지. 패턴은 목표가를 표시하지 않습니다.
- 광고는 넣지 않습니다(무광고 결정, 2026-12-15).
- 모든 화면 바닥글과 종목 차트 아래에 시세 출처를 표시합니다. "출처: {name}" 형식이며 JSON의 `data_source`({name, url, note})에서 읽습니다. 공공데이터포털 금융위원회_주식시세정보를 쓰면 name은 "금융위원회, 공공데이터포털"(공공누리 제1유형), 없으면 "표기 준비 중"으로 보입니다. 출처별 표기 문구는 라이선스 확인 결과에 맞춰 배치 설정에서 바꿉니다.
- 샘플 데이터(`sample: true`)일 때는 "샘플 데이터" 배지가 보입니다. 샘플 종목명은 모두 가상입니다.

## 내 종목

머리글 검색·전체 종목·종목 화면의 별 버튼으로 담습니다. 로그인 없이 브라우저 `localStorage`(`watch` 키, 종목 코드 배열)에만 저장하고 서버로 보내지 않습니다. 전체 종목의 "내 종목만" 필터로 모아 봅니다.

## 코스피 지수 차트

첫 화면의 지수 차트는 `data/index.json`(최근 약 260거래일 종가)으로 그리며, 파일이 없으면 그 구역만 빠집니다. 배치는 금융위 「지수시세정보」(`kchart.collect.fsc_index`, 테이블 `market_index_daily`, DDL `sql/003_market_index.sql`)에서 받고 `kospi_daily`의 `load_index` 태스크가 종목 판정과 나란히 적재합니다. 이 서비스는 공공데이터포털에서 따로 활용신청해야 하고 같은 `DATA_GO_KR_SERVICE_KEY`를 씁니다. 수집이 실패하면 `batch_run`에 SKIP과 사유만 남기고 종목 배치는 그대로 진행합니다. 기존 DB에는 `sql/003_market_index.sql`을 한 번 적용하고, `python -m kchart.collect.fsc_index`로 응답 모양을 먼저 확인하세요.
