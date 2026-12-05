"""Trendi must never be region-bound (Jo, 2026-12-05). Legal identity (NZBN, TRENDI LIMITED, terms/privacy law),
research sample data and the NZ-time reply hours are facts, not binding, and are allowed."""
import json, pathlib, re
SITE = pathlib.Path(__file__).resolve().parents[2] / "website"
PAGES = [p for p in SITE.rglob("*.html")]
def test_no_country_named_pages_or_sitemap_entries():
    assert not [p.name for p in PAGES if re.search(r"(^|-)nz(\.|-)|new-zealand|-au\.|-uk\.|-us\.", p.name)]
    assert not re.search(r"<loc>[^<]*(-nz|new-zealand)[^<]*</loc>", (SITE / "sitemap.xml").read_text())
    llms = (SITE / "llms.txt").read_text()
    assert "-nz" not in llms.replace("linkedin.com/company/trendi-nz", "")
    assert not re.search(r"\[[^\]]*(\bNZ\b|New Zealand)[^\]]*\]\(", llms)
def test_titles_h1_and_schema_are_global():
    for p in PAGES:
        t = p.read_text(encoding="utf-8")
        title = re.search(r"<title>([^<]*)</title>", t)
        if title: assert not re.search(r"\bNZ\b|New Zealand", title.group(1)), f"{p.name}: regional title"
        for h in re.findall(r"<h1[^>]*>([^<]*)</h1>", t): assert not re.search(r"\bNZ\b|New Zealand", h), f"{p.name}: regional h1"
        for a in re.findall(r'"areaServed":("[^"]*"|\[[^\]]*\])', t): assert a in ('"Worldwide"', '["Worldwide"]'), f"{p.name}: areaServed {a}"
        assert "en-NZ" not in t, f"{p.name}: en-NZ"
def test_no_regional_nav_or_cta_text():
    for p in PAGES:
        t = p.read_text(encoding="utf-8")
        assert not re.search(r"<a [^>]*>[^<]*(in New Zealand|for New Zealand|NZ businesses|NZ-specific)[^<]*</a>", t), f"{p.name}: regional link text"
