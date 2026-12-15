#!/usr/bin/env bash
# MariaDB 일일 덤프 → VM 밖 오브젝트 스토리지(rclone 원격)로 업로드.
#
# 필요한 환경변수
#   MARIADB_HOST, MARIADB_PORT, MARIADB_USER, MARIADB_PASSWORD, MARIADB_DATABASE
#   BACKUP_REMOTE            예: backup:kchart-backup   (rclone 원격:버킷)
#   RCLONE_CONFIG_BACKUP_*   rclone 원격 설정(.env.example 참고, 설정 파일 없이 환경변수로)
#   BACKUP_RETENTION_DAYS    일일본 보관 일수(기본 35). 매월 1일 덤프는 monthly/ 에 따로 400일 보관
set -euo pipefail

: "${BACKUP_REMOTE:?BACKUP_REMOTE 미설정}"
DAY="${1:-$(TZ=Asia/Seoul date +%Y%m%d)}"
RET="${BACKUP_RETENTION_DAYS:-35}"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

CNF="$WORK/my.cnf"
umask 077
cat > "$CNF" <<CNF
[client]
host=${MARIADB_HOST:-mariadb}
port=${MARIADB_PORT:-3306}
user=${MARIADB_USER:-kchart}
password=${MARIADB_PASSWORD}
CNF

FILE="$WORK/kchart-${DAY}.sql.gz"
# --single-transaction: InnoDB 일관 스냅샷(잠금 없음). batch_run은 감사용이라 같이 백업.
mariadb-dump --defaults-extra-file="$CNF" \
  --single-transaction --quick --routines --triggers --hex-blob \
  --default-character-set=utf8mb4 "${MARIADB_DATABASE:-kchart}" | gzip -6 > "$FILE"

# 덤프가 끝까지 쓰였는지 확인(마지막 줄 'Dump completed')
if ! gzip -dc "$FILE" | tail -n 1 | grep -q "Dump completed"; then
  echo "덤프가 불완전합니다" >&2; exit 1
fi
SIZE=$(stat -c %s "$FILE")
echo "dump ok: $(basename "$FILE") ${SIZE} bytes"

rclone copyto "$FILE" "${BACKUP_REMOTE}/daily/$(basename "$FILE")" --s3-no-check-bucket
if [[ "${DAY:6:2}" == "01" ]]; then
  rclone copyto "$FILE" "${BACKUP_REMOTE}/monthly/$(basename "$FILE")" --s3-no-check-bucket
fi

# 보관 기간 지난 파일 정리
rclone delete "${BACKUP_REMOTE}/daily" --min-age "${RET}d"
rclone delete "${BACKUP_REMOTE}/monthly" --min-age 400d
echo "upload ok: ${BACKUP_REMOTE}"
