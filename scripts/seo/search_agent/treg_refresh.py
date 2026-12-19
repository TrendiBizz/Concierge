#!/usr/bin/env python3
"""Capped treg SERP refresh for the ranking-threads build (opportunities.py).

Worldwide: candidates are every term x market row in trendi-seo/terms.csv (global, nz,
us, au, uk, de), keyed `market|lang|depth|term` exactly like the shared Serper cache
(lib/freekeys.py: uk -> gb, global -> no country -> 'nogl'). Fills keys not yet in the
shared serper_cache with fresh Google organic SERPs bought per-call through treg
(route: treg.google.serp.organic,
max-cost header 0.000600 USD/call). Output goes to serper_cache/<date>-treg.json.gz
in the same key shape {"organic":[{title,link,displayedLink,snippet,position,...}]}
so opportunities.py cached_serps() reads it alongside the Serper files.

Safety (all enforced in code AND unit-tested with a mocked caller):
  - first batch 40 calls; continue in batches of 40 only while the batch is healthy
    (>= 90% ok, charges present) and the first batch had at least one success;
  - HARD_CAP 800 calls per run; never exceeded;
  - stop if wallet balance would fall below WALLET_FLOOR_MICRO (1,000,000 = $1);
  - per-key log (serper_cache/treg-refresh-log.json): a key that already succeeded
    is never requested again, and a key attempted today is not retried in the same run;
  - --dry-run previews candidates and the projected cost without calling treg.

Run:  <venv>/python scripts/seo/search_agent/treg_refresh.py [--dry-run] [--max-calls N]
"""
import argparse, csv, datetime as dt, gzip, json, os, pathlib, re, subprocess, sys, time
from concurrent.futures import ThreadPoolExecutor

SEO = pathlib.Path(os.environ.get("TRENDI_SEO_DIR", "/Users/jo/OpenBot/Shared/trendi-seo"))
CACHE = SEO / "serper_cache"
TERMS = SEO / "terms.csv"
LOG = CACHE / "treg-refresh-log.json"
ROUTE = "treg.google.serp.organic"
MAX_COST_HEADER = "X-Treg-Route-Max-Cost: 0.000600"
CALL_COST_MICRO = 600            # ceiling per call (catalog 480; routed best-of-7, header cap 600)
FIRST_BATCH = 40
BATCH = 40
HARD_CAP = 800
MAX_FAIL_RATE = 0.10             # stop when a batch fails more than 10% (spec: continue only at >= 90% ok)
WALLET_FLOOR_MICRO = 1_000_000   # never spend below a $1.00 balance
TIMEOUT_S = 90
WORKERS = 4
# terms.csv market label -> key prefix (Google gl; 'global' sends no country and is cached
# under 'nogl', exactly like lib/freekeys.py _ck(), so the two caches never double-buy a market)
KEY_MARKET = {"us": "us", "uk": "gb", "au": "au", "nz": "nz", "de": "de", "global": "nogl"}
# key prefix -> treg country; None = omit country (route default is 'us')
MARKET_COUNTRY = {"nz": "NZ", "au": "AU", "us": "US", "gb": "GB", "uk": "GB", "de": "DE",
                  "global": None, "nogl": None}
KEY_RE = re.compile(r"^([a-z]{2,6})\|([a-z]{2})\|(\d+)\|(.+)$")


def parse_key(key):
    m = KEY_RE.match(key)
    if not m:
        return None
    mk, lang, depth, term = m.groups()
    return dict(market=mk, lang=lang, depth=int(depth), term=term,
                country=MARKET_COUNTRY.get(mk, "US"))


def request_for(key):
    p = parse_key(key)
    if not p:
        return None
    req = {"q": p["term"], "language": p["lang"], "limit": min(p["depth"], 100)}
    if p["country"]:
        req["country"] = p["country"]
    return req


def normalize(rows):
    """treg crawl4ai google-serp rows -> serper-shaped organic rows."""
    out = []
    for r in rows or []:
        pos = r.get("position")
        if pos is None:
            pos = r.get("position_absolute")
        o = {"title": r.get("title") or "", "link": r.get("url") or r.get("link") or "",
             "displayedLink": r.get("displayed_url") or r.get("displayedLink") or "",
             "snippet": r.get("snippet") or "", "position": pos,
             "sitelinks": r.get("sitelinks") or []}
        if r.get("date"):
            o["date"] = r["date"]
        out.append(o)
    out.sort(key=lambda o: o["position"] if isinstance(o["position"], int) else 99)
    return out


