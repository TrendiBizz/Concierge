"""Shared parser for blog drafts. Both the page builder and the feed builder use it so a
draft without an explicit metadata block gets the same slug, title, date and description."""
import os
import re
import sys
from datetime import date as date_cls


TITLE_LIMIT = 60 - len(" | Trendi")  # site_seo counts the full <title> tag
DESC_LIMIT = 160
_DANGLERS = {"a","an","the","to","of","and","or","but","in","on","at","by","for","with","from","as","is","are","was","were","be","been","that","which","who","its","it"}


def _unquote(v):
    """Strip one pair of matching enclosing quotes so a quoted frontmatter value never lands in
    a <title>, <h1> or meta description (site_seo counts the literal quote characters)."""
    v = v.strip()
    if len(v) >= 2 and v[0] in "\"\u201c\u2018'" and v[-1] in "\"\u201d\u2019'":
        if (v[0] == v[-1]) or (v[0], v[-1]) in {("\u201c", "\u201d"), ("\u2018", "\u2019")}:
            return v[1:-1].strip()
    return v


def _parse(block):
    out = {}
    for line in block.splitlines():
        k, sep, v = line.partition(":")
        if sep:
            out[k.strip().lower()] = _unquote(v)
    return out


def _is_meta(block):
    lines = [l for l in block.splitlines() if l.strip()]
    return bool(lines) and all(re.match(r"^[A-Za-z][A-Za-z ]*:\s", l) for l in lines)


def _fit(text, limit, label):
    """Trim to an SEO length limit on a natural boundary so a long draft can never block a deploy.

    Prefers a sentence/clause break near the end (keeps the copy readable), then a
    word boundary. Anything trimmed is reported on stderr so the run log shows it.
    """
    text = re.sub(r"\s+", " ", text or "").strip()
    if len(text) <= limit:
        return text
    floor = int(limit * 0.6)
    best = ""
    for sep in (". ", "; ", ", ", " \u2014 ", ": ", " \u2013 ", " - "):
        pos = text.rfind(sep, floor, limit + len(sep))
        if pos != -1:
            cand = text[:pos + (1 if sep == ". " else 0)].strip()
            if len(cand) > len(best):
                best = cand
    if best:
        cut = best
    else:
        cut = text[:limit]
        cut = cut.rsplit(" ", 1)[0] if " " in cut else cut
    cut = cut.rstrip(" ,;:-\u2014\u2013")
    while cut and cut.split() and cut.split()[-1].lower() in _DANGLERS:
        cut = " ".join(cut.split()[:-1]).rstrip(" ,;:-\u2014\u2013")
    sys.stderr.write(f"draftmeta: {label} {len(text)} chars > {limit}, trimmed to {len(cut)}: {cut!r}\n")
    return cut


def read(path):
    raw = open(path, encoding="utf-8").read()
    first, _, rest = raw.partition("\n\n")
    meta = _parse(first)
    md = rest
    second, _, rest2 = rest.partition("\n\n")
    if second and _is_meta(second):
        meta.update(_parse(second))
        md = rest2

    h1 = re.search(r"^#\s+(.+)$", md, re.M)
    if not meta.get("title") and h1:
        meta["title"] = h1.group(1).strip()
    if not meta.get("date"):
        parent = os.path.basename(os.path.dirname(os.path.abspath(path)))
        grand = os.path.basename(os.path.dirname(os.path.dirname(os.path.abspath(path))))
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", parent):
            meta["date"] = parent
        elif re.fullmatch(r"\d{4}-\d{2}-\d{2}", grand):
            meta["date"] = grand
        else:
            meta["date"] = date_cls.today().isoformat()
    if not meta.get("slug") and meta.get("title"):
        meta["slug"] = re.sub(r"[^a-z0-9]+", "-", meta["title"].lower()).strip("-")[:80]
    if not meta.get("description") or not meta.get("lede"):
        para = next((b.strip() for b in md.split("\n\n")
                     if b.strip() and not b.lstrip().startswith("#")), "")
        plain = re.sub(r"\[\d+\]", "", para)
        plain = re.sub(r"[*_`]", "", plain).replace("\n", " ").strip()
        if not meta.get("description"):
            cut = plain[:155]
            meta["description"] = cut.rsplit(" ", 1)[0] if len(plain) > 155 else cut
        if not meta.get("lede"):
            meta["lede"] = plain.split(". ")[0][:240]
    # SEO limits enforced by site_seo.py: <title> <=60 (title + " | Trendi"),
    # <meta name=description> <=160. Normalise here so both the page builder and
    # the feed builder see the same values and a long draft can never block a deploy.
    meta["title"] = _fit(meta["title"], TITLE_LIMIT, "title")
    meta["description"] = _fit(meta["description"], DESC_LIMIT, "description")

    for key in ("slug", "title", "description", "date", "lede"):
        if not meta.get(key):
            raise SystemExit(f"blog draft missing {key}")
    md = re.sub(r"\A\s*#\s+.*?\n+", "", md)
    return meta, md
