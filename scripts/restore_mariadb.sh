#!/usr/bin/env bash
# 백업 복원(수동). 사용: scripts/restore_mariadb.sh kchart-20261215.sql.gz [daily|monthly]
# VM 호스트에서 실행: docker compose 프로젝트의 mariadb 컨테이너로 흘려 넣는다.
set -euo pipefail
NAME="${1:?파일명}"; KIND="${2:-daily}"
cd "$(dirname "$0")/../docker"
docker compose run --rm --no-deps -T airflow-scheduler \
  rclone cat "${BACKUP_REMOTE:-backup:kchart-backup}/${KIND}/${NAME}" \
  | gzip -dc \
  | docker compose exec -T mariadb sh -c 'mariadb -uroot -p"$MARIADB_ROOT_PASSWORD" "$MARIADB_DATABASE"'
echo "restored ${NAME}"
