#!/usr/bin/env python3
"""Build the discovery hubs and related-news links that help search engines reach every page.

Writes, idempotently (re-running gives the same files):
  - website/tools/index.html            /tools: every free tool and download
  - website/ai-receptionist-industries.html  industry hub for the receptionist pages
  - a "Related security news" block in every news article (3 nearest articles by title words)
  - a link from each industry page back to the industry hub
  - main-nav and footer "Tools" link pointed at /tools instead of /tools/site-check

Usage:  python3 scripts/seo/make_hubs.py        then  python3 scripts/seo/site_seo.py sitemap --write
"""
from __future__ import annotations

import html
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2] / "website"
SITE = "https://trendibizz.com"
TODAY = "2026-12-31"
TEMPLATE = ROOT / "tools" / "structured-data-check.html"
RELATED_START, RELATED_END = "<!-- related-news -->", "<!-- /related-news -->"
HUBLINK_START, HUBLINK_END = "<!-- industry-hub -->", "<!-- /industry-hub -->"
RELATED_COUNT = 3
STOP = set("the a an and or of to in for on with what how after your is are be by from it its at as vs".split())

TOOLS = [
    ("/tools/missed-call-cost-calculator", "Missed-call cost calculator", "Estimate revenue lost to unanswered calls. Download a revenue-loss report as CSV."),
    ("/tools/ai-receptionist-roi-calculator", "AI receptionist ROI calculator", "Compare staff, answering-service and AI costs. Download your ROI report."),
    ("/tools/competitor-comparison", "Competitor comparison", "Compare two websites side by side and export the comparison."),
    ("/tools/robots-ai-check", "AI crawler checker", "Read which search and AI bots your robots.txt allows. Download a 16-crawler audit."),
    ("/tools/site-check", "Site snapshot", "Public crawl readiness and homepage search signals."),
    ("/tools/structured-data-check", "Structured data checker", "Check JSON-LD syntax and common Schema.org fields in your browser."),
    ("/security-check", "Website security check", "Public HTTPS, headers and exposed paths. Not a penetration test."),
]
DOWNLOADS = [
    ("/after-hours-answering#call-plan", "After-hours call plan", "Editable worksheet for who answers, what gets escalated and when."),
    ("/ai-answering-service#handover-example", "Customer enquiry template", "The fields a good call handover records, ready to copy."),
    ("/penetration-testing-checklist", "Penetration testing checklist", "What to prepare before a security review."),
    ("/sample-report", "Sample SEO report", "What a Trendi search and AI visibility report contains."),
]
INDUSTRIES = [
    ("/ai-receptionist-for-plumbers", "Plumbers", "Urgent job calls, call-outs and quotes while you are on the tools."),
    ("/ai-receptionist-for-electricians", "Electricians", "Fault calls, bookings and quote requests captured with details."),
    ("/ai-receptionist-for-mechanics", "Mechanics", "Service bookings and repair status questions answered."),
    ("/ai-receptionist-for-dentists", "Dentists", "Appointment requests and practice questions outside chair time."),
    ("/ai-receptionist-for-accountants", "Accountants", "New-client enquiries and deadline questions routed to the right person."),
    ("/ai-receptionist-for-property-managers", "Property managers", "Maintenance reports and tenant enquiries logged with urgency."),
    ("/ai-office-builders", "Builders", "AI office setup for building companies."),
    ("/ai-office-clinics", "Clinics", "AI office setup for health clinics."),
    ("/ai-office-real-estate", "Real estate", "AI office setup for real estate agencies."),
]


def esc(s: str) -> str:
    return html.escape(s, quote=True)


def page_title(h: str) -> str:
    m = re.search(r"<title>(.*?)</title>", h, re.S)
    return html.unescape(m.group(1)).split(" | ")[0].strip() if m else ""


def cards(items) -> str:
    return "".join(f'<a href="{esc(u)}"><strong>{esc(t)}</strong><span>{esc(d)}</span></a>' for u, t, d in items)


