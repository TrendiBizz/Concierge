#!/usr/bin/env python3
"""Editorial gate for a NEW or IMPROVED page, on top of `site_seo.py check` (which owns the technical contract).
Usage: page_gate.py website/<page>.html --term "primary search term"   Exit 0 = pass, 1 = fail.
Checks: one H1; title <=60 chars; primary term in title, H1 and first 120 words; >=500 words; FAQ schema; answer-first
(first paragraph under 60 words); not cannibalising another page's title; >=3 other pages link to it; no regional wording;
no promise words. Never weaken a rule to pass."""
import re, sys, argparse, pathlib
ROOT = pathlib.Path(__file__).resolve().parents[2] / "website"
ap = argparse.ArgumentParser(); ap.add_argument("page"); ap.add_argument("--term", required=True); a = ap.parse_args()
f = pathlib.Path(a.page).resolve(); t =f.read_text(encoding="utf-8"); fails = []
def text(h): return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", re.sub(r"<(script|style)[\s\S]*?</\1>", "", h)))
title = (re.search(r"<title>([^<]*)</title>", t) or [None, ""])[1]; h1s = re.findall(r"<h1[^>]*>([^<]*)</h1>", t)
main = re.search(r"<main[\s\S]*?</main>", t); body = text(main.group(0) if main else t); words = body.split(); term = a.term.lower()
norm = lambda x: re.sub(r"[-\u2010-\u2015]", " ", x.lower())
if len(h1s) != 1: fails.append(f"{len(h1s)} H1s (need exactly 1)")
if len(title) > 60: fails.append(f"title {len(title)} chars (>60)")
if term not in norm(title): fails.append("primary term not in title")
if h1s and term not in norm(h1s[0]): fails.append("primary term not in H1")
if term not in norm(" ".join(words[:120])): fails.append("primary term not in first 120 words")
if len(words) < 500: fails.append(f"{len(words)} words (<500)")
if '"FAQPage"' not in t: fails.append("no FAQPage schema")
p1 = re.search(r"<p[^>]*class=\"lead\"[^>]*>([^<]*)</p>|<h1[\s\S]*?</h1>\s*<p[^>]*>([^<]*)</p>", t)
lead = (p1.group(1) or p1.group(2) or "") if p1 else ""
if lead and len(lead.split()) > 60: fails.append(f"lead paragraph {len(lead.split())} words (answer first, <=60)")
tok = lambda s: set(re.findall(r"[a-z0-9]+", s.lower())) - {"for", "the", "and", "a", "to", "of", "trendi", "your", "any", "business"}
mine = tok(title)
for o in ROOT.rglob("*.html"):
    if o.resolve() == f.resolve(): continue
    ot = (re.search(r"<title>([^<]*)</title>", o.read_text(encoding="utf-8")) or [None, ""])[1]; ots = tok(ot)
    if mine and ots and len(mine & ots) / len(mine | ots) > 0.6: fails.append(f"title overlaps {o.name} ({len(mine & ots) / len(mine | ots):.0%}): cannibalisation risk")
slug = "/" + f.relative_to(ROOT).with_suffix("").as_posix()
inb = [o.name for o in ROOT.rglob("*.html") if o.resolve() != f.resolve() and re.search(rf'href="{re.escape(slug)}/?["#]', o.read_text(encoding="utf-8"))]
if len(inb) < 3: fails.append(f"{len(inb)} inbound links (need >=3 from other pages)")
if re.search(r"\bNZ\b|New Zealand|en-NZ", body + title): fails.append("regional wording (we are never region-bound; legal facts belong in the footer only)")
NEGATION = re.compile(r"\b(no|not|never|nobody|no one|none|neither|nor|cannot|can't|won't|without)\b|n't\b", re.I)


def guarantee_hits(text: str) -> list[str]:
    """'guarantee' is a promise only inside a positive declarative sentence.

    Skipped: negated sentences ('Nobody can guarantee ...', 'Neither is guaranteed')
    and questions ('Does an audit guarantee AI mentions? No.'). A fixed-width
    lookbehind missed all of those.
    """
    hits = []
    for sentence in re.split(r"(?<=[.!?])\s+", text):
        if "guarantee" not in sentence.lower():
            continue
        if sentence.strip().endswith("?"):
            continue
        if NEGATION.search(sentence):
            continue
        m = re.search(r"\bguarantee\w*", sentence, re.I)
        hits.append(sentence[max(0, m.start() - 40):m.end() + 20].replace("\n", " ").strip())
    return hits


for pat in (r"will (increase|double|triple)", r"#1\b", r"100%"):
    if re.search(pat, body, re.I): fails.append(f"promise wording {pat!r}")
for hit in guarantee_hits(body):
    fails.append(f"promise wording 'guarantee' in: {hit!r}")
print(f"{f.name}: {len(words)} words, {len(inb)} inbound links"); print("PASS" if not fails else "FAIL"); [print(" -", x) for x in fails]; sys.exit(1 if fails else 0)
