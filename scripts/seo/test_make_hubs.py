"""Hub pages and related-news links: every target resolves and the hubs list every tool and industry page."""
import re
from pathlib import Path

import make_hubs as m

ROOT = m.ROOT


def _links(p: Path) -> set[str]:
    return set(re.findall(r'href="(/[^"#]*)', p.read_text(encoding="utf-8")))


def _exists(url: str) -> bool:
    u = url.rstrip("/").lstrip("/")
    return (ROOT / f"{u}.html").is_file() or (ROOT / u / "index.html").is_file() or url == "/"


def test_hubs_link_every_listed_page_and_all_resolve():
    for page, items in ((ROOT / "tools/index.html", m.TOOLS + m.DOWNLOADS), (ROOT / "ai-receptionist-industries.html", m.INDUSTRIES)):
        links = _links(page)
        for url, _, _ in items:
            assert url.split("#")[0] in links
            assert _exists(url.split("#")[0]), url


def test_every_news_article_has_three_resolving_related_links():
    for p in (ROOT / "news").glob("*.html"):
        if p.name == "index.html":
            continue
        block = p.read_text(encoding="utf-8").split(m.RELATED_START)[1].split(m.RELATED_END)[0]
        urls = re.findall(r'href="(/news/[^"]+)"', block)
        assert len(urls) == m.RELATED_COUNT and f"/news/{p.stem}" not in urls
        assert all(_exists(u) for u in urls)


def test_rerun_is_idempotent():
    before = {p: p.read_text(encoding="utf-8") for p in (ROOT / "news").glob("*.html")}
    m.related_news()
    assert all(p.read_text(encoding="utf-8") == t for p, t in before.items())


def test_hubs_say_business_not_small_business():
    # Copy rule (Jo, 2026-12-15): "business"/"businesses", never "small business".
    for page in (ROOT / "tools/index.html", ROOT / "ai-receptionist-industries.html"):
        assert "small business" not in page.read_text(encoding="utf-8").lower(), page
