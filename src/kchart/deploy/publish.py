"""정적 사이트 배포: site/ 화면 파일(site/data 샘플 제외) + 배치가 생성한 data/ 를 합쳐 올린다.

배포 대상(DEPLOY_TARGET)
- cloudflare (기본): Cloudflare Pages Direct Upload. `wrangler pages deploy` 로 올린다.
  무료 플랜도 상업적 이용 가능(광고 대비), 개인 도메인은 Cloudflare 대시보드에서 프로젝트에 연결.
  필요: CLOUDFLARE_API_TOKEN(권한: Account › Cloudflare Pages › Edit), CLOUDFLARE_ACCOUNT_ID, CF_PAGES_PROJECT
- github: 별도 공개 저장소(PAGES_REPO)의 gh-pages 브랜치로 force-push (예전 방식, 대체 수단)
- none: 생성만 하고 올리지 않음
필요한 값이 비어 있으면 실패 대신 경고를 남기고 건너뛴다(로컬 실행용).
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

MARKER = "summary.json"   # export 가 끝났는지 확인하는 파일


def _assemble(site_dir: Path, data_dir: Path, dest: Path) -> None:
    if site_dir.exists():
        shutil.copytree(site_dir, dest, ignore=shutil.ignore_patterns("data", ".gitkeep"))
    else:
        dest.mkdir(parents=True)
    shutil.copytree(data_dir, dest / "data", dirs_exist_ok=True)
    # 검색 노출용 정적 페이지(/s/{코드}/, sitemap.xml, robots.txt)는 data/ 로부터 만든다
    from ..export.seo_pages import build as build_seo_pages
    build_seo_pages(dest)


def _cloudflare(site: Path, as_of: dt.date) -> dict:
    project = os.environ.get("CF_PAGES_PROJECT")
    if not (project and os.environ.get("CLOUDFLARE_API_TOKEN") and os.environ.get("CLOUDFLARE_ACCOUNT_ID")):
        log.warning("CF_PAGES_PROJECT/CLOUDFLARE_API_TOKEN/CLOUDFLARE_ACCOUNT_ID 미설정: 배포 건너뜀")
        return {"published": False}
    branch = os.environ.get("CF_PAGES_BRANCH", "main")   # 프로젝트의 production 브랜치와 같아야 본 도메인에 반영
    cmd = ["wrangler", "pages", "deploy", str(site), f"--project-name={project}", f"--branch={branch}",
           f"--commit-message=data {as_of.isoformat()}", "--commit-dirty=true"]
    # 토큰은 환경변수로만 넘긴다(argv·로그에 남지 않게)
    r = subprocess.run(cmd, capture_output=True, text=True, env={**os.environ, "WRANGLER_SEND_METRICS": "false"})
    if r.returncode != 0:
        raise RuntimeError(f"wrangler pages deploy 실패: {r.stderr[-1500:]}")
    url = next((w for w in r.stdout.split() if w.startswith("https://")), None)
    log.info("Cloudflare Pages 배포 완료: %s (%s)", project, url)
    return {"published": True, "target": "cloudflare", "project": project, "url": url}


def _git(args: list[str], cwd: Path, env: dict) -> None:
    subprocess.run(["git", *args], cwd=cwd, env=env, check=True, capture_output=True, text=True)


def _github(site: Path, as_of: dt.date) -> dict:
    repo, token = os.environ.get("PAGES_REPO"), os.environ.get("PAGES_TOKEN")
    branch = os.environ.get("PAGES_BRANCH", "gh-pages")
    if not repo or not token:
        log.warning("PAGES_REPO/PAGES_TOKEN 미설정: 배포 건너뜀")
        return {"published": False}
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
    log.info("GitHub Pages 배포 완료: %s@%s", repo, branch)
    return {"published": True, "target": "github", "repo": repo}


def publish(as_of: dt.date, site_dir: Path, out_dir: Path | None = None) -> dict:
    target = os.environ.get("DEPLOY_TARGET", "cloudflare").lower()
    data_dir = Path(out_dir or settings().out_dir) / "site" / "data"
    if target == "none":
        log.info("DEPLOY_TARGET=none: 배포 건너뜀 (생성물: %s)", data_dir)
        return {"published": False}
    if not (data_dir / MARKER).exists():
        raise FileNotFoundError(f"{data_dir}/{MARKER} 없음: export 단계가 먼저 성공해야 함")
    with tempfile.TemporaryDirectory() as td:
        site = Path(td) / "site"
        _assemble(site_dir, data_dir, site)
        if target == "github":
            return _github(site, as_of)
        return _cloudflare(site, as_of)
