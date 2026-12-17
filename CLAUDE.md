# see-chart — Claude Code 작업 규칙

코스피 보통주 일봉을 국면별로 분류하고 LLM 해설을 붙여 정적 사이트로 보여주는 서비스. 예측·추천이 아니라 **현재 국면 진단**.
사용자는 Python·MariaDB·Airflow 데이터 엔지니어이고 주식 도메인 전문가는 아니다. 설명은 한국어로.

## 구조
- `dags/` Airflow DAG(호출만). `kospi_daily`(fsc: 매일 14:00 KST, 빠진 거래일 따라잡기), `kospi_backfill`(수동), `mariadb_backup`
- `src/kchart/` 배치 공통: 설정, DB(`db.upsert`), 수집(`collect/source.py` 가 수집처 교체 지점), JSON 내보내기, 배포
- `src/kospi_regime/` 1단 국면·2단 태그, `src/chartlab/` 3단 패턴·LLM 해설
- `sql/` DDL 원본(빈 DB일 때 컨테이너가 자동 적용). 스키마 변경은 새 번호 파일로 추가
- `site/` 정적 화면, `docs/` 문서, `docker/` compose, `scripts/` 확인·검증·백업 스크립트, `tests/` pytest

## 수집처
- 공개용은 `KCHART_PRICE_SOURCE=fsc`(공공데이터포털 「금융위원회_주식시세정보」). 엔드포인트 버전은 `FSC_API_VER`(V3 기본, 2026-12-17 V2와 필드·값 동일 확인. 문제 시 V2, 비교는 `make fsc-compare`). 데이터는 2020-01-02부터.
- 키는 `DATA_GO_KR_SERVICE_KEY`(일반 인증키 **Decoding**). 원천은 비수정 가격이라 `daily_price_raw` 에 쌓고,
  기준가(종가−vs)/전일종가로 조정 이벤트를 찾아 `daily_price`(수정주가)를 DB 안에서 계산한다.
- naver·pykrx 는 개발·검증용. 공개 데이터에 섞지 않는다.

## 로컬(맥) 실행
- 인프라는 모두 docker compose(`docker/docker-compose.yml`). 맥에 venv·Node 를 따로 만들지 않고 루트의 `make` 대상을 쓴다.
  `make env`(.env 생성·내부 비밀번호 랜덤, docker/.env 링크) → `make build`
- 빠른 검증: `make db` → `make check-fsc` → `make validate` (결과 `out/validation/`)
- 해설 백필: `make commentary-plan` → `make commentary-submit` → `make commentary-collect`
- 전체 배치: `make up` → UI http://localhost:8080 (비밀번호 `config/simple_auth_passwords.json`) → `kospi_backfill` → `kospi_daily` 일시정지 해제
- 일회성 명령은 `tools` 서비스(profile tools)에서: `make shell`, 또는 `docker compose -f docker/docker-compose.yml --env-file .env --profile tools run --rm tools <명령>`
- compose 의 `${...}` 치환은 docker/.env 를 읽으므로 루트 .env 를 `--env-file` 로 넘기거나 docker/.env 링크를 둔다.
- 맥에 MariaDB가 있으면 `MARIADB_HOST_PORT=3307`. 나중에 Oracle ARM VM으로 같은 compose·.env 로 옮긴다(README '로컬 → VM 이전').

## 지켜야 할 것
- 키·비밀번호를 출력·로그·커밋에 남기지 않는다. `.env` 는 커밋 금지(.gitignore).
- `docker compose down -v`, `DROP`, 대량 `DELETE` 는 사용자 확인 후에만.
- 코드 변경은 브랜치를 만들어 PR로. main 에 직접 push 하지 않는다.
- 테스트: `pytest`(단위), DB 통합은 `KCHART_IT=1 MARIADB_PORT=3307 MARIADB_PASSWORD=... pytest`.
- 화면·해설 문구에 매수·매도·목표가·전망 같은 표현을 쓰지 않는다.
- 배포는 Cloudflare Pages(`DEPLOY_TARGET=cloudflare`, `wrangler pages deploy`). `CLOUDFLARE_API_TOKEN` 은 환경변수로만 넘기고
  명령줄 인자·로그에 남기지 않는다. 맥과 VM에서 동시에 배포하지 않는다.
- 시세 출처 표기는 "금융위원회, 공공데이터포털"(`KCHART_DATA_SOURCE_*`).
