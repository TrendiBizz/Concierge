#!/usr/bin/env python3
"""Trendi search opportunity scorer: turns measured data into a ranked action list. Deterministic, free, no LLM.
Inputs (read-only): Search Console (service account used by the SEO monitor, query x page, last 90 days),
latest Serper SERP csv per market, cached Serper SERPs (ranking URLs), the site's own page titles.
Outputs: outputs/growth/opportunities-<date>.json and .md, and ranking-threads.json (open threads that RANK for our terms).
Run with the SEO venv:  /Users/jo/OpenBot/Shared/trendi-seo/.venv/bin/python scripts/seo/search_agent/opportunities.py [--no-gsc]
Action classes: WIN_NOW (pos 8-30, has impressions) | LIFT (pos >30, real impressions) | CTR (page 1, weak click rate) |
MISMATCH (query lands on the wrong page) | BUILD (no page, SERP beatable) | COMMUNITY (forum/Q&A threads that rank) | AI_OVERVIEW.
Winnability is honest: a head term with only agencies/big brands in the top 10 is NOT a target for a new site (class HARD)."""
import csv, glob, gzip, json, os, re, sys, datetime as dt, urllib.parse, pathlib
SEO = pathlib.Path(os.environ.get("TRENDI_SEO_DIR", "/Users/jo/OpenBot/Shared/trendi-seo"))
ROOT = pathlib.Path(__file__).resolve().parents[3]; OUT = ROOT / "outputs/growth"; OUT.mkdir(parents=True, exist_ok=True)
SITE = ROOT / "website"; TODAY = dt.date.today().isoformat()
UGC = ("reddit.com", "quora.com", "stackexchange.com", "stackoverflow.com", "linkedin.com", "facebook.com", "medium.com", "youtube.com", "forum", "community.", "answers.", "whirlpool", "geekzone", "dev.to")
BIG = ("ringcentral", "nextiva", "zoom.", "hubspot", "semrush", "ahrefs", "wikipedia", "forbes", "gartner", "g2.com", "capterra", "zapier", "salesforce", "microsoft", "google.", "amazon", "yelp", "nerdwallet", "pcmag", "techradar", "shopify", "wix.", "godaddy", "aircall", "vonage", "twilio", "smith.ai", "ruby.com", "moz.com", "searchengineland", "backlinko", "neilpatel", "hootsuite", "mailchimp")
# Open thread sources that RANK for our terms. Reddit and Quora dropped 2026-12-17 (fresh-questions routine no longer uses them).
THREAD_DOMS = ("stackexchange.com", "stackoverflow.com", "superuser.com", "serverfault.com", "wordpress.org", "whonix.org", "whirlpool.net.au", "whirlpool", "geekzone.co.nz", "answers.co.nz", "forum.", "community.", "spiceworks.com", "dev.to")
INTENT_W = {"commercial": 3.0, "tool": 2.0, "informational": 1.0}
tok = lambda s: set(re.findall(r"[a-z0-9]+", s.lower())) - {"the", "a", "an", "for", "and", "to", "of", "in", "how", "do", "i", "is", "my", "your", "trendi", "business"}

def pages():
    out = {}
    for f in SITE.rglob("*.html"):
        t = f.read_text(encoding="utf-8", errors="ignore"); m = re.search(r"<title>([^<]*)</title>", t); h = re.search(r"<h1[^>]*>([^<]*)</h1>", t)
        slug = "/" + f.relative_to(SITE).with_suffix("").as_posix(); slug = "/" if slug == "/index" else slug
        out[slug] = tok((m.group(1) if m else "") + " " + (h.group(1) if h else ""))
    return out

def gsc_rows(days=90):
    sys.path.insert(0, str(SEO / "monitor"))
    import urllib.parse as up, requests
    from google.oauth2 import service_account
    from google.auth.transport.requests import Request
    c = service_account.Credentials.from_service_account_file("/Users/jo/.config/trendi-seo/gsc-sa.json", scopes=["https://www.googleapis.com/auth/webmasters.readonly"]); c.refresh(Request())
    end = dt.date.today() - dt.timedelta(days=2); start = end - dt.timedelta(days=days)
    r = requests.post("https://searchconsole.googleapis.com/webmasters/v3/sites/" + up.quote("sc-domain:trendibizz.com", safe="") + "/searchAnalytics/query",
        headers={"Authorization": "Bearer " + c.token}, json={"startDate": str(start), "endDate": str(end), "dimensions": ["query", "page"], "rowLimit": 2500, "dataState": "all"}, timeout=90)
    r.raise_for_status()
    return [dict(query=x["keys"][0], page=urllib.parse.urlparse(x["keys"][1]).path or "/", clicks=x["clicks"], impr=x["impressions"], pos=x["position"], ctr=x["ctr"]) for x in r.json().get("rows", [])]

def latest_serp():
    rows = []
    for mk in glob.glob(str(SEO / "monitor/serp/*/")):
        fs = sorted(f for f in glob.glob(mk + "*.csv"))
        if fs: rows += [dict(r, file=fs[-1]) for r in csv.DictReader(open(fs[-1]))]
    return rows

