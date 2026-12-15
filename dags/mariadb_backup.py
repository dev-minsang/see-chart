"""MariaDB 일일 덤프를 VM 밖 무료 오브젝트 스토리지로 업로드.

매일 03:30 KST. 대상 원격은 BACKUP_REMOTE(rclone) 환경변수로 정한다.
기본 권장: Oracle Cloud Object Storage(상시 무료 20GB, S3 호환 API).
계정 단위 장애까지 대비하려면 Cloudflare R2(무료 10GB)로 바꾸면 된다.
"""
from __future__ import annotations

import pendulum
from airflow.sdk import dag, task
from airflow.timetables.trigger import CronTriggerTimetable

from _common import DEFAULT_ARGS


@dag(
    dag_id="mariadb_backup",
    schedule=CronTriggerTimetable("30 3 * * *", timezone="Asia/Seoul"),
    start_date=pendulum.datetime(2026, 12, 1, tz="Asia/Seoul"),
    catchup=False,
    max_active_runs=1,
    default_args=DEFAULT_ARGS,
    tags=["kchart", "ops"],
    doc_md=__doc__,
)
def mariadb_backup():

    @task.bash
    def dump_and_upload() -> str:
        return "bash /opt/kchart/scripts/backup_mariadb.sh"

    dump_and_upload()


mariadb_backup()
