"""검색 노출용 정적 페이지 생성 — 화면용 JSON(data/)을 읽어 검색엔진이 바로 읽을 HTML을 만든다.

배포 직전 조립된 사이트 폴더(site/ + data/)에 아래를 덧붙인다. DB 를 다시 읽지 않으므로
export 가 끝난 data/ 만 있으면 어디서든(미리보기·배포·테스트) 같은 결과가 나온다.

  s/index.html                 전체 종목 목록(국면별). 크롤러가 종목 페이지를 따라갈 수 있는 허브
  s/{코드}/index.html          종목별 정적 페이지(title·description·본문·canonical·구조화 데이터)
  sitemap.xml                  홈·분류 기준·패턴·고지 페이지 + 종목 페이지(lastmod=기준일)
  robots.txt                   전체 허용 + sitemap 위치

- 기준 주소는 SITE_URL(예: https://see-chart.kr). 없으면 CF_PAGES_PROJECT 로 https://{프로젝트}.pages.dev.
  둘 다 없으면 canonical·sitemap 은 만들 수 없으므로 종목 페이지만 만들고 경고한다.
- 샘플 데이터(sample:true)면 모든 페이지에 noindex 를 넣고 sitemap 을 비운다(가상 종목이 검색에 나가지 않게).
- 문구는 "현재 국면 진단"으로만 쓴다. 예측·추천·매매 표현 금지(프로젝트 원칙). 해설은 verified 된 것만 JSON 에 있다.
"""
from __future__ import annotations

import html
import json
import logging
import os
from pathlib import Path
from urllib.parse import quote

log = logging.getLogger(__name__)

SITE_NAME = "see-chart"
STOCK_DIR = "s"                     # 종목 페이지 경로 /s/{코드}/ (사이트 개편안과 맞춤)
CHART_PAGE = "/stock.html?t={t}"   # 대화형 차트 화면(v1). 디자인 버전을 하나로 고르면 여기만 바꾼다.

REGIME = {
    "UP_STRONG": ("대세 상승", "▲▲", "이동평균선이 정배열로 위로 벌어진 채 오르는 상태"),
    "UP_TURN": ("상승 전환", "▲", "하락이나 횡보를 벗어나 오르기 시작했지만 장기 배열은 아직 완성 전인 상태"),
    "RANGE": ("횡보", "▶", "뚜렷한 방향 없이 일정 범위를 오가는 상태"),
    "DOWN_TURN": ("하락 전환", "▼", "상승이나 횡보에서 꺾여 내리기 시작했지만 장기 배열은 아직 유지되는 상태"),
    "DOWN_STRONG": ("대세 하락", "▼▼", "이동평균선이 역배열로 아래로 벌어진 채 내리는 상태"),
    "NA": ("데이터 부족", "·", "상장 120거래일이 지나지 않아 국면을 정하지 않은 상태"),
}
REGIME_ORDER = ["UP_STRONG", "UP_TURN", "RANGE", "DOWN_TURN", "DOWN_STRONG", "NA"]
TAG = {
    "SURGE": "급등", "PLUNGE": "급락", "VOL_SPIKE": "거래량 폭증", "HIGH_52W": "52주 신고가",
    "LOW_52W": "52주 신저가", "BOX_BREAK": "박스권 돌파", "PULLBACK": "눌림목", "REBOUND": "기술적 반등",
    "GAP_UP": "상승 갭", "GAP_DOWN": "하락 갭",
}
PATTERN = {"DOUBLE_BOTTOM": "쌍바닥", "DOUBLE_TOP": "쌍봉", "HEAD_SHOULDERS": "헤드앤숄더", "TRIANGLE": "삼각수렴"}
STATUS = {"FORMING": "형성 중", "CONFIRMED": "완성", "INVALID": "무효"}

# sitemap 에 넣는 고정 페이지(Cloudflare Pages 는 .html 을 뗀 주소로 308 리다이렉트하므로 뗀 주소를 쓴다)
STATIC_PAGES = [("/", "daily", "1.0"), ("/s/", "daily", "0.8"), ("/patterns", "daily", "0.6"),
                ("/guide", "monthly", "0.5"), ("/disclaimer", "yearly", "0.2"), ("/privacy", "yearly", "0.2")]

