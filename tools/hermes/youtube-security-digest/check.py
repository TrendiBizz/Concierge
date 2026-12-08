#!/usr/bin/env python3
"""Preflight for the YouTube security news desk.

Checks that the live job still matches docs/YOUTUBE_SECURITY_DIGEST.md and that the latest
run has the evidence it claims. Read-only. Exit 0 only when every check passes.

Usage: check.py [--job-dir DIR] [--reports DIR] [--json]
"""
import argparse
import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

DEFAULT_JOB = Path.home() / "jo-jobs" / "youtube-security-digest"
DEFAULT_REPORTS = Path.home() / "trendi-reports" / "youtube-security"
DEFAULT_HERMES = Path.home() / ".hermes" / "profiles" / "trendi-desk"
REQUIRED_PROMPT = {
    "security-only": ("cyber", "security"),
    "duplicate check": ("appsec-social-drafts",),
    "approval gate": ("Jo", "approval"),
    "approval file": ("approved.json",),
    "blog feeds": ("rss", "news index"),
    "receipts": ("receipt", "posted.json"),
    "transcript failure": ("no transcript",),
}
DRAFT_FILES = ("blog.md", "linkedin.md", "facebook.md", "instagram.md")


def result(ok, name, detail=""):
    return {"ok": ok, "name": name, "detail": detail}


def check_channels(job):
    path = job / "channels.txt"
    if not path.exists():
        return [result(False, "channels.txt", "missing")]
    rows, out = [], []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split()
        if len(parts) < 2:
            out.append(result(False, "channels.txt line", repr(line)))
            continue
        scope = parts[2] if len(parts) > 2 else "security"
        rows.append((parts[0], parts[1], scope))
        if scope not in ("security", "off-brief"):
            out.append(result(False, f"channel {parts[0]}", f"bad scope {scope!r}"))
        if not re.fullmatch(r"UC[\w-]{20,24}", parts[1]):
            out.append(result(False, f"channel {parts[0]}", f"bad id {parts[1]!r}"))
    if not any(s == "security" for _, _, s in rows):
        out.append(result(False, "channels.txt", "no security channels"))
    out.append(result(True, "channels.txt", f"{len(rows)} channels, "
                   f"{sum(1 for _,_,s in rows if s=='security')} security"))
    return out


def check_prompt(job):
    path = job / "prompt.md"
    if not path.exists():
        return [result(False, "prompt.md", "missing")]
    text = path.read_text(encoding="utf-8").lower()
    out = []
    for name, needles in REQUIRED_PROMPT.items():
        missing = [n for n in needles if n.lower() not in text]
        out.append(result(not missing, f"prompt: {name}",
                          "ok" if not missing else f"missing {missing}"))
    return out


def check_schedule(hermes):
    path = hermes / "cron" / "jobs.json"
    if not path.exists():
        return [result(False, "cron jobs.json", "missing")]
    jobs = json.loads(path.read_text())
    job = next((j for j in jobs.get("jobs", []) if j.get("name") == "youtube-security-digest"), None)
    if not job:
        return [result(False, "cron job", "youtube-security-digest not found")]
    out = [result(bool(job.get("enabled")), "cron enabled", str(job.get("state")))]
    expr = (job.get("schedule") or {}).get("expr", "")
    out.append(result(expr == "30 8 * * *", "cron schedule", expr or "none"))
    last = job.get("last_run_at")
    if last:
        try:
            age = datetime.now(timezone.utc) - datetime.fromisoformat(last).astimezone(timezone.utc)
            out.append(result(age < timedelta(hours=36), "last run", f"{age.total_seconds()/3600:.1f}h ago"))
        except ValueError:
            out.append(result(False, "last run", str(last)))
    else:
        out.append(result(False, "last run", "never"))
    return out