def cached_serps():
    best = {}
    for f in sorted(glob.glob(str(SEO / "serper_cache/*.json.gz"))):
        try: d = json.load(gzip.open(f))
        except Exception: continue
        for k, v in d.items():
            if isinstance(v, dict) and v.get("organic"): best[k] = v
    return best


PROBE_BUDGET = int(os.environ.get("TRENDI_PROBE_BUDGET", "30")); PROBE_MIN_BALANCE = 300; PROBE_REFRESH_DAYS = 60
def probe_terms():
    """Spend <= PROBE_BUDGET free Serper credits/week on candidate terms we have NO page for, to measure how beatable each SERP is."""
    sys.path.insert(0, str(SEO)); from lib import freekeys as fk
    log_p = OUT / "probe-log.json"; log = json.loads(log_p.read_text()) if log_p.exists() else {}
    if "--no-probe" in sys.argv: return log
    try: bal = fk.serper_balance()
    except Exception as e: print("probe skipped (balance check failed):", str(e)[:80]); return log
    bal = bal if isinstance(bal, (int, float)) else (bal or {}).get("balance", 0)
    if bal < PROBE_MIN_BALANCE: print(f"probe skipped: Serper balance {bal} < {PROBE_MIN_BALANCE}"); return log
    cutoff = (dt.date.today() - dt.timedelta(days=PROBE_REFRESH_DAYS)).isoformat()
    rows = [r for r in csv.DictReader(open(SEO / "terms.csv")) if not r["page"] and r["status"] == "candidate" and not any(x in r["term"] for x in ("near me", "reviews", "list", "reddit", "for promoting startups", "calculator", " 2023", " 2024"))]
    seen, cand = set(), []
    for r in rows:
        if r["term"] in seen or log.get(r["term"], {}).get("date", "") >= cutoff: continue
        seen.add(r["term"]); cand.append(r)
    pri = lambda r: (r["intent"] != "commercial", not re.match(r"(how|what|why|best|can|is|does)\b", r["term"]), r["term"])
    done = 0
    for r in sorted(cand, key=pri)[:PROBE_BUDGET]:
        try: j, _ = fk.serper_search(r["term"], gl="us")
        except Exception as e: print("probe error", r["term"], str(e)[:60]); continue
        org = j.get("organic", []) if isinstance(j, dict) else []
        doms = [urllib.parse.urlparse(o.get("link", "")).netloc.lower().replace("www.", "") for o in org]
        weak = sum(any(u in d for u in UGC) for d in doms) / (len(doms) or 1)
        log[r["term"]] = dict(date=TODAY, intent=r["intent"], weak=round(weak, 2), paa=bool(j.get("peopleAlsoAsk")), answer_box=bool(j.get("answerBox")),
                              ai_overview=bool(j.get("aiOverview")), top=[o.get("link") for o in org[:5]], we_rank=any("trendibizz.com" in d for d in doms)); done += 1
    log_p.write_text(json.dumps(log, indent=1)); print(f"probed {done} new terms (balance was {bal})"); return log