def build_page(path: str, title: str, desc: str, h1: str, intro: str, body: str, schema: dict) -> str:
    t = TEMPLATE.read_text(encoding="utf-8")
    head_end = t.index("<main")
    head, tail = t[:head_end], t[t.index("</main>") + len("</main>"):]
    url = SITE + path
    full_title = f"{title} | Trendi"
    head = re.sub(r"<title>.*?</title>", f"<title>{esc(full_title)}</title>", head, flags=re.S)
    head = re.sub(r'content="[^"]*" name="description"', f'content="{esc(desc)}" name="description"', head)
    head = re.sub(r'content="[^"]*" property="og:description"', f'content="{esc(desc)}" property="og:description"', head)
    head = re.sub(r'content="[^"]*" property="og:title"', f'content="{esc(full_title)}" property="og:title"', head)
    head = re.sub(r'href="[^"]*" rel="canonical"', f'href="{url}" rel="canonical"', head)
    head = re.sub(r'content="[^"]*" property="og:url"', f'content="{url}" property="og:url"', head)
    head = re.sub(r'<script type="application/ld\+json">.*?</script>',
                  lambda _: f'<script type="application/ld+json">{json.dumps(schema)}</script>', head, count=1, flags=re.S)
    head = head.replace('class="rollout page-tool-calculator"', 'class="rollout page-hub"')
    main = (f'<main id="main" class="legal article"><section class="page-intro design-section"><div class="wrap">'
            f'<h1>{esc(h1)}</h1><p>{esc(intro)}</p><p class="fine">Updated {TODAY}</p></div></section>{body}</main>')
    tail = tail.replace('<script defer="" src="/tools/analyse.js"></script>', '')
    home = (ROOT / "index.html").read_text(encoding="utf-8")
    footer = re.search(r'<footer class="site">.*?</footer>', home, re.S).group(0)
    tail = re.sub(r'<footer class="site">.*?</footer>', lambda _: footer, tail, count=1, flags=re.S)
    return head + main + tail


def item_list(items) -> list[dict]:
    return [{"@type": "ListItem", "position": i, "url": SITE + u.split("#")[0], "name": t}
            for i, (u, t, _) in enumerate(items, 1)]


def schema_for(path: str, name: str, desc: str, items) -> dict:
    return {"@context": "https://schema.org", "@graph": [
        {"@type": "CollectionPage", "name": name, "url": SITE + path, "description": desc, "dateModified": TODAY,
         "isPartOf": {"@type": "WebSite", "name": "Trendi", "url": SITE + "/"},
         "mainEntity": {"@type": "ItemList", "itemListElement": item_list(items)}},
        {"@type": "BreadcrumbList", "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": "Home", "item": SITE + "/"},
            {"@type": "ListItem", "position": 2, "name": name, "item": SITE + path}]}]}


def tools_hub() -> str:
    desc = "Free Trendi tools and downloads: missed-call and ROI calculators, AI crawler and structured data checks, call plans and templates. No email required."
    body = (f'<section class="design-section"><div class="wrap"><h2>Calculators and checks</h2><div class="tools-row">{cards(TOOLS)}</div></div></section>'
            f'<section class="section--surface design-section"><div class="wrap"><h2>Templates and downloads</h2>'
            f'<p>Each download is a CSV or page you can save straight away. Nothing is behind an email form.</p>'
            f'<div class="tools-row">{cards(DOWNLOADS)}</div></div></section>'
            f'<section class="design-section"><div class="wrap"><h2>Guides by industry</h2>'
            f'<p>See how call answering works for your trade on the <a href="/ai-receptionist-industries">AI receptionist industry guides</a>.</p></div></section>')
    return build_page("/tools", "Free business tools and downloads", desc, "Free tools and downloads",
                      "Calculators, website checks and editable templates for small businesses. Free, and no email required.",
                      body, schema_for("/tools", "Free tools and downloads", desc, TOOLS + DOWNLOADS))


