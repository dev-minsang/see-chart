"""배치 기준일 계산. Airflow 3의 cron 스케줄은 logical_date가 실행 시각이므로 KST 날짜를 그대로 쓴다."""
from __future__ import annotations

import datetime as dt

import pendulum

KST = pendulum.timezone("Asia/Seoul")


def trade_date_of(logical_date) -> dt.date:
    return pendulum.instance(logical_date).in_timezone(KST).date()


def years_ago(d: dt.date, years: int) -> dt.date:
    try:
        return d.replace(year=d.year - years)
    except ValueError:  # 2월 29일
        return d.replace(year=d.year - years, day=28)