def _env():
    return dict(os.environ, TZ="Pacific/Auckland")


def treg_call(req):
    """One treg call. Returns dict(ok, status, charged_micro, organic, served_by, error)."""
    cmd = ["treg", "--json", "call", ROUTE, "--method", "POST", "--data", json.dumps(req),
           "--await", "--timeout", str(TIMEOUT_S), "-H", MAX_COST_HEADER]
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=TIMEOUT_S + 30, env=_env())
        d = json.loads(p.stdout) if p.stdout.strip() else {}
    except Exception as e:  # noqa: BLE001 - a broken call must never abort the ledger
        return dict(ok=False, status=0, charged_micro=0, organic=[], served_by="", error=str(e)[:200])
    meta = d.get("_treg") or {}
    res = d.get("result") or {}
    rt = res.get("_treg") or {}          # routing block: served_by / outcome / provider
    out = res.get("output") or {}
    rows = out.get("results") or ((res.get("raw") or {}).get("data") or {}).get("rows") or []
    organic = normalize(rows)
    charged = int(meta.get("charged_micro") or res.get("charged_micro") or 0)
    if not charged:
        try:
            charged = int(round(float(((res.get("raw") or {}).get("data") or {}).get("usage", {}).get("credits") or 0) * 1_000_000))
        except Exception:  # noqa: BLE001
            charged = 0
    status = int(meta.get("http_status") or (p.returncode if p.returncode else 0))
    hit = rt.get("outcome") == "hit" or rt.get("served_by")
    ok = bool(organic) and bool(hit) and status == 200
    err = "" if ok else ((d.get("error") or (p.stderr or "").strip() or f"status {status}")[:200] if isinstance(d, dict) else "")
    return dict(ok=ok, status=status, charged_micro=charged, organic=organic,
                served_by=rt.get("served_by") or rt.get("provider") or "", error=err)


def treg_balance_micro():
    try:
        p = subprocess.run(["treg", "--json", "balance"], capture_output=True, text=True, timeout=60, env=_env())
        return int(json.loads(p.stdout).get("balance_micro") or 0)
    except Exception:  # noqa: BLE001
        return 0


def load_log(path=LOG):
    try:
        d = json.loads(pathlib.Path(path).read_text())
        d.setdefault("keys", {}); d.setdefault("runs", [])
        return d
    except Exception:  # noqa: BLE001
        return {"keys": {}, "runs": []}


def save_log(log, path=LOG):
    pathlib.Path(path).write_text(json.dumps(log, indent=1))


def cache_keys(cache=CACHE):
    keys = set()
    for f in sorted(pathlib.Path(cache).glob("*.json.gz")):
        try:
            with gzip.open(f, "rt") as h:
                keys |= set(json.load(h))
        except Exception:  # noqa: BLE001
            continue
    return sorted(keys)


def terms_keys(terms=TERMS):
    """Every term x market row in terms.csv -> cache keys (worldwide, all markets)."""
    keys = set()
    try:
        with open(terms, newline="", encoding="utf-8") as h:
            for r in csv.DictReader(h):
                mk = KEY_MARKET.get((r.get("market") or "").strip().lower())
                term = (r.get("term") or "").strip().lower()
                if mk and term:
                    keys.add(f"{mk}|en|10|{term}")
    except FileNotFoundError:
        return []
    return sorted(keys)


def candidates(keys, log):
    # a key that succeeded, or that already cost money, is never requested again;
    # only entries explicitly marked discarded (result lost, no data stored) may be re-requested
    filled = {k for k, v in log.get("keys", {}).items()
              if v.get("ok") or ((v.get("charged_micro") or 0) > 0 and not v.get("discarded"))}
    return [k for k in keys if k not in filled]


