#!/usr/bin/env python3
"""Independent dead-man's switch for the growth routines. Runs from launchd, NOT from Hermes, so it still fires if Hermes is down.
Checks: scheduler heartbeat fresh; trendi-fresh-questions, growth-reminder recent+ok; newest report passes validator.
On any problem pushes to Jo's phone via hermes-notify. Silent when healthy. Usage: growth_alert.py [--dry-run]"""
import json, subprocess, sys, time
from datetime import datetime
from pathlib import Path

H = Path.home() / ".hermes/profiles"
sys.path.insert(0, str(Path(__file__).parent))
import fresh_questions_check as fq


def problems(now=None):
    now = now or time.time(); p = []
    try:
        hb = float(open(H / "chief/cron/ticker_last_success").read().split()[0])
        if now - hb > 900: p.append(f"Hermes scheduler silent {int((now-hb)/60)} min")
    except Exception as e:
        p.append(f"scheduler heartbeat unreadable: {e}")
    p += fq.check(now=now)
    for name in ("growth-reminder", "fresh-questions-watchdog"):
        j = next((x for x in json.load(open(H / "chief/cron/jobs.json"))["jobs"] if x["name"] == name), None)
        if not j or not j.get("enabled", True): p.append(f"{name} missing/paused"); continue
        if j.get("last_status") not in ("ok", None, "delivery_queued", "delivered"): p.append(f"{name} last_status={j.get('last_status')}")
        lr = j.get("last_run_at")
        if lr and (now - datetime.fromisoformat(lr).timestamp()) / 3600 > 13: p.append(f"{name} did not run for 13h+")
    return p


if __name__ == "__main__":
    p = problems()
    if not p: print("OK"); sys.exit(0)
    msg = "\n".join("* " + x for x in p) + "\nFix: hermes status; hermes -p chief cron list; run python3 scripts/seo/growth_alert.py"
    print(msg)
    args = ["--dry-run"] if "--dry-run" in sys.argv else []
    subprocess.run([str(Path.home() / ".local/bin/hermes-notify"), *args, "--key", "growth-alert-" + datetime.now().strftime("%Y%m%d%H"), "-t", "Trendi growth routine FAILED", msg])
    sys.exit(1)
