import datetime as dt
import json
import subprocess

import pytest

from kchart.deploy import publish as pub


@pytest.fixture()
def dirs(tmp_path):
    site = tmp_path / "repo_site"
    (site / "data").mkdir(parents=True)
    (site / "index.html").write_text("<html></html>")
    (site / "data" / "sample.json").write_text("{}")      # 저장소 샘플은 배포에 섞이지 않아야 함
    out = tmp_path / "out"
    (out / "site" / "data").mkdir(parents=True)
    (out / "site" / "data" / "summary.json").write_text(json.dumps({"asof": "2026-12-15"}))
    return site, out


def test_cloudflare_skips_without_credentials(dirs, monkeypatch):
    site, out = dirs
    for k in ("CF_PAGES_PROJECT", "CLOUDFLARE_API_TOKEN", "CLOUDFLARE_ACCOUNT_ID", "DEPLOY_TARGET"):
        monkeypatch.delenv(k, raising=False)
    assert pub.publish(dt.date(2026, 12, 15), site, out) == {"published": False}


def test_cloudflare_calls_wrangler(dirs, monkeypatch):
    site, out = dirs
    monkeypatch.setenv("CF_PAGES_PROJECT", "see-chart")
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", "secret-token")
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", "acc")
    seen = {}

    def fake_run(cmd, capture_output, text, env):
        d = cmd[3]
        seen["cmd"] = cmd
        seen["files"] = sorted(str(p.relative_to(d)) for p in __import__("pathlib").Path(d).rglob("*") if p.is_file())
        return subprocess.CompletedProcess(cmd, 0, "Deployment complete! https://abc.see-chart.pages.dev", "")
    monkeypatch.setattr(pub.subprocess, "run", fake_run)
    r = pub.publish(dt.date(2026, 12, 15), site, out)
    assert r["published"] and r["url"] == "https://abc.see-chart.pages.dev"
    assert "--project-name=see-chart" in seen["cmd"] and not any("secret" in c for c in seen["cmd"])
    assert seen["files"] == ["data/summary.json", "index.html"]


def test_requires_export(tmp_path, monkeypatch):
    monkeypatch.setenv("DEPLOY_TARGET", "cloudflare")
    with pytest.raises(FileNotFoundError):
        pub.publish(dt.date(2026, 12, 15), tmp_path, tmp_path)
