import json
import shutil
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from kchart.export import seo_pages as sp

SAMPLE = Path(__file__).resolve().parents[1] / "site" / "data"


@pytest.fixture()
def site(tmp_path):
    d = tmp_path / "site"
    shutil.copytree(SAMPLE, d / "data")
    return d


def _unsample(site: Path) -> None:
    """저장소 샘플을 실데이터처럼(sample:false) 바꿔 색인 대상 경로를 시험한다."""
    for f in [site / "data" / "summary.json", *(site / "data" / "stocks").glob("*.json")]:
        d = json.loads(f.read_text())
        d["sample"] = False
        f.write_text(json.dumps(d, ensure_ascii=False))


def test_real_data_pages_sitemap_robots(site, monkeypatch):
    monkeypatch.delenv("SITE_URL", raising=False)
    _unsample(site)
    res = sp.build(site, "https://example.kr/")
    idx = json.loads((site / "data" / "stocks" / "index.json").read_text())
    n = len(idx["stocks"])
    assert res == {"pages": n, "base": "https://example.kr", "sample": False, "sitemap": True}

    t = idx["stocks"][0]["t"]
    page = (site / "s" / t / "index.html").read_text()
    d = json.loads((site / "data" / "stocks" / f"{t}.json").read_text())
    assert f"<title>{d['name']}({t}) 주가 차트 국면:" in page
    assert f'<link rel="canonical" href="https://example.kr/s/{t}/">' in page
    assert 'name="robots"' not in page
    assert "투자 권유" in page and "출처:" in page and "/privacy.html" in page
    assert f"/stock.html?t={t}" in page            # 대화형 차트로 가는 길
    assert "BreadcrumbList" in page
    for bad in ("매수", "매도", "목표가", "전망"):
        assert bad not in page

    assert (site / "s" / "index.html").read_text().count('href="/s/') >= n
    locs = [u.text for u in ET.parse(site / "sitemap.xml").getroot().iter("{http://www.sitemaps.org/schemas/sitemap/0.9}loc")]
    assert "https://example.kr/" in locs and f"https://example.kr/s/{t}/" in locs and len(locs) == n + len(sp.STATIC_PAGES)
    assert "Sitemap: https://example.kr/sitemap.xml" in (site / "robots.txt").read_text()


def test_sample_data_is_noindex(site, monkeypatch):
    monkeypatch.setenv("SITE_URL", "https://example.kr")
    res = sp.build(site)
    assert res["sample"] is True and res["sitemap"] is False
    assert not (site / "sitemap.xml").exists()
    assert (site / "robots.txt").read_text() == "User-agent: *\nDisallow: /\n"
    t = json.loads((site / "data" / "stocks" / "index.json").read_text())["stocks"][0]["t"]
    assert '<meta name="robots" content="noindex">' in (site / "s" / t / "index.html").read_text()


def test_base_from_cloudflare_project(monkeypatch):
    monkeypatch.delenv("SITE_URL", raising=False)
    monkeypatch.setenv("CF_PAGES_PROJECT", "see-chart")
    assert sp.base_url() == "https://see-chart.pages.dev"
    monkeypatch.delenv("CF_PAGES_PROJECT")
    assert sp.base_url() is None


def test_no_base_skips_canonical(site, monkeypatch):
    monkeypatch.delenv("SITE_URL", raising=False)
    monkeypatch.delenv("CF_PAGES_PROJECT", raising=False)
    _unsample(site)
    res = sp.build(site)
    assert res["sitemap"] is False and not (site / "sitemap.xml").exists()
    t = json.loads((site / "data" / "stocks" / "index.json").read_text())["stocks"][0]["t"]
    assert "canonical" not in (site / "s" / t / "index.html").read_text()


def test_escapes_html_and_description_length():
    d = {"ticker": "000999", "name": "<b>가짜</b>&", "asof": "2026-12-15", "rule_ver": "v0.2",
         "last": {"close": 1000, "chg_pct": 1.0}, "regime": {"code": "UP_TURN", "since": "2026-12-01"},
         "tags_today": ["SURGE", "VOL_SPIKE", "HIGH_52W", "BOX_BREAK", "GAP_UP"],
         "patterns": [{"pattern": "DOUBLE_BOTTOM", "status": "CONFIRMED"}, {"pattern": "TRIANGLE", "status": "FORMING"}],
         "commentary": {"title": "</script><x>", "body": "본문", "source": "llm"},
         "indicators": {}, "regime_history": [], "series": {}, "data_source": {"name": "금융위원회, 공공데이터포털"}}
    html = sp.stock_page(d, "https://example.kr", noindex=False)
    assert "<b>가짜</b>" not in html and "&lt;b&gt;가짜&lt;/b&gt;&amp;" in html
    assert "</script><x>" not in html
    assert len(sp.description_of(d)) <= 160


def test_missing_data_is_noop(tmp_path):
    assert sp.build(tmp_path) == {"pages": 0}
