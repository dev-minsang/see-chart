# wrangler(Cloudflare Pages 배포)는 Node 22.19+ 가 필요한데 Debian 기본 nodejs 는 20 이라 공식 이미지에서 복사
FROM node:22-slim AS node

FROM apache/airflow:3.4.1-python3.12

USER root
# fonts-nanum: 검증 차트 한글, mariadb-client: 일일 덤프용, rclone: VM 밖 오브젝트 스토리지로 백업 업로드, git: DEPLOY_TARGET=github 대체 배포용
# (apt 저장소에 못 닿는 CI 환경에서는 --build-arg OS_PKGS=0 으로 건너뛸 수 있음)
ARG OS_PKGS=1
RUN if [ "$OS_PKGS" = "1" ]; then \
      apt-get update \
      && apt-get install -y --no-install-recommends mariadb-client rclone git fonts-nanum \
      && apt-get clean && rm -rf /var/lib/apt/lists/*; \
    fi
COPY --from=node /usr/local/bin/node /usr/local/bin/node
COPY --from=node /usr/local/lib/node_modules /usr/local/lib/node_modules
RUN ln -sf ../lib/node_modules/npm/bin/npm-cli.js /usr/local/bin/npm \
    && ln -sf ../lib/node_modules/npm/bin/npx-cli.js /usr/local/bin/npx \
    && npm install -g --no-fund --no-audit wrangler@4 \
    && npm cache clean --force
USER airflow

COPY --chown=airflow:root requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir \
      "apache-airflow==${AIRFLOW_VERSION}" \
      -r /tmp/requirements.txt \
      --constraint "https://raw.githubusercontent.com/apache/airflow/constraints-${AIRFLOW_VERSION}/constraints-3.12.txt"

# 분류·수집 패키지는 볼륨(/opt/kchart/src)으로 마운트해서 코드 수정 시 재빌드 없이 반영
ENV PYTHONPATH=/opt/kchart/src