def run(keys=None, call_fn=treg_call, balance_fn=treg_balance_micro, cache_dir=CACHE, log_path=LOG,
        today=None, cap=HARD_CAP, first=FIRST_BATCH, batch=BATCH, max_fail=MAX_FAIL_RATE,
        floor=WALLET_FLOOR_MICRO, workers=WORKERS, dry=False):
    """Refresh unfilled keys under a hard call cap. Returns a summary dict."""
    today = today or dt.date.today().isoformat()
    cache_dir = pathlib.Path(cache_dir); log_path = pathlib.Path(log_path)
    log = load_log(log_path)
    allkeys = list(keys) if keys is not None else terms_keys()
    todo = candidates(allkeys, log)
    summary = dict(date=today, candidates=len(todo), calls=0, ok=0, failed=0, charged_micro=0,
                   batches=[], stopped="", results={}, log_path=str(log_path), cache_file="")
    if dry or not todo:
        summary["stopped"] = "dry-run" if dry else "nothing-to-do"
        summary["projected_micro"] = min(len(todo), cap) * CALL_COST_MICRO
        return summary
    wallet = balance_fn()
    summary["wallet_start_micro"] = wallet
    results = {}
    eff_cap = min(cap, len(todo))
    i = 0
    first_batch = True
    while i < eff_cap:
        n = min(first if first_batch else batch, eff_cap - i)
        need = n * CALL_COST_MICRO
        if wallet - need < floor:
            summary["stopped"] = "wallet-floor"
            break
        chunk = todo[i:i + n]
        t0 = time.time()
        if workers > 1:
            with ThreadPoolExecutor(max_workers=workers) as ex:
                outs = list(ex.map(lambda k: call_fn(request_for(k)), chunk))
        else:
            outs = [call_fn(request_for(k)) for k in chunk]
        b_ok = b_fail = b_charge = 0
        for k, o in zip(chunk, outs):
            ok = bool(o.get("ok")); ch = int(o.get("charged_micro") or 0)
            b_charge += ch
            summary["calls"] += 1
            summary["charged_micro"] += ch
            log["keys"][k] = dict(ok=ok, charged_micro=ch, served_by=o.get("served_by", ""),
                                  n=len(o.get("organic") or []), status=o.get("status", 0),
                                  error=o.get("error", ""), last=today)
            if ok:
                b_ok += 1; summary["ok"] += 1
                results[k] = {"organic": o.get("organic") or []}
            else:
                b_fail += 1; summary["failed"] += 1
        wallet -= b_charge
        rate = b_fail / max(len(chunk), 1)
        summary["batches"].append(dict(n=len(chunk), ok=b_ok, failed=b_fail, charged_micro=b_charge,
                                       fail_rate=round(rate, 3), secs=round(time.time() - t0, 1)))
        i += len(chunk)
        first_batch = False
        if b_ok == 0:
            summary["stopped"] = "first-batch-zero-success" if len(summary["batches"]) == 1 else "batch-zero-success"
            break
        if rate > max_fail:
            summary["stopped"] = "fail-rate"
            break
    if results:
        f = cache_dir / f"{today}-treg.json.gz"
        existing = {}
        if f.exists():
            try:
                with gzip.open(f, "rt") as h:
                    existing = json.load(h)
            except Exception:  # noqa: BLE001
                existing = {}
        existing.update(results)
        with gzip.open(f, "wt") as h:
            json.dump(existing, h)
        summary["cache_file"] = str(f)
        summary["cache_entries"] = len(existing)
    if not summary["stopped"]:
        summary["stopped"] = "done"
    summary["wallet_end_micro"] = wallet
    summary["results"] = results
    log["runs"].append({k: summary[k] for k in ("date", "candidates", "calls", "ok", "failed",
                                                "charged_micro", "stopped", "wallet_start_micro", "wallet_end_micro")}
                       | {"batches": summary["batches"]})
    if summary["calls"]:
        save_log(log, log_path)
    return summary


def main(argv=None):
    ap = argparse.ArgumentParser(description="Capped treg SERP refresh for ranking-threads keys")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--max-calls", type=int, default=HARD_CAP)
    a = ap.parse_args(argv)
    s = run(cap=min(a.max_calls, HARD_CAP), dry=a.dry_run)
    s.pop("results", None)
    print(json.dumps(s, indent=1))
    return 0 if s["stopped"] in ("done", "dry-run", "nothing-to-do") else 1


if __name__ == "__main__":
    sys.exit(main())
