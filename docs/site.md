# 정적 화면 (site/)

코스피 보통주 일봉의 현재 국면 진단을 보여주는 정적 사이트입니다. API 서버 없이 배치가 만든 JSON(`site/data/`)을 읽고, GitHub Pages 같은 무료 정적 호스팅에 그대로 올립니다. 빌드 도구와 외부 라이브러리는 쓰지 않습니다(바닐라 JS 모듈 + canvas 차트).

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

## 로컬 실행

```bash
pip install numpy pandas
python tools/make_sample_data.py --out site/data --days 500
cd site && python -m http.server 8000   # http://localhost:8000
```

`file://`로 직접 열면 fetch가 막히므로 꼭 로컬 서버로 엽니다.

## 배포

이 저장소는 비공개라 여기서 Pages를 쓰지 않습니다. 배치의 `kchart.deploy.publish`가 `site/`(저장소의 `site/data` 샘플은 제외)와 배치가 만든 `data/`를 공개 저장소(`PAGES_REPO`)의 Pages 브랜치로 매일 force-push 합니다. 화면용 JSON은 `kchart.export.json_export`가 [json-schema.md](json-schema.md) 모양으로 만듭니다.

## 표시 원칙

- 상승 빨강(#D0222F), 하락 파랑(#1D5FD1). 국면 색도 같은 계열(대세 상승 진빨강 ~ 대세 하락 진파랑, 횡보 회색).
- 모든 화면 하단에 투자 권유 아님 고지. 패턴은 목표가를 표시하지 않습니다.
- 광고는 넣지 않습니다(무광고 결정, 2026-12-15).
- 모든 화면 바닥글과 종목 차트 아래에 시세 출처를 표시합니다. "출처: {name}" 형식이며 JSON의 `data_source`({name, url, note})에서 읽습니다. 공공데이터포털 금융위원회_주식시세정보를 쓰면 name은 "금융위원회, 공공데이터포털"(공공누리 제1유형), 없으면 "표기 준비 중"으로 보입니다. 출처별 표기 문구는 라이선스 확인 결과에 맞춰 배치 설정에서 바꿉니다.
- 샘플 데이터(`sample: true`)일 때는 "샘플 데이터" 배지가 보입니다. 샘플 종목명은 모두 가상입니다.