def industry_hub() -> str:
    desc = "How an AI receptionist answers calls for plumbers, electricians, mechanics, dentists, accountants, property managers, builders, clinics and real estate."
    body = (f'<section class="design-section"><div class="wrap"><h2>Choose your industry</h2><div class="tools-row">{cards(INDUSTRIES)}</div></div></section>'
            f'<section class="section--surface design-section"><div class="wrap"><h2>Work out what missed calls cost you</h2>'
            f'<p>Use the <a href="/tools/missed-call-cost-calculator">missed-call cost calculator</a> or the '
            f'<a href="/tools/ai-receptionist-roi-calculator">AI receptionist ROI calculator</a>, then read how '
            f'<a href="/after-hours-answering">after-hours answering</a> and the <a href="/ai-answering-service">AI answering service</a> work. '
            f'All free tools are on the <a href="/tools">tools page</a>.</p></div></section>')
    return build_page("/ai-receptionist-industries", "AI receptionist by industry", desc, "AI receptionist by industry",
                      "Each trade gets different calls. Pick yours to see the calls Concierge answers, what it records and when it hands over to you.",
                      body, schema_for("/ai-receptionist-industries", "AI receptionist by industry", desc, INDUSTRIES))


def words(title: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", title.lower()) if w not in STOP and len(w) > 2}


def replace_block(h: str, start: str, end: str, block: str, anchor: str) -> str:
    h = re.sub(re.escape(start) + ".*?" + re.escape(end) + r"\n?", "", h, flags=re.S)
    return h.replace(anchor, block + anchor, 1)


def related_news() -> int:
    pages = sorted(p for p in (ROOT / "news").glob("*.html") if p.name != "index.html")
    info = {p: (page_title(p.read_text(encoding="utf-8")), words(page_title(p.read_text(encoding="utf-8")))) for p in pages}
    changed = 0
    for p in pages:
        title, w = info[p]
        ranked = sorted((q for q in pages if q != p), key=lambda q: (-len(w & info[q][1]), q.name))[:RELATED_COUNT]
        links = "".join(f'<li><a href="/news/{q.stem}">{esc(info[q][0])}</a></li>' for q in ranked)
        block = (f'{RELATED_START}<section class="wrap related-news" aria-labelledby="related-news-h">'
                 f'<h2 id="related-news-h">Related security news</h2><ul>{links}</ul>'
                 f'<p><a href="/news">All news and resources</a></p></section>{RELATED_END}\n')
        old = p.read_text(encoding="utf-8")
        new = replace_block(old, RELATED_START, RELATED_END, block, "</main>")
        if new != old:
            p.write_text(new, encoding="utf-8")
            changed += 1
    return changed


def industry_backlinks() -> int:
    changed = 0
    for url, _, _ in INDUSTRIES:
        p = ROOT / (url.lstrip("/") + ".html")
        block = (f'{HUBLINK_START}<p class="wrap fine">More trades: <a href="/ai-receptionist-industries">AI receptionist by industry</a> · '
                 f'<a href="/tools">Free tools and downloads</a></p>{HUBLINK_END}\n')
        old = p.read_text(encoding="utf-8")
        new = replace_block(old, HUBLINK_START, HUBLINK_END, block, "</main>")
        if new != old:
            p.write_text(new, encoding="utf-8")
            changed += 1
    return changed


def tools_nav() -> int:
    changed = 0
    for p in ROOT.rglob("*.html"):
        old = p.read_text(encoding="utf-8")
        new = old.replace('<a href="/tools/site-check">Tools</a>', '<a href="/tools">Tools</a>')
        if new != old:
            p.write_text(new, encoding="utf-8")
            changed += 1
    return changed


def main() -> None:
    (ROOT / "tools" / "index.html").write_text(tools_hub(), encoding="utf-8")
    (ROOT / "ai-receptionist-industries.html").write_text(industry_hub(), encoding="utf-8")
    print(f"related news: {related_news()} pages, industry backlinks: {industry_backlinks()}, nav: {tools_nav()}")


if __name__ == "__main__":
    main()
