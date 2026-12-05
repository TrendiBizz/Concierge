#!/usr/bin/env python3
"""Ship lane for SEO page changes: gate -> checks -> (Jo's yes) deploy -> verify -> IndexNow -> log.
  ship.py --since <ref>                 gate every backlog page changed since <ref>; stop there (safe, default)
  ship.py --since <ref> --deploy --yes  also deploy, verify live, ping IndexNow, log changes.csv, mark backlog 'shipped'
--yes is Jo's explicit production approval; never pass it without it. Exit 0 only if every step passed."""
import argparse, csv, datetime as dt, os, pathlib, subprocess, sys, urllib.request
ROOT = pathlib.Path(__file__).resolve().parents[3]; BACKLOG = ROOT / "scripts/seo/page_backlog.csv"
CHANGES = pathlib.Path(os.environ.get("TRENDI_SEO_DIR", "/Users/jo/OpenBot/Shared/trendi-seo")) / "changes.csv"
SITE = "https://trendibizz.com"

def run(cmd, cwd=ROOT, env=None):
    r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, env={**os.environ, **(env or {})})
    print(("OK   " if r.returncode == 0 else "FAIL ") + " ".join(map(str, cmd)))
    if r.returncode: print((r.stdout + r.stderr)[-1500:])
    return r.returncode == 0

def page_file(url):
    p = ROOT / "website" / (url.strip("/") or "index")
    return p.with_suffix(".html") if p.suffix != ".html" else p

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--since", required=True); ap.add_argument("--deploy", action="store_true"); ap.add_argument("--yes", action="store_true"); a = ap.parse_args()
    if a.deploy and not a.yes: sys.exit("REFUSING: --deploy needs --yes (Jo's explicit production approval)")
    changed = set(subprocess.run(["git", "diff", "--name-only", a.since, "HEAD", "--", "website"], cwd=ROOT, capture_output=True, text=True).stdout.split())
    rows = list(csv.DictReader(BACKLOG.open())); todo = [r for r in rows if r["type"] in ("improve", "new") and r["status"] != "blocked"
            and str(page_file(r["target_url"]).relative_to(ROOT)) in changed]
    if not todo: sys.exit("no backlog page changed since " + a.since)
    if len(todo) > 3: sys.exit(f"{len(todo)} pages changed; the weekly limit is 3")
    if subprocess.run(["git", "status", "--porcelain", "--", "website"], cwd=ROOT, capture_output=True, text=True).stdout.strip(): sys.exit("website/ has uncommitted changes; commit first")
    ok = all(run([sys.executable, "scripts/seo/page_gate.py", str(page_file(r["target_url"])), "--term", r["primary_term"]]) for r in todo)
    ok = run([sys.executable, "scripts/seo/site_seo.py", "check"]) and ok
    ok = run([sys.executable, "-m", "pytest", "-q", "tests/test_no_regional_binding.py"], cwd=ROOT / "api") and ok
    if not ok: sys.exit("GATE FAILED: nothing shipped")
    print(f"READY: {len(todo)} page(s) pass all gates: " + ", ".join(r["target_url"] for r in todo))
    if not a.deploy: return
    env = {"KEY": str(ROOT / "Concierge")}; before = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    if not (run(["./scripts/vps/deploy-site.sh"], env=env) and run(["./scripts/vps/verify-deploy.sh"], env=env)): sys.exit("DEPLOY/VERIFY FAILED")
    for r in todo:
        code = urllib.request.urlopen(urllib.request.Request(SITE + r["target_url"], headers={"User-Agent": "Mozilla/5.0 (Trendi ship check)"}), timeout=30).status; print(f"LIVE {r['target_url']} -> {code}"); ok = ok and code == 200
    run([sys.executable, "scripts/seo/site_seo.py", "ping", "--changed-in", a.since])
    d = dt.date.today(); wk = lambda n: (d + dt.timedelta(weeks=n)).isoformat()
    with CHANGES.open("a", newline="") as f:
        for r in todo: csv.writer(f).writerow([d, SITE + r["target_url"], f"{r['id']}: sharpen for '{r['primary_term']}' (gated)", "see git " + a.since, "see git " + before, before, wk(2), f"{wk(4)}..{wk(8)}", wk(8), "live"])
    for r in rows:
        if r in todo: r["status"] = "shipped"
    with BACKLOG.open("w", newline="") as f:
        w = csv.DictWriter(f, rows[0].keys()); w.writeheader(); w.writerows(rows)
    print("logged in changes.csv; backlog marked shipped (commit the backlog change)")
    sys.exit(0 if ok else 1)
main()
