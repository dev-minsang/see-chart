# see-chart

코스피 보통주 일봉을 국면별로 분류하고 LLM 해설을 붙여 정적 사이트로 보여주는 서비스의 배치·화면 저장소.
예측·추천이 아니라 **현재 국면 진단**입니다.

## 구조

```
dags/                 Airflow DAG (호출만, 로직은 src/)
  kospi_daily.py      매일 14:00(fsc) / 평일 18:00(naver·pykrx): 수집→적재→판정→패턴→해설→JSON→배포
  kospi_backfill.py   수동: 10년 백필(종목 배치 단위 매핑)
  mariadb_backup.py   매일 03:30 KST: 덤프 → VM 밖 오브젝트 스토리지
src/
  kchart/             배치 공통: 설정, DB, 수집·적재, JSON 내보내기, 배포
  kospi_regime/       1단 국면·2단 이벤트 판정 (국면 스레드)
  chartlab/           3단 패턴·LLM 해설 (패턴·해설 스레드)
sql/                  MariaDB DDL 001·002 (최초 기동 시 자동 적용)
site/                 정적 화면(docs/site.md). site/data 는 샘플, 배치가 생성 data/ 로 바꿔 Cloudflare Pages로 배포
tools/make_sample_data.py  화면 개발용 샘플 JSON 생성기
docs/                 정의서·JSON 스키마 등 문서
docker/               docker-compose (Airflow 3.4 LocalExecutor + MariaDB 11.8 + Postgres 메타DB)
scripts/              VM 초기 설정, 백업·복원
tests/                pytest (DB 통합 테스트는 KCHART_IT=1)
```

각 패키지는 Airflow 없이도 돌아가야 합니다. DAG 태스크는 `kchart.classify`, `kchart.patterns`,
`kchart.commentary` 의 함수를 부르고, 이 함수들이 `kospi_regime` / `chartlab` 을 호출합니다(연결 전에는 건너뜀).

## 테이블

| 테이블 | 내용 | 쓰는 쪽 |
| --- | --- | --- |
| stock_master | 종목 마스터, 구조적 제외 사유(우선주·스팩·리츠·인프라) | 수집 |
| daily_price | 수정주가 일봉 (ticker, trade_date) | 수집 |
| adjust_event | 수정주가 이벤트 감지·재적재 로그 | 수집 |
| daily_regime | 1단 국면 + 근거 지표 + halted | kospi_regime |
| daily_tag | 2단 이벤트 태그 + evidence JSON | kospi_regime |
| pattern_track | 3단 패턴 상태 추적 (UNIQUE ticker, pattern, start_date, rule_ver) | chartlab |
| daily_commentary | LLM 해설 (trade_date, ticker), 입력 JSON·검증 결과 | chartlab |
| batch_run | 태스크별 건수·실패 감사 로그 | DAG 공통 |

## 로컬 실행 (맥, Apple Silicon)

VM 없이 맥에서 같은 compose 로 돌린다. 필요한 인프라(MariaDB, Airflow, Postgres, 일회성 작업용 `tools`)는
모두 `docker/docker-compose.yml` 에 있고, 맥에는 Docker Desktop·git·make(기본 포함)만 있으면 된다.
Python 패키지·Node·wrangler 는 이미지 안에 있다. 명령은 저장소 루트에서 `make` 로 실행한다(`make -n <대상>` 으로 실제 명령 확인).

1. Docker Desktop 설치 → Settings › Resources 에서 메모리 **6GB 이상**, 디스크 20GB 이상
2. 저장소 받기와 `.env`
   ```bash
   git clone https://github.com/dev-minsang/see-chart.git && cd see-chart
   make env      # .env 생성 + 내부 비밀번호·FERNET_KEY 랜덤 생성 + docker/.env 링크, 비어 있는 외부 값 목록 출력
   ```
   직접 넣을 값: `DATA_GO_KR_SERVICE_KEY`(Decoding 키), Cloudflare 3개(아래 '정적 사이트 배포'), 해설용 `ANTHROPIC_API_KEY`.
   맥에 MariaDB 가 이미 3306을 쓰고 있으면 `MARIADB_HOST_PORT=3307`. `AIRFLOW_UID` 는 기본값 50000 그대로.
