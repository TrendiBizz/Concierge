#!/usr/bin/env python3
"""blog.md draft -> site/news/<slug>.html in a trendi-site checkout, cloned from the existing news page shell.
Usage: blog.py DRAFT_blog.md SITE_DIR   (writes file + sitemap entry; never commits, pushes or deploys)"""
import re, sys, html, datetime, json, os
src, site = sys.argv[1], sys.argv[2]
from draftmeta import read as read_draft
meta, md = read_draft(src)
slug, title, desc, date = meta["slug"], meta["title"], meta["description"], meta["date"]
e = html.escape
d = datetime.date.fromisoformat(date)
nice = f"{d.day} {d.strftime('%B %Y')}"
url = f"https://trendibizz.com/news/{slug}"


def inline(t):
    t = e(t, quote=False)
    t = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", t)
    t = re.sub(r"\[(\d+)\]", r'<a class="cite-ref" href="#source-\1">[\1]</a>', t)
    return re.sub(r"(https?://[^\s<]+)", r'<a href="\1" rel="noopener">\1</a>', t)
out, toc, ol, src_mode = [], [], False, False
for blk in md.strip().split("\n\n"):
    ls = blk.splitlines()
    if blk.startswith("## "):
        h = blk[3:].strip(); i = re.sub(r"[^a-z0-9]+", "-", h.lower()).strip("-")
        toc.append((i, h)); src_mode = h == "Sources"; out.append(f'<h2 id="{i}">{e(h)}</h2>')
    elif re.match(r"\d+\. ", ls[0]):
        out.append("<ol>" + "".join(f'<li id="source-{n}">' + inline(re.sub(r"^\d+\. ", "", l)) + "</li>" if src_mode else "<li>" + inline(re.sub(r"^\d+\. ", "", l)) + "</li>" for n, l in enumerate(ls, 1)) + "</ol>")
    elif ls and all(l.strip().startswith("- ") for l in ls if l.strip()):
        out.append("<ul>" + "".join("<li>" + inline(l.strip()[2:]) + "</li>" for l in ls if l.strip()) + "</ul>")
    else: out.append("<p>" + inline(" ".join(ls)) + "</p>")
tpl = open(os.path.join(site, "news/php2shell-binance-security-2026.html")).read()
a = tpl.index("<title>"); b = tpl.index("</script>", tpl.index("ld+json")) + 9
ld = '{"@context":"https://schema.org","@graph":[{"@type":"NewsArticle","@id":"%s#article","headline":%s,"description":%s,"url":"%s","mainEntityOfPage":"%s","datePublished":"%s","dateModified":"%s","inLanguage":"en","author":{"@type":"Organization","@id":"https://trendibizz.com/#organization","name":"Trendi","url":"https://trendibizz.com/"},"publisher":{"@type":"Organization","@id":"https://trendibizz.com/#organization","name":"Trendi","url":"https://trendibizz.com/"},"image":"https://trendibizz.com/brand/og-image.png"}]}' % (url, __import__("json").dumps(title), __import__("json").dumps(desc), url, url, date, date)
T = f"{title} | Trendi"
headhtml = (f'<title>{e(T)}</title>\n<meta content="{e(desc)}" name="description"/>\n<meta content="light dark" name="color-scheme"/>\n<link href="{url}" rel="canonical"/>\n'
  f'<meta content="article" property="og:type"/>\n<meta content="{date}" property="article:published_time"/>\n<meta content="{e(T)}" property="og:title"/>\n<meta content="{e(desc)}" property="og:description"/>\n<meta content="{url}" property="og:url"/>\n'
  f'<meta content="https://trendibizz.com/brand/og-image.png" property="og:image"/>\n<meta content="Trendi" property="og:site_name"/>\n<meta content="summary_large_image" name="twitter:card"/>\n<meta content="{e(T)}" name="twitter:title"/>\n<meta content="{e(desc)}" name="twitter:description"/>\n'
  f'<link href="/brand/favicon.svg" rel="icon" type="image/svg+xml"/>\n<link href="/brand/apple-touch-icon.png" rel="apple-touch-icon"/>\n<link href="/styles.css?v=22421db1b2" rel="stylesheet"/>\n<script type="application/ld+json">{ld}</script>')
page = tpl[:a] + headhtml + tpl[b:]
m0 = page.index('<main'); m1 = page.index("</main>") + 7
main = (f'<main class="legal article" id="main">\n<div class="wrap">\n<h1>{e(title)}</h1><p class="byline">By Trendi · Published <time datetime="{date}">{nice}</time></p>\n'
  f'<div class="answer"><p>{e(meta["lede"])}</p></div>\n<nav aria-label="On this page" class="toc"><strong>On this page</strong>' + "".join(f'<a href="#{i}">{e(h)}</a>' for i, h in toc) + "</nav>\n" + "\n".join(out) + "\n</div>\n</main>")
page = page[:m0] + main + page[m1:]
open(os.path.join(site, f"news/{slug}.html"), "w").write(page)
sm = os.path.join(site, "sitemap.xml"); s = open(sm).read()
if url not in s:
    s = s.replace("</urlset>", f"  <url><loc>{url}</loc><lastmod>{date}</lastmod></url>\n</urlset>"); open(sm, "w").write(s)
# The widget inventory must list every page; site_seo.py check and test_a2ui.py enforce it.
inv = os.path.join(site, "..", "tools", "a2ui", "pages.json")
if os.path.exists(inv):
    pages = json.load(open(inv)); rel = f"news/{slug}.html"
    if rel not in {x["file"] for x in pages}:
        pages = sorted(pages + [{"file": rel, "added": False}], key=lambda x: x["file"])
        open(inv, "w").write(json.dumps(pages, indent=2) + "\n")
print("wrote", f"news/{slug}.html", "| words:", len(re.sub(r"<[^>]+>", " ", main).split()))
