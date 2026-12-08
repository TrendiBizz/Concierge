#!/usr/bin/env python3
"""Add an approved blog draft to the site's news index and RSS feed.

Usage: feeds.py BLOG_DRAFT SITE_DIR
Idempotent: running twice does not duplicate the card, the RSS item or the sitemap entry.
It does not commit, push or deploy.
"""
import html
import json
import re
import sys
from datetime import date as date_cls, datetime, timezone
from email.utils import format_datetime
from pathlib import Path


def meta_from_draft(path):
    from draftmeta import read as read_draft
    return read_draft(path)[0]


def nice_date(iso):
    d = date_cls.fromisoformat(iso)
    return f"{d.day} {d.strftime('%B %Y')}"


def add_index_card(index_path, slug, title, description, date):
    text = index_path.read_text(encoding="utf-8")
    url = f"https://trendibizz.com/news/{slug}"
    rel = f"/news/{slug}"
    if rel in text:
        return False

    # 1. human list: insert after the first <ul> under <h2>News</h2>
    marker = "<h2>News</h2>"
    if marker not in text:
        raise SystemExit("news index: no News heading")
    ul_at = text.index("<ul>", text.index(marker))
    li = (f'        <li><a href="{rel}">{html.escape(title)}</a>'
          f'<span class="fine"> — {nice_date(date)}</span>'
          f'<p>{html.escape(description)}</p></li>\n')
    text = text[:ul_at + len("<ul>")] + "\n" + li + text[ul_at + len("<ul>"):]

    # 2. JSON-LD CollectionPage + ItemList
    scripts = list(re.finditer(r'<script type="application/ld\+json">(.*?)</script>', text, re.S))
    for m in scripts:
        try:
            data = json.loads(m.group(1))
        except json.JSONDecodeError:
            continue
        graph = data.get("@graph")
        if not isinstance(graph, list):
            continue
        item_list = next((g for g in graph if g.get("@type") == "ItemList"), None)
        page = next((g for g in graph if g.get("@type") == "CollectionPage"), None)
        if item_list is None:
            continue
        items = item_list.get("itemListElement", [])
        if any(i.get("url") == url for i in items):
            return False
        new_items = [{"@type": "ListItem", "position": 1, "url": url, "name": title}]
        for i, old in enumerate(items, 2):
            old["position"] = i
            new_items.append(old)
        item_list["itemListElement"] = new_items
        item_list["numberOfItems"] = len(new_items)
        if page is not None:
            page["dateModified"] = date
        text = text[:m.start(1)] + json.dumps(data, separators=(",", ":")) + text[m.end(1):]
        break
    else:
        raise SystemExit("news index: no CollectionPage JSON-LD with ItemList")

    # 3. visible published date
    text = re.sub(r'data-updated="[^"]*"', f'data-updated="{date}"', text, count=1)
    text = re.sub(r"Published \d{1,2} [A-Z][a-z]+ \d{4}\.", f"Published {nice_date(date)}.", text, count=1)
    index_path.write_text(text, encoding="utf-8")
    return True


def add_rss_item(rss_path, slug, title, description, date):
    text = rss_path.read_text(encoding="utf-8")
    url = f"https://trendibizz.com/news/{slug}"
    if url in text:
        return False
    dt = datetime.fromisoformat(date).replace(tzinfo=timezone.utc)
    item = (f"    <item>\n"
            f"      <title>{html.escape(title)}</title>\n"
            f"      <link>{url}</link>\n"
            f"      <guid isPermaLink=\"true\">{url}</guid>\n"
            f"      <pubDate>{format_datetime(dt)}</pubDate>\n"
            f"      <category>News</category>\n"
            f"      <description>{html.escape(description)}</description>\n"
            f"    </item>\n")
    text = re.sub(r"(<lastBuildDate>).*?(</lastBuildDate>)", rf"\g<1>{format_datetime(dt)}\g<2>", text, count=1)
    marker = "</lastBuildDate>"
    at = text.index(marker) + len(marker)
    if text[at:at + 1] == "\n":
        at += 1
    rss_path.write_text(text[:at] + item + text[at:], encoding="utf-8")
    return True


def add_sitemap(site, slug, date):
    path = Path(site) / "sitemap.xml"
    text = path.read_text(encoding="utf-8")
    url = f"https://trendibizz.com/news/{slug}"
    before = text
    text = re.sub(
        r"(<loc>https://trendibizz\.com/news</loc>\s*<lastmod>)[^<]*(</lastmod>)",
        rf"\g<1>{date}\g<2>", text, count=1)
    if url in text:
        if text != before:
            path.write_text(text, encoding="utf-8")
            return True
        return False
    text = text.replace("</urlset>", f"  <url><loc>{url}</loc><lastmod>{date}</lastmod></url>\n</urlset>")
    path.write_text(text, encoding="utf-8")
    return True


def main():
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    draft, site = sys.argv[1], Path(sys.argv[2])
    meta = meta_from_draft(draft)
    for key in ("slug", "title", "description", "date"):
        if not meta.get(key):
            raise SystemExit(f"blog draft missing {key}: {draft}")
    if not (site / "news" / f"{meta['slug']}.html").exists():
        raise SystemExit("blog page missing; run blog.py first")
    changed = {
        "index": add_index_card(site / "news" / "index.html", meta["slug"], meta["title"], meta["description"], meta["date"]),
        "rss": add_rss_item(site / "rss.xml", meta["slug"], meta["title"], meta["description"], meta["date"]),
        "sitemap": add_sitemap(site, meta["slug"], meta["date"]),
    }
    print("feeds:", ", ".join(f"{k}={'added' if v else 'already'}" for k, v in changed.items()))


if __name__ == "__main__":
    main()
