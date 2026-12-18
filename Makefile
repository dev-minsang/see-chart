# 맥·VM 공통 단축 명령. 실행은 모두 docker compose 안에서 한다(맥에 Python 패키지·Node 설치 불필요).
# --env-file: compose 의 ${...} 치환은 기본으로 docker/.env 를 읽으므로 저장소 루트 .env 를 명시
DC := docker compose -f docker/docker-compose.yml --env-file .env
RUN := $(DC) --profile tools run --rm tools

.PHONY: env build db up down ps logs shell check-fsc fsc-compare validate validate-report pages-project pages-check \
        site-export site-preview deploy deploy-only \
        commentary-plan commentary-submit commentary-collect compare-backfill compare-models test

env:               ## .env 준비(없으면 복사, 내부 비밀번호 랜덤 생성)
	python3 scripts/init_env.py

build:             ## 이미지 빌드(Airflow + Node/wrangler + 한글 폰트)
	$(DC) --profile tools build

db:                ## MariaDB만 기동(빠른 검증용)
	$(DC) up -d mariadb

up:                ## 전체 배치(Airflow + Postgres + MariaDB) 기동. UI http://localhost:8080
	$(DC) up -d --build

down:              ## 정지(데이터 유지)
	$(DC) down

ps:
	$(DC) ps

logs:
	$(DC) logs -f --tail=100

shell:             ## 도구 컨테이너 셸
	$(RUN) bash

check-fsc:         ## 공공데이터포털 키·데이터 범위 확인
	$(RUN) python scripts/check_fsc.py

fsc-compare:       ## 금융위 시세 API V2·V3 응답 비교(필드·값·과거 범위)
	$(RUN) python scripts/compare_fsc_versions.py $(ARGS)

validate:          ## 시세 백필 → 수정주가 → 국면 판정 → out/validation/report.html
	$(RUN) python scripts/local_validate.py

validate-report:   ## 적재는 두고 판정·리포트만 다시
	$(RUN) python scripts/local_validate.py --skip-load

pages-project:     ## Cloudflare Pages 프로젝트 만들기(한 번만)
	$(RUN) sh -c 'wrangler pages project create "$${CF_PAGES_PROJECT:-see-chart}" --production-branch="$${CF_PAGES_BRANCH:-main}"'

pages-check:       ## Cloudflare 토큰·프로젝트 확인(토큰은 출력하지 않음)
	$(RUN) sh -c 'wrangler whoami && wrangler pages project list'

site-export:       ## DB → 화면용 실데이터 JSON(out/batch/site/data). 기준일은 마지막 거래일
	$(RUN) python scripts/publish_site.py export

site-preview:      ## 실데이터로 합친 사이트를 http://localhost:8000 에서 미리보기(Ctrl+C 로 종료)
	$(DC) --profile tools run --rm -p 127.0.0.1:8000:8000 tools python scripts/publish_site.py preview

deploy:            ## 실데이터 JSON 내보내기 + Cloudflare Pages 배포
	$(RUN) python scripts/publish_site.py deploy

deploy-only:       ## 내보내기 없이 이미 만든 JSON 그대로 배포
	$(RUN) python scripts/publish_site.py deploy --skip-export

commentary-plan:   ## 과거 해설 백필: 대상 집계 + 시험 5건. START= END= 기간, NAME=haiku ALL=1 은 모델 비교용 별도 실행
	$(RUN) python scripts/commentary_backfill.py plan --budget $${BUDGET:-80} $${START:+--start $$START} $${END:+--end $$END} $${NAME:+--run $$NAME} $${ALL:+--all}

commentary-submit: ## 예산만큼 Message Batches 제출
	$(RUN) python scripts/commentary_backfill.py submit --budget $${BUDGET:-80} $${NAME:+--run $$NAME}

commentary-collect: ## 끝난 배치 결과를 검증해 DB·JSONL 저장(다시 실행해도 안전)
	$(RUN) python scripts/commentary_backfill.py collect $${NAME:+--run $$NAME}

compare-backfill:  ## 두 백필 결과 비교(API 호출 없음). A= B= 로 JSONL 경로 지정
	$(RUN) python scripts/compare_datasets.py $${A:-out/commentary_backfill/dataset.jsonl} $${B:-out/commentary_backfill_haiku/dataset.jsonl}

MODELS ?= mistral:mistral-large-latest claude-haiku-5-5
compare-models:    ## 백필(Sonnet) 해설과 같은 입력으로 다른 모델 비교. MODELS="..." N=20
	$(RUN) python scripts/compare_models.py --models $(MODELS) --n $${N:-20}

test:              ## 단위 테스트
	$(RUN) python -m pytest -q