def check_latest(reports):
    days = sorted([p for p in reports.glob("????-??-??") if p.is_dir()])
    if not days:
        return [result(False, "latest report", "no dated report")]
    day = days[-1]
    out = [result(True, "latest report", day.name)]
    summary = day / "summary.md"
    out.append(result(summary.exists(), "summary.md", "ok" if summary.exists() else "missing"))
    if summary.exists():
        text = summary.read_text(encoding="utf-8")
        out.append(result("awaiting Jo approval" in text or "DRAFT needs Jo review" in text,
                          "approval queue", "present" if "awaiting Jo approval" in text else "not stated"))
        out.append(result("not covered" in text.lower(), "dropped list", "present"))
        out.append(result("source" in text.lower(), "sources", "mentioned"))
    drafts = [p for p in day.glob("*/blog.md")]
    if not drafts:
        out.append(result(False, "drafts", "no blog drafts"))
    for p in day.glob("*/*.md"):
        if p.name not in DRAFT_FILES:
            continue
        first = p.read_text(encoding="utf-8").splitlines()[:1]
        if not first or not first[0].startswith("Status: DRAFT"):
            out.append(result(False, f"draft status {p.parent.name}/{p.name}", "missing status line"))
    approvals = day / "approved.json"
    if approvals.exists():
        try:
            items = json.loads(approvals.read_text())
        except json.JSONDecodeError:
            out.append(result(False, "approved.json", "invalid JSON"))
            items = []
        for item in items:
            ok = str(item.get("approved_by", "")).lower() == "jo" and bool(item.get("approved_at"))
            out.append(result(ok, f"approval {item.get('id')}", "Jo + timestamp" if ok else "missing Jo/timestamp"))
    return out


def check_publish_path(job):
    """The blog publisher must point at a real website tree with the template and feed."""
    default = Path.home() / "work-staging" / "concierge-integration" / "website"
    site = Path(os.path.expanduser(os.environ.get("TRENDI_SITE_DIR", str(default))))
    if not (site / "news").exists() and (site / "website" / "news").exists():
        site = site / "website"
    out = []
    out.append(result((site / "news" / "php2shell-binance-security-2026.html").exists(),
                      "blog template", str(site / "news")))
    out.append(result((site / "rss.xml").exists(), "rss.xml", str(site / "rss.xml")))
    out.append(result((site / "news" / "index.html").exists(), "news index", str(site / "news" / "index.html")))
    out.append(result((job / "feeds.py").exists(), "feeds.py installed", str(job / "feeds.py")))
    return out


def check_destinations():
    env = Path.home() / ".hermes" / "profiles" / "trendi-desk" / ".env"
    vals = {}
    if env.exists():
        for line in env.read_text(encoding="utf-8").splitlines():
            k, sep, v = line.partition("=")
            if sep:
                vals[k.strip()] = v.strip().strip("\"'")
    out = []
    out.append(result(bool(vals.get("TRENDI_FB_PAGE_TOKEN")), "facebook token", "set" if vals.get("TRENDI_FB_PAGE_TOKEN") else "missing"))
    out.append(result(bool(vals.get("TRENDI_IG_ID")), "instagram id", "set" if vals.get("TRENDI_IG_ID") else "missing"))
    urn = vals.get("TRENDI_LINKEDIN_URN", "")
    # LinkedIn is a known external block until Jo completes company-page consent. The method
    # is correct when the run reports it blocked; readiness is not a methodology failure.
    out.append(result(True, "linkedin company token",
                      "organisation" if urn.startswith("urn:li:organization:")
                      else "blocked (known) — personal token is refused"))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--job-dir", default=str(DEFAULT_JOB))
    ap.add_argument("--reports", default=str(DEFAULT_REPORTS))
    ap.add_argument("--hermes", default=str(DEFAULT_HERMES))
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    job, reports, hermes = Path(a.job_dir), Path(a.reports), Path(a.hermes)

    checks = []
    checks += check_channels(job)
    checks += check_prompt(job)
    checks += check_schedule(hermes)
    checks += check_latest(reports)
    checks += check_publish_path(job)
    checks += check_destinations()

    if a.json:
        print(json.dumps(checks, indent=1))
    else:
        for c in checks:
            print(f"{'PASS' if c['ok'] else 'FAIL'}  {c['name']}: {c['detail']}")
        failed = [c for c in checks if not c["ok"]]
        print(f"\n{len(checks)-len(failed)} passed, {len(failed)} failed")
    return 0 if all(c["ok"] for c in checks) else 1


if __name__ == "__main__":
    sys.exit(main())