DISCLAIMER = ("과거 일봉을 공개된 규칙으로 분류한 현재 국면 진단이며 투자 권유·예측·추천이 아닙니다. "
              "해설은 AI가 계산된 지표만 인용해 쓰고, 투자 판단과 책임은 이용자에게 있습니다.")


# ---------------------------------------------------------------- 작은 도구
e = html.escape


def base_url() -> str | None:
    url = os.environ.get("SITE_URL", "").strip().rstrip("/")
    if url:
        return url
    if project := os.environ.get("CF_PAGES_PROJECT", "").strip():
        return f"https://{project}.pages.dev"
    return None


def won(v) -> str:
    return "–" if v is None else f"{round(v):,}"


def pct(v, digits: int = 2) -> str:
    if v is None:
        return "–"
    sign = "+" if v > 0 else "−" if v < 0 else ""
    return f"{sign}{abs(v):.{digits}f}%"


def dot(iso: str | None) -> str:
    return iso[:10].replace("-", ".") if iso else ""


def regime_ko(code: str | None) -> str:
    return REGIME.get(code or "NA", (code or "", "", ""))[0]


def badge(code: str | None) -> str:
    code = code if code in REGIME else "NA"
    ko, arrow, _ = REGIME[code]
    return f'<span class="badge ph-{code}"><span class="dot"></span>{arrow} {ko}</span>'


def cut(text: str, n: int) -> str:
    return text if len(text) <= n else text[: n - 1].rstrip() + "…"


# ---------------------------------------------------------------- 문구
def title_of(d: dict) -> str:
    return f"{d['name']}({d['ticker']}) 주가 차트 국면: {regime_ko(d['regime']['code'])} · {SITE_NAME}"


def description_of(d: dict) -> str:
    r, last = d["regime"], d.get("last") or {}
    parts = [f"{d['name']}({d['ticker']}) 일봉 기준 {dot(d['asof'])} 현재 '{regime_ko(r['code'])}' 국면"
             + (f"({dot(r['since'])}부터)" if r.get("since") else "") + "."]
    if last.get("close") is not None:
        parts.append(f"종가 {won(last['close'])}원({pct(last.get('chg_pct'))}).")
    if tags := [TAG.get(t, t) for t in d.get("tags_today") or []]:
        parts.append(f"이벤트: {', '.join(tags)}.")
    if pats := [f"{PATTERN.get(p['pattern'], p['pattern'])} {STATUS.get(p['status'], '')}"
                for p in d.get("patterns") or [] if p.get("status") != "INVALID"]:
        parts.append(f"패턴: {', '.join(pats)}.")
    parts.append("예측·추천이 아닌 현재 국면 진단.")
    return cut(" ".join(parts), 160)


def summary_sentence(d: dict) -> str:
    r = d["regime"]
    code = r["code"] if r["code"] in REGIME else "NA"
    s = f"{e(d['name'])}의 일봉은 {dot(d['asof'])} 장 마감 기준 <b>{regime_ko(code)}</b> 국면입니다"
    if r.get("since"):
        s += f"({dot(r['since'])}부터)"
    s += f". {REGIME[code][2]}입니다."
    if r.get("changed_today") and r.get("prev"):
        s += f" 이날 {regime_ko(r['prev'])}에서 {regime_ko(code)}(으)로 바뀌었습니다."
    return s


# ---------------------------------------------------------------- 공통 틀
HEAD_COMMON = """<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="color-scheme" content="light dark">
<script>try{var t=localStorage.getItem('theme');if(t==='dark'||t==='light')document.documentElement.setAttribute('data-theme',t)}catch(e){}</script>
<link rel="icon" href="/assets/favicon.svg" type="image/svg+xml">
<link rel="preconnect" href="https://cdn.jsdelivr.net" crossorigin>
<link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/@fontsource/ibm-plex-sans-kr@5.3.1/400.css">
<link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/@fontsource/ibm-plex-sans-kr@5.3.1/500.css">
<link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/@fontsource/ibm-plex-sans-kr@5.3.1/700.css">
<link rel="stylesheet" href="/assets/app.css">
<link rel="stylesheet" href="/assets/readable.css">
<link rel="stylesheet" href="/assets/static.css">"""

