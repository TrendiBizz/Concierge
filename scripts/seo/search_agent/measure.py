#!/usr/bin/env python3
"""Weekly scorecard + per-page verdicts from Search Console. Free, deterministic.
Run: /Users/jo/OpenBot/Shared/trendi-seo/.venv/bin/python scripts/seo/search_agent/measure.py
Upserts one daily row to outputs/growth/scorecard.csv (history = the trend line) and prints a verdict for every page in changes.csv
with status 'live': age in weeks, impressions/position now vs the 28 days before it shipped is NOT available from GSC lag-free,
so the verdict compares the last 28 days to the 28 days before them. Rules (SEO_GROWTH_ENGINE stop rules): <4 wk WAIT;
4-8 wk judge; 8 wk and no gain REWRITE; 12 wk and no gain MERGE_OR_REMOVE. It never claims causation."""
import csv, datetime as dt, os, pathlib, sys, urllib.parse
sys.path.insert(0, str(pathlib.Path(__file__).parent)); import opportunities as op
ROOT = op.ROOT; OUT = op.OUT; CH = op.SEO / "changes.csv"

def gsc(start, end, dims):
    import requests
    from google.oauth2 import service_account
    from google.auth.transport.requests import Request
    c = service_account.Credentials.from_service_account_file("/Users/jo/.config/trendi-seo/gsc-sa.json", scopes=["https://www.googleapis.com/auth/webmasters.readonly"]); c.refresh(Request())
    r = requests.post("https://searchconsole.googleapis.com/webmasters/v3/sites/" + urllib.parse.quote("sc-domain:trendibizz.com", safe="") + "/searchAnalytics/query",
        headers={"Authorization": "Bearer " + c.token}, json={"startDate": str(start), "endDate": str(end), "dimensions": dims, "rowLimit": 5000, "dataState": "final"}, timeout=90)
    r.raise_for_status(); return r.json().get("rows", [])

def agg(rows):
    i = sum(x["impressions"] for x in rows); return dict(impr=i, clicks=sum(x["clicks"] for x in rows), pos=(sum(x["position"] * x["impressions"] for x in rows) / i) if i else 0)

def save(path, row):
    import tempfile, fcntl
    with path.with_suffix(".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        with tempfile.NamedTemporaryFile("w", dir=path.parent, newline="", delete=False) as tmp:
            w = csv.DictWriter(tmp, row.keys())
            w.writeheader()
            if path.exists():
                with path.open() as old:
                    for prev in csv.DictReader(old):
                        if prev["date"] != str(row["date"]):
                            w.writerow(prev)
            w.writerow(row)
        os.replace(tmp.name, path)

def main():
    end = dt.date.today() - dt.timedelta(days=4); w = lambda a, b: (end - dt.timedelta(days=a), end - dt.timedelta(days=b))
    now_q = gsc(*w(27, 0), ["query"])
    now_p = {urllib.parse.urlparse(x["keys"][0]).path: x for x in gsc(*w(27, 0), ["page"])}; prev_p = {urllib.parse.urlparse(x["keys"][0]).path: x for x in gsc(*w(55, 28), ["page"])}
    # Query rows omit anonymised searches. Use property totals for traffic.
    n = agg(gsc(*w(27, 0), ["date"]))
    p = agg(gsc(*w(55, 28), ["date"]))
    bands = lambda rows, k: sum(1 for x in rows if x["position"] <= k and x["impressions"] >= 3)
    row = dict(date=dt.date.today(), impr=n["impr"], clicks=n["clicks"], avg_pos=round(n["pos"], 1), q_top10=bands(now_q, 10), q_top20=bands(now_q, 20), q_top50=bands(now_q, 50), queries=len(now_q), prev_impr=p["impr"], prev_clicks=p["clicks"])
    save(OUT / "scorecard.csv", row)
    print("SCORECARD", row)
    if not CH.exists(): return
    for r in csv.DictReader(CH.open()):
        if r["status"] != "live" or "BRIEF" in r["change"] or not r["url"].startswith("https://trendibizz.com/") or any(c in r["url"] for c in " ;"): continue
        path = urllib.parse.urlparse(r["url"]).path; age = (dt.date.today() - dt.date.fromisoformat(r["date"])).days // 7
        a = now_p.get(path); b = prev_p.get(path); ai, bi = (a or {}).get("impressions", 0), (b or {}).get("impressions", 0)
        ap_, bp = (a or {}).get("position", 0), (b or {}).get("position", 0); gain = ai > bi or (ap_ and bp and ap_ < bp - 1)
        verdict = "WAIT" if age < 4 else ("KEEP" if gain else ("MERGE_OR_REMOVE" if age >= 12 else "REWRITE" if age >= 8 else "JUDGE_LATER"))
        print(f"{verdict:16} wk{age:>2} {path:40} impr {bi}->{ai} pos {bp:.0f}->{ap_:.0f}  clicks {(a or {}).get('clicks', 0)}")
if __name__ == "__main__":
    main()
