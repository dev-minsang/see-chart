"""정적 사이트 배포: site/ 화면 파일(site/data 제외) + 배치가 생성한 data/ 를 공개 Pages 저장소의 브랜치로 force-push.

- 코드 저장소는 비공개로 두고, 화면만 별도 공개 저장소(PAGES_REPO)에서 GitHub Pages로 서빙한다
  (무료 계정은 비공개 저장소에서 Pages를 쓸 수 없음).
- 매일 커밋 1개짜리 orphan 브랜치로 덮어써 저장소 용량이 쌓이지 않게 한다.
- 토큰은 해당 저장소 하나에만 Contents 쓰기 권한을 준 fine-grained PAT. argv에 남지 않게
  GIT_CONFIG_* 환경변수로 헤더를 넘긴다.
"""
from __future__ import annotations

import base64
import datetime as dt
import logging
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from ..config import settings

log = logging.getLogger(__name__)


def _git(args: list[str], cwd: Path, env: dict) -> None:
    subprocess.run(["git", *args], cwd=cwd, env=env, check=True, capture_output=True, text=True)


def publish(as_of: dt.date, site_dir: Path, out_dir: Path | None = None) -> dict:
    repo = os.environ.get("PAGES_REPO")            # 예: dev-minsang/kospi-chart-site
    token = os.environ.get("PAGES_TOKEN")
    branch = os.environ.get("PAGES_BRANCH", "gh-pages")
    data_dir = Path(out_dir or settings().out_dir) / "site" / "data"
    if not repo or not token:
        log.warning("PAGES_REPO/PAGES_TOKEN 미설정: 배포 건너뜀 (생성물: %s)", data_dir)
        return {"published": False}
    if not (data_dir / "meta.json").exists():
        raise FileNotFoundError(f"{data_dir}/meta.json 없음: export 단계가 먼저 성공해야 함")

    with tempfile.TemporaryDirectory() as td:
        site = Path(td) / "site"
        if site_dir.exists():
            # 저장소의 site/data(샘플)는 빼고 배치 생성물로 채운다
            shutil.copytree(site_dir, site, ignore=shutil.ignore_patterns("data"))
        else:
            site.mkdir()
        shutil.copytree(data_dir, site / "data", dirs_exist_ok=True)
        (site / ".nojekyll").write_text("")
        if cname := os.environ.get("PAGES_CNAME"):
            (site / "CNAME").write_text(cname + "\n")

        auth = base64.b64encode(f"x-access-token:{token}".encode()).decode()
        env = {**os.environ,
               "GIT_CONFIG_COUNT": "1",
               "GIT_CONFIG_KEY_0": "http.https://github.com/.extraheader",
               "GIT_CONFIG_VALUE_0": f"AUTHORIZATION: basic {auth}",
               "GIT_AUTHOR_NAME": "kchart-bot", "GIT_AUTHOR_EMAIL": "kchart-bot@users.noreply.github.com",
               "GIT_COMMITTER_NAME": "kchart-bot", "GIT_COMMITTER_EMAIL": "kchart-bot@users.noreply.github.com"}
        _git(["init", "-q", "-b", branch], site, env)
        _git(["add", "-A"], site, env)
        _git(["commit", "-q", "-m", f"data {as_of.isoformat()}"], site, env)
        _git(["push", "-q", "--force", f"https://github.com/{repo}.git", f"{branch}:{branch}"], site, env)
    log.info("배포 완료: %s@%s (%s)", repo, branch, as_of)
    return {"published": True, "repo": repo, "branch": branch}