3. 이미지 빌드(첫 회 수 분): `make build`
4. **빠른 검증**(Airflow 없이): `make db` → `make check-fsc` → `make validate`
   결과는 맥 폴더 `out/validation/report.html`. 중간에 끊겨도 다시 실행하면 받은 날짜는 건너뛴다.
5. **해설 백필**(Claude 크레딧): `make commentary-plan` → `make commentary-submit` → 몇 시간 뒤 `make commentary-collect`
   (예산 바꾸기 `make commentary-submit BUDGET=60`)
6. **전체 배치**: `make up` → http://localhost:8080 (아이디 `admin`, 비밀번호 `config/simple_auth_passwords.json`)
   → `kospi_backfill` Trigger → 끝나면 `kospi_daily` 일시정지 해제. 4번과 같은 MariaDB 를 쓰므로 이미 적재한 날짜는 다시 받지 않는다.
7. Cloudflare Pages 프로젝트(한 번): `make pages-project`, 확인 `make pages-check`
   **수동 배포**: `make site-export`(실데이터 JSON) → `make site-preview`(http://localhost:8000 확인) → `make deploy`
   (`make deploy` 는 내보내기까지 같이 한다. 이미 만든 JSON 그대로 올리려면 `make deploy-only`)
8. DB 직접 보기: `mariadb -h127.0.0.1 -P${MARIADB_HOST_PORT:-3306} -ukchart -p kchart` (DBeaver 등도 같은 주소)

`docker compose` 를 직접 쓸 때는 `cd docker && docker compose ...`(`make env` 가 만든 `docker/.env` 링크로 같은 값을 읽음)
또는 루트에서 `docker compose -f docker/docker-compose.yml --env-file .env ...`.

맥에서 알아둘 것
- 맥이 잠자기 중이면 14:00 일일 실행이 그 시각에 돌지 않는다. `kospi_daily` 는 다음 실행 때 빠진 거래일을 모두
  따라잡으므로 데이터가 비지는 않는다. 매일 반영이 필요하면 VM으로 옮긴다(아래).
- `mariadb_backup` 은 rclone 원격(`BACKUP_REMOTE`) 설정 전에는 실패하므로 로컬에서는 일시정지 상태로 둔다.
- 정적 사이트 배포(`publish`)는 Cloudflare 값(`CLOUDFLARE_API_TOKEN` 등)이 비어 있으면 건너뛰고, 생성물은
  `docker compose cp airflow-scheduler:/opt/airflow/out/site/data ./site-data` 로 꺼내 볼 수 있다.
  배포 설정은 아래 '정적 사이트 배포(Cloudflare Pages)'.
- 정지 `docker compose down`, 데이터까지 지우기 `docker compose down -v` (복구 불가).

## 로컬 → VM 이전

로컬과 VM은 같은 `docker/docker-compose.yml`, 같은 `.env` 키를 쓴다(둘 다 ARM64라 이미지도 같다).
옮길 것은 `.env` 와 MariaDB 데이터뿐이고, Airflow 메타DB(실행 이력)는 새로 시작한다.

1. VM 준비: 아래 '서버' 1~2단계(부트스트랩)까지
2. 맥에서 배치를 멈추고 덤프
   ```bash
   cd docker
   docker compose stop airflow-scheduler airflow-dag-processor airflow-apiserver
   docker compose exec -T mariadb sh -c 'mariadb-dump -uroot -p"$MARIADB_ROOT_PASSWORD" \
       --single-transaction --routines --triggers --hex-blob "$MARIADB_DATABASE"' | gzip > ../kchart-migrate.sql.gz
   ```
3. 파일 옮기기: `scp ../kchart-migrate.sql.gz ../.env ubuntu@<VM_IP>:~/` (.env 는 git에 올리지 않는다)
4. VM에서 기동 후 복원
   ```bash
   git clone https://github.com/dev-minsang/see-chart.git && cd see-chart && mv ~/.env .
   cd docker && docker compose up -d --build
   gzip -dc ~/kchart-migrate.sql.gz | docker compose exec -T mariadb \
       sh -c 'mariadb -uroot -p"$MARIADB_ROOT_PASSWORD" "$MARIADB_DATABASE"'
   ```
   (빈 DB에 스키마가 먼저 만들어져 있어도 덤프가 테이블을 지우고 다시 만든다)
5. Airflow UI에서 `kospi_daily`, `mariadb_backup` 일시정지 해제. `kospi_daily` 는 DB의 마지막 적재일 다음 날부터
   자동으로 따라잡으므로 이전 사이 빈 날짜를 따로 메울 필요가 없다.
6. 맥 쪽은 `docker compose down` 으로 끈다. **두 곳에서 동시에 돌리지 않는다**(같은 Pages 프로젝트에 서로 덮어씀).

VM에서 달라지는 값은 보통 `.env` 의 `MARIADB_HOST_PORT`(3306), `BACKUP_REMOTE`·`RCLONE_CONFIG_BACKUP_*` 정도다.
MariaDB 버퍼풀은 `docker/mariadb/conf.d/kchart.cnf` 에서 VM 메모리에 맞춰 늘려도 된다.

## 서버 (Oracle Cloud 상시 무료 ARM)

1. VM.Standard.A1.Flex(**2 OCPU / 12GB**, Ubuntu 24.04) 생성. 2026년 Always Free 한도가 4/24에서 2/12로 줄었다(Oracle 문서 Always Free Resources). 이 구성(Airflow 4 + Postgres + MariaDB 버퍼풀 1GB)은 맥에서 6GB 안에서 돌았으므로 12GB면 충분, 보안 목록은 22번만 개방
2. `ssh ubuntu@<IP> 'bash -s' < scripts/oci_bootstrap.sh`
3. VM에서 `git clone` 후 `cp .env.example .env` 하고 값 채우기 (비밀번호는 영숫자만)
4. `cd docker && docker compose up -d --build`
5. 접속: `ssh -L 8080:localhost:8080 ubuntu@<IP>` 후 http://localhost:8080
   로그인 비밀번호는 `config/simple_auth_passwords.json`
6. `kospi_backfill` 을 수동 실행(10년, 수십 분~수 시간) → 끝나면 `kospi_daily`, `mariadb_backup` 일시정지 해제

주의
- 상시 무료 인스턴스는 7일간 CPU·네트워크·메모리 사용이 매우 낮으면 Oracle이 회수할 수 있습니다.
  계정을 Pay As You Go로 올리면(무료 한도 안에서는 과금 없음) 회수 대상에서 빠집니다.
- 화면은 Cloudflare Pages로 배포합니다(아래). 저장소는 비공개 그대로 둡니다.
- 수집처·KRX 데이터 라이선스는 공개 전에 확인합니다.

## 정적 사이트 배포 (Cloudflare Pages)

배치의 마지막 `publish` 단계가 `site/`(샘플 `site/data` 제외) + 생성한 `data/` 를 묶어
`wrangler pages deploy` 로 올린다(Direct Upload, 이미지에 Node 22 + wrangler 4 포함). 저장소를 연결하지 않으므로
see-chart 는 비공개로 두고, Cloudflare 무료 플랜이라 나중에 광고를 붙여도 약관상 문제가 없다.

사용자가 한 번 해 둘 일
1. https://dash.cloudflare.com 가입(무료). 오른쪽 위 계정 메뉴 또는 Workers & Pages 개요 화면에서 **Account ID** 복사
2. **API 토큰**: My Profile › API Tokens › Create Token › Custom token
   - 권한: `Account` · `Cloudflare Pages` · `Edit` 하나만, Account Resources는 내 계정만
   - 만든 토큰은 한 번만 보이므로 바로 `.env` 에 넣는다
3. **Pages 프로젝트 만들기**(둘 중 하나)
   - 대시보드: Workers & Pages › Create › Pages › *Upload assets* › 이름 `see-chart` › 아무 폴더나 한 번 올려 생성
   - 또는 맥에서: `make pages-project` (컨테이너 안 wrangler 사용, Node 설치 불필요)
4. `.env`
   ```
   DEPLOY_TARGET=cloudflare
   CLOUDFLARE_API_TOKEN=...      # 출력·커밋 금지
   CLOUDFLARE_ACCOUNT_ID=...
   CF_PAGES_PROJECT=see-chart
   CF_PAGES_BRANCH=main          # 프로젝트의 production 브랜치와 같게
   ```
   바꾼 뒤 `make up` 으로 Airflow 컨테이너를 다시 띄운다(환경변수 반영. `make deploy` 는 매번 새로 읽는다).
5. 수동 배포는 `make deploy`(내보내기+배포), 미리보기는 `make site-preview`.
   자동 배포 확인: `kospi_daily`(또는 `kospi_backfill`)의 `publish` 로그에 `https://<해시>.see-chart.pages.dev` 가 찍히고,
   본 주소는 `https://see-chart.pages.dev`
6. **개인 도메인**(선택): 프로젝트 › Custom domains › Set up a custom domain
   - 서브도메인(`chart.example.com`)은 도메인 DNS에 CNAME `see-chart.pages.dev` 만 추가하면 된다
   - 루트 도메인(`example.com`)은 도메인의 네임서버를 Cloudflare로 옮겨야 한다
   - HTTPS 인증서는 자동

참고
- 하루 1회 배포라 무료 한도(월 배포 횟수, 사이트당 파일 2만 개)에 여유가 있다. 종목 JSON 약 900개 + 종목 HTML 약 900개.

### 검색 노출(SEO)용 정적 페이지
배포·미리보기 때 사이트를 조립하면서(`kchart.deploy.publish._assemble`) `data/` 를 읽어 아래를 함께 만든다(`src/kchart/export/seo_pages.py`).
- `/s/{코드}/` 종목별 정적 HTML: 종목별 title·description·canonical, 국면·지표·해설·최근 10거래일 일봉을 본문으로. 대화형 차트는 버튼으로 연결
- `/s/` 전체 종목 목록(국면별), `/sitemap.xml`, `/robots.txt`
- 기준 주소는 `.env` 의 `SITE_URL`(비우면 `https://{CF_PAGES_PROJECT}.pages.dev`). 개인 도메인을 연결하면 바꾼다
- 샘플 데이터(`sample:true`)면 모든 페이지 `noindex`, robots.txt 는 전체 차단, sitemap 없음
- 고지 페이지는 저장소에 있는 정적 파일: `site/disclaimer.html`(투자 유의 고지), `site/privacy.html`(개인정보처리방침. 공개 전 연락처 기재)
- 공개 뒤 Google Search Console·네이버 서치어드바이저에 사이트를 등록하고 `sitemap.xml` 을 제출한다
- 토큰은 환경변수로만 넘기고 명령줄 인자·로그에 남기지 않는다.
- 대체 수단: `DEPLOY_TARGET=github` 이면 예전처럼 공개 저장소(`PAGES_REPO`)의 `gh-pages` 로 force-push,
  `none` 이면 배포하지 않는다.

## 수집처

`KCHART_PRICE_SOURCE` 하나로 바꾼다(`src/kchart/collect/source.py`).

| 값 | 원천 | 용도 |
| --- | --- | --- |
| `fsc` | 공공데이터포털 「금융위원회_주식시세정보」(KRX 출처). 키 `DATA_GO_KR_SERVICE_KEY` | 공개 서비스 |
| `naver` | 네이버 차트 수정주가 + FDR 상장 목록 캐시 | 개발·검증 |
| `pykrx` | KRX 정보데이터시스템 (`KRX_ID`/`KRX_PW`) | 개발·검증 |

`fsc` 는 D일 데이터가 다음 영업일 13시 이후 올라와서 일일 DAG가 14:00에 돌고, 마지막 적재일 이후 빈 거래일을 따라잡는다.
원천이 비수정 가격이라 `daily_price_raw`에 쌓고, 기준가(종가-대비)와 전일 종가의 비율로 분할·증자 등을 찾아
`daily_price`(수정주가)를 DB 안에서 직접 계산한다.
데이터는 **2020-01-02부터** 있다(2026-12 실호출 확인, 2019년 이전 0건). 백필은 이 날짜 앞을 자동으로 건너뛴다(`FSC_DATA_START`).

### fsc 키 설정과 첫 확인

1. 공공데이터포털 마이페이지에서 「금융위원회_주식시세정보」 **일반 인증키(Decoding)** 를 복사한다.
   Encoding 키(`%2B` 등이 들어간 값)를 그대로 넣으면 이중 인코딩으로 `SERVICE_KEY_IS_NOT_REGISTERED` 가 난다
   (어댑터가 `%` 가 보이면 자동으로 디코딩하고 앞뒤 공백도 strip 하지만, Decoding 키를 쓰는 것이 원칙).
2. VM의 `.env` 에 `KCHART_PRICE_SOURCE=fsc`, `DATA_GO_KR_SERVICE_KEY=<키>` 를 넣는다(저장소에 커밋 금지).
   승인 직후에는 키가 동작하기까지 시간이 걸릴 수 있다.
3. 컨테이너를 다시 올린 뒤 확인 스크립트를 실행한다.
   ```bash
   cd docker && docker compose up -d
   docker compose run --rm --no-deps airflow-scheduler python /opt/kchart/scripts/check_fsc.py
   ```
   최근 영업일 건수, 응답 필드(특히 수정주가 계산에 쓰는 `vs`), 2016년 데이터 유무를 출력한다.
   2016년이 없으면 데이터가 처음 있는 연도를 찾아 백필 `years` 를 그에 맞춘다.
   엔드포인트가 다르면 `FSC_PRICE_URL` 로 바꾼다.
4. 통과하면 `kospi_backfill` 을 실행한다(2020년부터, 2주 단위 기간 조회로 약 180회 호출).

화면 출처 표기는 "출처: 금융위원회, 공공데이터포털"(`data_source.name`). 이용허락 유형(공공누리)은 공개 전에 다시 확인한다.

## 백업

`BACKUP_REMOTE` (rclone 원격)에 `daily/` 35일, `monthly/`(매월 1일) 400일 보관.
기본 권장은 OCI Object Storage(상시 무료 20GB, S3 호환), 계정 단위 장애까지 대비하려면 Cloudflare R2.
복원: `scripts/restore_mariadb.sh kchart-20261215.sql.gz`

## 개발

```bash
python -m venv .venv && . .venv/bin/activate && pip install -e '.[dev]'
pytest                                   # 단위 테스트
docker run -d --name kc-maria -e MARIADB_ROOT_PASSWORD=root -e MARIADB_DATABASE=kchart \
  -e MARIADB_USER=kchart -e MARIADB_PASSWORD=kcpw -p 127.0.0.1:3307:3306 \
  -v $PWD/sql:/docker-entrypoint-initdb.d:ro mariadb:11.8 --collation-server=utf8mb4_unicode_ci
KCHART_IT=1 MARIADB_PORT=3307 MARIADB_PASSWORD=kcpw pytest   # DB 통합 테스트
```

## 국면·이벤트 태그 판정 (`src/kospi_regime`)

분류 정의서 v0.1의 1단 국면 5개와 2단 이벤트 태그 8개를 pandas로 판정한다. DB를 모르는 순수 함수 패키지이고,
`kchart.classify` 가 `daily_price` 를 읽어 `pipeline.run_one()` 을 부르고 `daily_regime`·`daily_tag` 에 기록한다.

| 모듈 | 내용 |
|---|---|
| `config.py` | 임계값 `Rules`, `RULE_VER`. 임계값을 바꾸면 RULE_VER를 올린다 |
| `indicators.py` | MA20/60/120, ATR14(Wilder), ADX14, 기울기60, 거래량비, 이격도, 신고·신저가 기준선 |
| `regime.py` | 국면 상태기계 (히스테리시스, 3일 확인, 급등·급락일 즉시 전환). 정의서에 없는 세부 해석은 파일 상단 주석 |
| `tags.py` | 이벤트 태그 8개 |
| `pipeline.py` | `run_one(df)`, `run_many(dict)`, `to_tag_rows(res)` |
| `collect.py` | 검증용 수집: 종목 목록(FDR GitHub 캐시) + 네이버 차트 수정주가. KRX 로그인 불필요 |
| `validate.py` | 국면 분포·전환 빈도·깜빡임·태그 빈도·민감도 통계와 차트 |

`kchart.collect.naver.load_histories_naver()` 는 pykrx(`ohlcv.load_history`) 대신 네이버 수정주가로 `daily_price` 를 채운다.

검증 리포트 (DB 없이 CSV 캐시로 동작, matplotlib 필요: `pip install -e '.[validation]'`):

```bash
python scripts/run_validation.py --cache data/prices --out out/validation   # report.html, eye_check_50.csv, sweep.csv
python scripts/run_validation.py --from-db --out out/validation              # daily_price(수집처 무관)에서 읽기
python scripts/run_validation.py --synthetic 60 --out out/synthetic          # 네트워크 없이 동작 확인
```