HEADER = """<header class="topbar"><div class="topbar-in">
  <a class="wordmark" href="/index.html" aria-label="see-chart 첫 화면"><span class="bars" aria-hidden="true"><i></i><i></i><i></i><i></i><i></i></span>see-chart</a>
  <nav class="sp-nav" aria-label="주 메뉴"><a href="/stocks">전체 종목</a></nav>
</div></header>"""


def footer(src: dict | None, asof: str, rule_ver: str | None) -> str:
    src = src or {}
    name = e(src.get("name") or "표기 준비 중")
    if src.get("url"):
        name = f'<a href="{e(src["url"])}" rel="noopener" target="_blank">{name}</a>'
    note = f" · {e(src['note'])}" if src.get("note") else ""
    return f"""<footer class="site">
  <div><b>see-chart</b> · 코스피 보통주 일봉 국면 진단</div>
  <div>출처: {name}{note}. 분류·지표·해설은 see-chart가 원 시세로 계산한 값입니다.</div>
  <div>{e(DISCLAIMER)}</div>
  <div>기준일 {dot(asof)} 장 마감{f' · 규칙 {e(rule_ver)}' if rule_ver else ''}</div>
  <div><a href="/guide.html">판정 기준</a> · <a href="/patterns.html">패턴 탐색</a> · <a href="/s/">종목 색인</a> · <a href="/disclaimer.html">투자 유의 고지</a> · <a href="/privacy.html">개인정보처리방침</a></div>
</footer>"""