def main(use_gsc=True):
    if "--treg-refresh" in sys.argv:   # capped, logged, wallet-floored; see treg_refresh.py
        import treg_refresh
        s = treg_refresh.run(); s.pop("results", None)
        print("treg refresh:", json.dumps({k: s[k] for k in ("candidates", "calls", "ok", "failed", "charged_micro", "stopped")}))
    pg = pages(); acts = []
    if use_gsc:
        g = gsc_rows()
        for r in g:
            q = r["query"]; qt = tok(q); best = max(pg.items(), key=lambda kv: len(qt & kv[1]) / (len(qt) or 1), default=(None, set()))
            ov = len(qt & best[1]) / (len(qt) or 1)
            base = dict(term=q, page=r["page"], impr=r["impr"], clicks=r["clicks"], pos=round(r["pos"], 1))
            if r["impr"] >= 8 and 8 <= r["pos"] <= 30: acts.append(dict(base, cls="WIN_NOW", score=r["impr"] * (31 - r["pos"]) / 10, do="Make the page answer this query first: term in title, H1 and first 120 words; add the exact question as an H2 + FAQ; add 3 internal links with this anchor."))
            elif r["impr"] >= 20 and r["pos"] > 30: acts.append(dict(base, cls="LIFT", score=r["impr"] / 4, do="Substantive rewrite and links needed (page 4+): deepen answer, add data/example, earn links via replies."))
            if r["pos"] <= 10 and r["impr"] >= 20 and r["ctr"] < 0.02: acts.append(dict(base, cls="CTR", score=r["impr"] / 2, do="Rewrite title/meta for the click: lead with the answer or number."))
            toolq = bool(re.search(r"\b(check|checker|tester|test|tool|validator|calculator)\b", q)) and r["page"].startswith("/tools/")
            if best[0] and best[0] != r["page"] and ov >= 0.6 and r["impr"] >= 10 and not toolq: acts.append(dict(base, cls="MISMATCH", score=r["impr"] / 3, do=f"Query matches {best[0]} better than {r['page']}: link/redirect intent to {best[0]} and sharpen that page."))
    serp = latest_serp(); seen = set()
    for r in serp:
        key = (r["term"], r["market"])
        if key in seen: continue
        seen.add(key)
        doms = [d for d in (r.get("competitors") or "").split(";") if d]; weak = sum(any(u in d for u in UGC) for d in doms) / (len(doms) or 1)
        paa = r.get("people_also_ask") == "True" or r.get("answer_box") == "True"; ranked = bool(r.get("position"))
        w = INTENT_W.get(r.get("intent"), 1.0)
        if not r.get("page"): 
            if weak >= 0.2 or paa: acts.append(dict(term=r["term"], market=r["market"], cls="BUILD", score=w * (1 + 4 * weak) * 3, weak=round(weak, 2), do="No page for a term with a beatable SERP (forums/Q&A/answer boxes in top 10): build per the page rule + gate."))
            else: acts.append(dict(term=r["term"], market=r["market"], cls="HARD", score=0.1, weak=round(weak, 2), do="Competitive SERP, no page: not a target until authority exists."))
        elif not ranked and weak >= 0.2: acts.append(dict(term=r["term"], market=r["market"], page=r["page"], cls="WIN_NOW", score=w * (1 + 4 * weak) * 2, weak=round(weak, 2), do="Page exists, not top 10, SERP beatable: improve page and answer the ranking threads."))
        if r.get("ai_overview") == "True": acts.append(dict(term=r["term"], market=r["market"], page=r.get("page"), cls="AI_OVERVIEW", score=w, do="AI Overview present: lead with a citable 40-word answer, dated facts, named sources."))
    threads = {}
    for k, v in cached_serps().items():
        mk, _, _, term = (k.split("|", 3) + ["", "", "", ""])[:4]
        for o in v.get("organic", []):
            u = o.get("link", ""); h = urllib.parse.urlparse(u).netloc.lower()
            if any(x in h for x in THREAD_DOMS):
                threads[u] = dict(url=u, term=term, market=mk, serp_position=o.get("position"), title=o.get("title"), date=o.get("date"), seen=TODAY)
    for t in threads.values(): acts.append(dict(term=t["term"], market=t["market"], cls="COMMUNITY", score=3.0 / (t["serp_position"] or 10), url=t["url"], do="This thread RANKS for our term: if still open and fresh enough to take a reply, answer it (Trendi voice, disclosure, validator)."))
    if True:
        for term, p in probe_terms().items():
            if any(x in term for x in ("for promoting startups", " 2023", " 2024", "calculator")): continue
            w = INTENT_W.get(p["intent"], 1.0)
            if p["we_rank"]: continue
            big5 = sum(any(b in u for b in BIG) for u in p["top"][:5])
            tt = tok(term); bp = max(pages().items(), key=lambda kv: len(tt & kv[1]) / (len(tt) or 1))
            if len(tt & bp[1]) / (len(tt) or 1) >= 0.7:
                acts.append(dict(term=term, page=bp[0], cls="WIN_NOW", score=w * (1 + 4 * p["weak"]) * 2 + (2 - big5), weak=p["weak"], do=f"A page already covers this ({bp[0]}) but we are not top 10: sharpen it (term in title/H1/lead, FAQ), then link and answer ranking threads. Do NOT build a duplicate page.")); continue
            if p["weak"] >= 0.2 or big5 <= 1: acts.append(dict(term=term, cls="BUILD", score=w * (1 + 4 * p["weak"]) * 3 + (2 if p["paa"] else 0) + (2 - big5), weak=p["weak"], do="No page; SERP beatable (forums/Q&A in top 10 or at most 1 big brand in top 5): build per page rule + gate. Top now: " + ", ".join(urllib.parse.urlparse(u).netloc for u in p["top"][:3])))
            else: acts.append(dict(term=term, cls="HARD", score=0.1, weak=p["weak"], do=f"{big5} big brands in top 5, no forums: not a target until authority exists."))
    acts.sort(key=lambda a: -a["score"])
    summary = {c: sum(a["cls"] == c for a in acts) for c in sorted({a["cls"] for a in acts})}
    (OUT / f"opportunities-{TODAY}.json").write_text(json.dumps(dict(date=TODAY, summary=summary, actions=acts), indent=1))
    (OUT / "ranking-threads.json").write_text(json.dumps(sorted(threads.values(), key=lambda t: t["serp_position"] or 99), indent=1))
    L = [f"# Search opportunities {TODAY}", "", "Class counts: " + ", ".join(f"{k} {v}" for k, v in summary.items()), ""]
    for a in [x for x in acts if x["cls"] != "HARD"][:25]:
        L.append(f"- **{a['cls']}** score {a['score']:.1f} | `{a['term']}` | {a.get('page') or a.get('url') or ''} | impr {a.get('impr', '-')} pos {a.get('pos', '-')}  \n  {a['do']}")
    (OUT / f"opportunities-{TODAY}.md").write_text("\n".join(L) + "\n"); print("\n".join(L[:30]))

if __name__ == "__main__": main("--no-gsc" not in sys.argv)
