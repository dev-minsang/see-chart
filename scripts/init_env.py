"""`.env` 준비: 없으면 .env.example 을 복사하고, 비어 있는 내부용 비밀값만 랜덤으로 채운다.

    python3 scripts/init_env.py      # 맥 기본 python3 로 충분(표준 라이브러리만 사용)

외부에서 받아야 하는 값(DATA_GO_KR_SERVICE_KEY, CLOUDFLARE_*, ANTHROPIC_API_KEY 등)은 건드리지 않고
비어 있는 것만 목록으로 알려 준다. 값은 화면에 출력하지 않는다.
"""
from __future__ import annotations

import base64
import os
import secrets
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ENV, EXAMPLE = ROOT / ".env", ROOT / ".env.example"

GENERATED = {
    "FERNET_KEY": lambda: base64.urlsafe_b64encode(os.urandom(32)).decode(),
    "AIRFLOW_JWT_SECRET": lambda: secrets.token_hex(24),
    "AIRFLOW_META_DB_PASSWORD": lambda: secrets.token_hex(16),   # 영숫자만(URL 인코딩 회피)
    "MARIADB_ROOT_PASSWORD": lambda: secrets.token_hex(16),
    "MARIADB_PASSWORD": lambda: secrets.token_hex(16),
}
# 비어 있으면 알려 줄 외부 값 (없어도 기동은 되지만 해당 단계가 건너뛰어짐)
EXTERNAL = {
    "DATA_GO_KR_SERVICE_KEY": "시세 수집(필수)",
    "CLOUDFLARE_API_TOKEN": "화면 배포",
    "CLOUDFLARE_ACCOUNT_ID": "화면 배포",
    "ANTHROPIC_API_KEY": "LLM 해설(Claude)",
}


def main() -> None:
    if not ENV.exists():
        shutil.copy(EXAMPLE, ENV)
        print(".env 를 .env.example 에서 만들었습니다.")
    lines = ENV.read_text().splitlines()
    filled, values = [], {}
    for i, line in enumerate(lines):
        if "=" not in line or line.lstrip().startswith("#"):
            continue
        k, v = line.split("=", 1)
        k = k.strip()
        if k in GENERATED and not v.strip():
            lines[i] = f"{k}={GENERATED[k]()}"
            filled.append(k)
        values[k] = lines[i].split("=", 1)[1].strip()
    ENV.write_text("\n".join(lines) + "\n")
    os.chmod(ENV, 0o600)
    # `cd docker && docker compose ...` 로 실행해도 ${...} 치환이 같은 값을 읽도록 docker/.env 링크(git 제외)
    link = ROOT / "docker" / ".env"
    if not link.exists() and not link.is_symlink():
        link.symlink_to(Path("..") / ".env")
    if filled:
        print("랜덤으로 채움:", ", ".join(filled))
    missing = [f"{k} ({why})" for k, why in EXTERNAL.items() if not values.get(k)]
    if missing:
        print("직접 채워야 할 값:", "; ".join(missing))
    else:
        print("필요한 값이 모두 있습니다.")


if __name__ == "__main__":
    main()
