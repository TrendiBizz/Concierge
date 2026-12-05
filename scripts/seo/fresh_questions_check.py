#!/usr/bin/env python3
"""Watchdog for the Hermes job trendi-fresh-questions (08:00 and 20:00 NZ).

Exit 0 = last run is recent, ok, and its report passed the reply validator.
Exit 1 = stale, failed, or no valid report; prints why.
Usage: python3 scripts/seo/fresh_questions_check.py [--max-age-hours 13]
"""
import json, subprocess, sys, time
from datetime import datetime
from pathlib import Path

JOBS = Path.home() / ".hermes/profiles/chief/cron/jobs.json"
REPO = Path("/Users/jo/work-staging/concierge-integration")  # absolute: a copy runs from ~/.hermes/profiles/chief/scripts/
REPORTS = REPO / "outputs/fresh-questions"
VALIDATOR = REPO / "scripts/seo/validate_replies.py"


def check(jobs_path=JOBS, reports=REPORTS, max_age_h=13.0, now=None):
    now = now or time.time()
    job = next((j for j in json.loads(Path(jobs_path).read_text())["jobs"]
                if j["name"] == "trendi-fresh-questions"), None)
    if not job:
        return ["job trendi-fresh-questions missing"]
    problems = []
    if not job.get("enabled", True):
        problems.append("job is paused/disabled")
    last = job.get("last_run_at")
    if not last:
        problems.append("job never ran")
    else:
        age = (now - datetime.fromisoformat(last).timestamp()) / 3600
        if age > max_age_h:
            problems.append(f"last run {age:.1f}h ago (max {max_age_h}h)")
    if job.get("last_status") != "ok":
        problems.append(f"last_status={job.get('last_status')} error={job.get('last_error')}")
    files = sorted(Path(reports).glob("20??-??-??-????.md"))
    if not files:
        problems.append("no report file")
    else:
        r = subprocess.run([sys.executable, str(VALIDATOR), str(files[-1])], capture_output=True, text=True)
        if "PASS" not in r.stdout:
            problems.append(f"validator not PASS on {files[-1].name}: {r.stdout.strip()[:120]}")
    return problems


if __name__ == "__main__":
    h = float(sys.argv[sys.argv.index("--max-age-hours") + 1]) if "--max-age-hours" in sys.argv else 13.0
    p = check(max_age_h=h)
    print("OK" if not p else "FAIL: " + "; ".join(p))
    sys.exit(1 if p else 0)
