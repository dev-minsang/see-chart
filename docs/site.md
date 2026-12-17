# 정적 화면 (site/)

코스피 보통주 일봉의 현재 국면 진단을 보여주는 정적 사이트입니다. API 서버 없이 배치가 만든 JSON(`site/data/`)을 읽고, Cloudflare Pages(무료)에 그대로 올립니다. 빌드 도구와 외부 라이브러리는 쓰지 않습니다(바닐라 JS 모듈 + canvas 차트).

## 구성

```
site/                     # 배포 폴더 그대로
  index.html              # 홈: 변화 중심 결론, 내 종목, 국면 분포, 국면 비중 흐름, 국면이 바뀐 종목, 오늘의 이벤트
  stocks.html?regime=..   # 전체 종목: 국면·이벤트·국면 기간 필터, 목록/국면 지도, 52주 위치 막대 (필터는 주소에 남음)
  stock.html?t=000030     # 종목 상세: 국면 띠, 일봉(선 끝 이평선 이름표·국면 전환 주석), 국면 이력 띠, 해설(현재 국면 것), 규칙 체크리스트, 숫자 검증(접힘)
  patterns.html#TRIANGLE  # 패턴 탐색: 패턴별 형성 중·완성·무효 종목
  guide.html              # 분류 기준(정의서 v0.1 요약)
  assets/                 # app.css, common.js, chart.js, 화면별 js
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

- `site/_headers`: 캐시 정책. `data/`는 매일 바뀌므로 5분, 화면 파일은 1시간, `favicon.svg`는 1일.
- `site/404.html`: 없는 주소로 들어오면 보여 줄 안내 화면. 화면용 JSON은 `kchart.export.json_export`가 [json-schema.md](json-schema.md) 모양으로 만듭니다.

## 표시 원칙

- 디자인 토큰은 2026-12-16 목업 기준(Pretendard, 라이트·다크 모드). 상승 빨강, 하락 파랑, 국면 색은 대세 상승 진빨강·상승 전환 주황·횡보 회색·하락 전환 하늘·대세 하락 진파랑. 색 값은 `site/assets/app.css`의 CSS 변수에 있습니다.
- 모든 화면 하단에 투자 권유 아님 고지. 패턴은 목표가를 표시하지 않습니다.
- 광고는 넣지 않습니다(무광고 결정, 2026-12-15).
- 모든 화면 바닥글과 종목 차트 아래에 시세 출처를 표시합니다. "출처: {name}" 형식이며 JSON의 `data_source`({name, url, note})에서 읽습니다. 공공데이터포털 금융위원회_주식시세정보를 쓰면 name은 "금융위원회, 공공데이터포털"(공공누리 제1유형), 없으면 "표기 준비 중"으로 보입니다. 출처별 표기 문구는 라이선스 확인 결과에 맞춰 배치 설정에서 바꿉니다.
- 샘플 데이터(`sample: true`)일 때는 "샘플 데이터" 배지가 보입니다. 샘플 종목명은 모두 가상입니다.

## 내 종목

머리글 검색·전체 종목·종목 화면의 별 버튼으로 담습니다. 로그인 없이 브라우저 `localStorage`(`watch` 키, 종목 코드 배열)에만 저장하고 서버로 보내지 않습니다. 홈 맨 위에 담은 종목과 오늘 국면이 바뀐 수를 보여 줍니다.
