"""환경변수 기반 설정. 비밀값은 .env(커밋 금지)나 Airflow Variables가 아닌 컨테이너 환경변수로 받는다."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path


def _env(name: str, default: str | None = None) -> str:
    v = os.environ.get(name, default)
    if v is None:
        raise RuntimeError(f"환경변수 {name} 가 필요합니다")
    return v


@dataclass(frozen=True)
class DBConfig:
    host: str = field(default_factory=lambda: _env("MARIADB_HOST", "127.0.0.1"))
    port: int = field(default_factory=lambda: int(_env("MARIADB_PORT", "3306")))
    user: str = field(default_factory=lambda: _env("MARIADB_USER", "kchart"))
    password: str = field(default_factory=lambda: _env("MARIADB_PASSWORD", ""))
    database: str = field(default_factory=lambda: _env("MARIADB_DATABASE", "kchart"))


@dataclass(frozen=True)
class Settings:
    out_dir: Path = field(default_factory=lambda: Path(_env("KCHART_OUT_DIR", "./out")))
    history_years: int = field(default_factory=lambda: int(_env("KCHART_HISTORY_YEARS", "10")))
    min_listed_days: int = 120
    # 일일 수집에서 기준가 불일치를 수정주가 이벤트로 보는 허용 오차
    adjust_tolerance: float = 0.01
    # 종목 상세 JSON에 넣는 최근 거래일 수(차트 표시 범위)
    detail_days: int = field(default_factory=lambda: int(_env("KCHART_DETAIL_DAYS", "500")))
    # pykrx 호출 사이 대기(초). KRX 서버 부담을 줄이기 위함
    krx_sleep: float = field(default_factory=lambda: float(_env("KCHART_KRX_SLEEP", "0.5")))


def settings() -> Settings:
    return Settings()
