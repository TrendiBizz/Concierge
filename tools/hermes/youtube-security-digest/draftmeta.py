"""Shared parser for blog drafts. Both the page builder and the feed builder use it so a
draft without an explicit metadata block gets the same slug, title, date and description."""
import os
import re
from datetime import date as date_cls


def _parse(block):
    out = {}
    for line in block.splitlines():
        k, sep, v = line.partition(":")
        if sep:
            out[k.strip().lower()] = v.strip()
    return out


def _is_meta(block):
    lines = [l for l in block.splitlines() if l.strip()]
    return bool(lines) and all(re.match(r"^[A-Za-z][A-Za-z ]*:\s", l) for l in lines)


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
    for key in ("slug", "title", "description", "date", "lede"):
        if not meta.get(key):
            raise SystemExit(f"blog draft missing {key}")
    md = re.sub(r"\A\s*#\s+.*?\n+", "", md)
    return meta, md