def page(*, title: str, desc: str, path: str, base: str | None, noindex: bool, body: str,
         jsonld: list[dict] | None = None, og_type: str = "website") -> str:
    meta = [f"<title>{e(title)}</title>", f'<meta name="description" content="{e(desc)}">']
    if noindex:
        meta.append('<meta name="robots" content="noindex">')
    if base:
        url = base + path
        meta += [f'<link rel="canonical" href="{e(url)}">', f'<meta property="og:url" content="{e(url)}">']
    meta += [f'<meta property="og:type" content="{og_type}">', f'<meta property="og:site_name" content="{SITE_NAME}">',
             f'<meta property="og:title" content="{e(title)}">', f'<meta property="og:description" content="{e(desc)}">',
             '<meta property="og:locale" content="ko_KR">', '<meta name="twitter:card" content="summary">']
    for obj in jsonld or []:
        # </script> 가 끼어들지 않게 '<' 를 이스케이프
        meta.append('<script type="application/ld+json">'
                    + json.dumps(obj, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
                    + "</script>")
    return ("<!doctype html>\n<html lang=\"ko\">\n<head>\n" + HEAD_COMMON + "\n" + "\n".join(meta)
            + "\n</head>\n<body>\n" + HEADER + "\n" + body + "\n</body>\n</html>\n")


def breadcrumb(base: str | None, items: list[tuple[str, str]]) -> dict | None:
    if not base:
        return None
    return {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": i + 1, "name": n, "item": base + p} for i, (n, p) in enumerate(items)]}


# ---------------------------------------------------------------- 종목 페이지
def stock_body(d: dict) -> str:
    t, last, ind = d["ticker"], d.get("last") or {}, d.get("indicators") or {}
    chg = last.get("chg_pct")
    chg_cls = "up" if (chg or 0) > 0 else "down" if (chg or 0) < 0 else "flat"
    out = [f"""<main class="wrap sp-main">
<nav class="sp-crumb" aria-label="위치"><a href="/index.html">홈</a> › <a href="/s/">전체 종목</a> › <span>{e(d['name'])}</span></nav>
<article>
<header class="sp-title">
  <h1>{e(d['name'])} <span class="sp-code">{e(t)}</span> 차트 국면 진단</h1>
  <p class="sp-lead">{badge(d['regime']['code'])} <span class="num">{won(last.get('close'))}원</span> <span class="{chg_cls} num">{pct(chg)}</span> <span class="muted small">{dot(d['asof'])} 종가</span></p>
  <p>{summary_sentence(d)}</p>
  <p><a class="sp-btn" href="{e(CHART_PAGE.format(t=quote(t)))}">대화형 차트로 보기</a></p>
</header>"""]

    c = d.get("commentary")
    if c and c.get("body"):
        when = f"해설 ({dot(d['asof'])} 작성)" if c.get("today", True) or not c.get("date") else f"해설 ({dot(str(c['date']))} 국면 전환 때 작성)"
        out.append(f"""<section class="card sp-sec"><h2>{e(when)}</h2>
  <h3>{e(c.get('title') or '')}</h3><p>{e(c['body'])}</p>
  <p class="muted small">{'AI 해설' if c.get('source') == 'llm' else '규칙 기반 해설'}: 계산된 지표만 인용하며, 숫자는 입력값과 대조해 검증했습니다.</p>
</section>""")

    tags = d.get("tags_today") or []
    pats = d.get("patterns") or []
    rows = []
    if tags:
        rows.append(f"<tr><td>이벤트</td><td>{e(', '.join(TAG.get(x, x) for x in tags))}</td></tr>")
    for p in pats:
        name = PATTERN.get(p.get("pattern"), p.get("pattern"))
        st = STATUS.get(p.get("status"), p.get("status") or "")
        when = f" ({dot(p.get('status_date'))})" if p.get("status_date") else ""
        rows.append(f"<tr><td>차트 패턴</td><td>{e(name)} · {e(st)}{when}</td></tr>")
    if not rows:
        rows.append("<tr><td>이벤트·패턴</td><td>없음</td></tr>")
    out.append(f"""<section class="card sp-sec"><h2>이벤트와 패턴</h2>
<table class="ind"><tbody>{''.join(rows)}</tbody></table></section>""")

    close = last.get("close")

    def gap(ma):
        return f" <span class=\"muted small\">(종가 대비 {pct((close / ma - 1) * 100, 1)})</span>" if ma and close else ""
    ind_rows = [
        ("20일 이동평균", f"{won(ind.get('ma20'))}원{gap(ind.get('ma20'))}"),
        ("60일 이동평균", f"{won(ind.get('ma60'))}원{gap(ind.get('ma60'))}"),
        ("120일 이동평균", f"{won(ind.get('ma120'))}원{gap(ind.get('ma120'))}"),
        ("52주 최고 / 최저", f"{won(ind.get('hi250'))}원 / {won(ind.get('lo250'))}원"),
        ("ATR(14) 변동폭", f"{won(ind.get('atr14'))}원" + (f" (종가의 {ind['atr_pct']:.2f}%)" if ind.get("atr_pct") is not None else "")),
        ("ADX(14) 추세 강도", "–" if ind.get("adx14") is None else f"{ind['adx14']:.1f}"),
        ("60일선 기울기", "–" if ind.get("slope60") is None else f"{ind['slope60']:+.2f} ATR"),
        ("거래량 / 20일 평균", "–" if ind.get("vol_ratio") is None else f"{ind['vol_ratio']:.2f}배"),
    ]
    out.append('<section class="card sp-sec"><h2>주요 지표</h2><table class="ind"><tbody>'
               + "".join(f"<tr><td>{k}</td><td>{v}</td></tr>" for k, v in ind_rows) + "</tbody></table></section>")

    hist = (d.get("regime_history") or [])[:8]
    if hist:
        hrows = "".join(
            f"<tr><td>{dot(h.get('start'))} ~ {dot(h.get('end')) if h.get('end') else '현재'}</td><td>{badge(h.get('regime'))}</td></tr>"
            for h in hist)
        out.append(f'<section class="card sp-sec"><h2>국면 이력</h2><table class="ind"><tbody>{hrows}</tbody></table></section>')

    s = d.get("series") or {}
    n = min(10, len(s.get("d") or []))
    if n:
        idx = range(len(s["d"]) - 1, len(s["d"]) - 1 - n, -1)
        prow = "".join(
            f"<tr><td>{dot(str(s['d'][i]))}</td><td>{won(s['o'][i])}</td><td>{won(s['h'][i])}</td>"
            f"<td>{won(s['l'][i])}</td><td><b>{won(s['c'][i])}</b></td><td>{won(s['v'][i])}</td>"
            f"<td>{e(regime_ko(s.get('regime', [None] * len(s['d']))[i]) if s.get('regime') else '')}</td></tr>"
            for i in idx)
        out.append(f"""<section class="card sp-sec"><h2>최근 {n}거래일 일봉</h2><div class="sp-scroll">
<table class="sp-table"><thead><tr><th>날짜</th><th>시가</th><th>고가</th><th>저가</th><th>종가</th><th>거래량</th><th>국면</th></tr></thead>
<tbody>{prow}</tbody></table></div><p class="muted small">수정주가 기준(원). 전체 차트는 <a href="{e(CHART_PAGE.format(t=quote(t)))}">대화형 차트</a>에서 볼 수 있습니다.</p></section>""")

    out.append(f"""<section class="sp-sec sp-note"><h2>판정 방식</h2>
<p>국면은 이동평균선 배열, 60일선 기울기, ADX 같은 수치 규칙으로 정합니다. 가격 폭 기준은 종목마다 다른 변동폭(ATR)의 배수로 정하고, 하루 이틀 흔들림에 국면이 바뀌지 않도록 확인 기간을 둡니다. 자세한 기준은 <a href="/guide.html">판정 기준</a>에 있습니다.</p>
</section>
</article>
</main>""")
    out.append(footer(d.get("data_source"), d["asof"], d.get("rule_ver")))
    return "\n".join(out)


def stock_page(d: dict, base: str | None, noindex: bool) -> str:
    path = f"/s/{d['ticker']}/"
    crumbs = breadcrumb(base, [("홈", "/"), ("전체 종목", "/s/"), (d["name"], path)])
    return page(title=title_of(d), desc=description_of(d), path=path, base=base, noindex=noindex,
                body=stock_body(d), jsonld=[crumbs] if crumbs else None, og_type="article")


# ---------------------------------------------------------------- 전체 종목 목록
def index_page(idx: dict, head: dict, base: str | None, noindex: bool) -> str:
    groups: dict[str, list] = {k: [] for k in REGIME_ORDER}
    for s in idx.get("stocks", []):
        groups.setdefault(s.get("r") if s.get("r") in REGIME else "NA", []).append(s)
    total = sum(len(v) for v in groups.values())
    secs = []
    for code in REGIME_ORDER:
        lst = sorted(groups.get(code) or [], key=lambda s: s["n"])
        if not lst:
            continue
        items = "".join(f'<li><a href="/s/{e(s["t"])}/">{e(s["n"])} <span class="sp-code">{e(s["t"])}</span></a></li>'
                        for s in lst)
        secs.append(f'<section class="card sp-sec" id="{code}"><h2>{badge(code)} <span class="muted small">{len(lst)}종목</span></h2>'
                    f'<p class="muted small">{e(REGIME[code][2])}.</p><ul class="sp-list">{items}</ul></section>')
    counts = ", ".join(f"{REGIME[c][0]} {len(groups[c])}" for c in REGIME_ORDER if groups.get(c))
    desc = cut(f"코스피 보통주 {total}종목의 일봉 차트 국면을 {dot(head['asof'])} 기준으로 분류한 목록. {counts}. "
               "예측·추천이 아닌 현재 국면 진단.", 160)
    body = f"""<main class="wrap sp-main">
<nav class="sp-crumb" aria-label="위치"><a href="/index.html">홈</a> › <span>전체 종목</span></nav>
<header class="sp-title"><h1>코스피 전체 종목 차트 국면</h1>
<p>{dot(head['asof'])} 장 마감 기준, 코스피 보통주 {total}종목을 추세 국면별로 묶었습니다. 종목을 누르면 국면·지표·해설을 볼 수 있습니다.</p></header>
{''.join(secs)}
</main>
{footer(head.get('data_source'), head['asof'], head.get('rule_ver'))}"""
    crumbs = breadcrumb(base, [("홈", "/"), ("전체 종목", "/s/")])
    return page(title=f"코스피 전체 종목 차트 국면 ({dot(head['asof'])}) · {SITE_NAME}", desc=desc, path="/s/",
                base=base, noindex=noindex, body=body, jsonld=[crumbs] if crumbs else None)


# ---------------------------------------------------------------- sitemap·robots
def sitemap(base: str, asof: str, tickers: list[str]) -> str:
    day = asof[:10]
    urls = [(p, day, f, pr) for p, f, pr in STATIC_PAGES] + [(f"/s/{t}/", day, "daily", "0.7") for t in tickers]
    body = "".join(f"<url><loc>{e(base + p)}</loc><lastmod>{m}</lastmod><changefreq>{f}</changefreq>"
                   f"<priority>{pr}</priority></url>\n" for p, m, f, pr in urls)
    return ('<?xml version="1.0" encoding="UTF-8"?>\n'
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n' + body + "</urlset>\n")


def robots(base: str | None, noindex: bool) -> str:
    if noindex:
        return "User-agent: *\nDisallow: /\n"
    lines = ["User-agent: *", "Allow: /"]
    if base:
        lines += ["", f"Sitemap: {base}/sitemap.xml"]
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------- 본체
def build(site: Path, base: str | None = None) -> dict:
    """조립된 사이트 폴더(site/ + site/data/)에 검색용 페이지를 만든다."""
    site = Path(site)
    data = site / "data"
    idx_path = data / "stocks" / "index.json"
    if not idx_path.exists():
        log.warning("%s 없음: 검색용 페이지 생성을 건너뜀", idx_path)
        return {"pages": 0}
    base = (base or base_url() or "").rstrip("/") or None
    idx = json.loads(idx_path.read_text(encoding="utf-8"))
    summary_path = data / "summary.json"
    head = json.loads(summary_path.read_text(encoding="utf-8")) if summary_path.exists() else idx
    head.setdefault("asof", idx.get("asof"))

    made, sample = [], bool(head.get("sample"))
    for s in idx.get("stocks", []):
        t = str(s["t"])
        f = data / "stocks" / f"{t}.json"
        if not t.isalnum() or not f.exists():
            continue
        d = json.loads(f.read_text(encoding="utf-8"))
        sample = sample or bool(d.get("sample"))
        out = site / STOCK_DIR / t / "index.html"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(stock_page(d, base, noindex=bool(d.get("sample"))), encoding="utf-8")
        made.append(t)

    (site / STOCK_DIR).mkdir(exist_ok=True)
    (site / STOCK_DIR / "index.html").write_text(index_page(idx, head, base, noindex=sample), encoding="utf-8")
    (site / "robots.txt").write_text(robots(base, sample), encoding="utf-8")
    if base and not sample:
        (site / "sitemap.xml").write_text(sitemap(base, str(head["asof"]), made), encoding="utf-8")
    elif not base:
        log.warning("SITE_URL/CF_PAGES_PROJECT 미설정: canonical·sitemap.xml 없이 생성")
    log.info("검색용 페이지 %s개 생성(기준 주소 %s%s)", len(made), base, ", 샘플이라 noindex" if sample else "")
    return {"pages": len(made), "base": base, "sample": sample, "sitemap": bool(base and not sample)}


if __name__ == "__main__":   # python -m kchart.export.seo_pages <조립된 사이트 폴더> [기준 주소]
    import sys
    logging.basicConfig(level=logging.INFO)
    print(build(Path(sys.argv[1]), sys.argv[2] if len(sys.argv) > 2 else None))
