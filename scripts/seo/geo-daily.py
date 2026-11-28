#!/usr/bin/env python3
"""Daily GEO/AI-visibility check for trendibizz.com.

No ranking can be guaranteed or switched on. This checks the things that can be
measured daily and pings IndexNow for changed pages so Bing (which feeds ChatGPT
and Copilot) re-crawls quickly.

Output: QA/verification/geo-daily/YYYY-MM-DD.md (created, not overwritten).
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import re
import sys
import traceback
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "QA/verification/geo-daily"
STATE = ROOT / ".geo-state.json"
SITE = "https://trendibizz.com"
SITEMAP = f"{SITE}/sitemap.xml"
KEY = "3a226d049abaa3f61aeeb0b3f9a6c6b9"
UA = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/141 Safari/537.36"}
PROMPTS = [
    "AI receptionist",
    "AI receptionist cost",
    "best AI receptionist",
    "AI answering service vs human",
    "AI receptionist for small business",
    "Trendi Concierge",
]


# Cloudflare injects a per-request bot-challenge script (random `ray` token) into every HTML
# response. Measuring `len(text)` therefore changed on every fetch: the 2026-11-15 and 2026-11-16
# runs both reported *every* page as changed and re-pinged IndexNow for the whole site daily.
SCRIPT_BLOCK = re.compile(r"<script\b[^>]*>.*?</script>", re.S)
CF_MARKERS = ("__CF$cv$params", "cdn-cgi/challenge-platform", "challenge-platform/scripts",
              "cloudflareinsights.com/beacon")
MODIFIED = re.compile(r'"dateModified"\s*:\s*"([^"]+)"')
# Cloudflare also stamps a fresh CSP `nonce="..."` on its analytics beacon on every request. Left
# in, it changed the digest on every fetch: the 2026-11-21 and 2026-11-22 runs both reported all
# 44 pages changed and re-pinged IndexNow for the whole site. A nonce is never page content.
NONCE = re.compile(r'\snonce="[^"]*"')


def fingerprint(text: str) -> str:
    """Stable fingerprint of the page's own content, ignoring the Cloudflare injection."""
    stable = SCRIPT_BLOCK.sub(
        lambda m: "" if any(marker in m.group(0) for marker in CF_MARKERS) else m.group(0), text)
    stable = "\n".join(
        line for line in stable.splitlines()
        if not any(marker in line for marker in CF_MARKERS))
    stable = NONCE.sub("", stable)
    modified = MODIFIED.search(stable)
    digest = hashlib.sha256(stable.encode()).hexdigest()[:16]
    return digest + ":" + (modified.group(1) if modified else "")


def get(url: str, timeout: int = 25) -> tuple[int, bytes]:
    request = urllib.request.Request(url, headers=UA)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.status, response.read()
    except urllib.error.HTTPError as error:
        return error.code, b""


def bing_visibility(query: str) -> tuple[bool, int | None]:
    """Bing HTML result page: is trendibizz present, and at what result position.

    The RSS endpoint ignores these queries, so this parses the normal result list.
    """
    url = "https://www.bing.com/search?count=20&q=" + urllib.parse.quote(query)
    status, body = get(url)
    if status != 200:
        return False, None
    text = body.decode("utf-8", "replace")
    blocks = text.split('class="b_algo"')
    for position, block in enumerate(blocks[1:], 1):
        if "trendibizz" in block.lower():
            return True, position
    return "trendibizz" in text.lower(), None


def report_path(today: str) -> Path:
    """Today's report, never overwritten.

    The state file is saved at the end of a run, so a second run on the same day reports
    "0 changed" — it has nothing left to compare against. Writing that over the first run's
    report replaced the day's real delta (44 pages, IndexNow pinged) with "nothing changed",
    and the file is the only record of it. Runs after the first get `YYYY-MM-DD-2.md`, `-3`, …
    """
    candidate = OUT / f"{today}.md"
    run = 2
    while candidate.exists():
        candidate = OUT / f"{today}-{run}.md"
        run += 1
    return candidate


def write_failure_report(today: str, error: BaseException) -> Path:
    """A failed run is a measured outcome and must leave a record.

    Before 2026-11-29 `main()` crashed straight out on the first network error: no report, no
    exit summary, nothing. The DNS outage of 2026-11-25 to 2026-11-27 therefore looked exactly
    like "the check never ran" — three silent days, discovered only by hand. A FAILED report
    says plainly that no measurement was taken, which is not the same as "the site is healthy".
    """
    target = report_path(today)
    target.write_text("\n".join([
        f"# GEO daily check — {today} — FAILED",
        "",
        f"- error: {type(error).__name__}: {error}",
        "- sitemap: not fetched (run aborted before any measurement)",
        "- pages checked: 0",
        "- IndexNow: not pinged",
        "- Bing prompts: not checked",
        "- script exit code: 1",
        "",
        "## What this means",
        "No measurement was taken. This is not evidence that the site is healthy, and it is",
        "not a content or ranking signal.",
        "",
        "## Next step",
        "Fix the cause, then re-run `python3 scripts/seo/geo-daily.py`. A failed run does not",
        "consume a report number beyond its own file, so the next good run still records a delta.",
        "",
    ]))
    print(f"FAILED: {type(error).__name__}: {error}")
    print(f"report: {target}")
    return target


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    today = dt.date.today().isoformat()
    try:
        run(today)
    except Exception as error:  # noqa: BLE001 — a silent crash is the defect being fixed
        traceback.print_exc()
        write_failure_report(today, error)
        return 1
    return 0


def run(today: str) -> None:
    report = [f"# GEO daily check — {today}", ""]
    state = json.loads(STATE.read_text()) if STATE.exists() else {}

    # Sitemap and page health
    status, body = get(SITEMAP)
    urls = []
    if status == 200:
        try:
            root = ET.fromstring(body)
            urls = [n.text.strip() for n in root.iter() if n.tag.endswith("loc") and n.text]
        except ET.ParseError:
            pass
    report.append(f"- sitemap: HTTP {status}, {len(urls)} URLs")
    changed = []
    failures = []
    for url in urls:
        code, page = get(url)
        if code != 200:
            failures.append(f"{url} ({code})")
            continue
        page_fingerprint = fingerprint(page.decode("utf-8", "replace"))
        if state.get(url) != page_fingerprint:
            changed.append(url)
            state[url] = page_fingerprint
    report.append(f"- pages checked: {len(urls) - len(failures)}, failing: {len(failures)}")
    if failures:
        report.append("  - " + "\n  - ".join(failures))
    report.append(f"- changed since last run: {len(changed)}")

    # IndexNow for changed pages (Bing/Yandex/Seznam, feeds ChatGPT's Bing index)
    if changed:
        payload = json.dumps({
            "host": "trendibizz.com", "key": KEY,
            "keyLocation": f"{SITE}/{KEY}.txt", "urlList": changed[:100],
        }).encode()
        request = urllib.request.Request(
            "https://api.indexnow.org/indexnow", data=payload,
            headers={**UA, "Content-Type": "application/json; charset=utf-8"})
        try:
            with urllib.request.urlopen(request, timeout=25) as response:
                report.append(f"- IndexNow: HTTP {response.status} for {len(changed)} URLs")
        except Exception as error:  # noqa: BLE001
            report.append(f"- IndexNow failed: {error}")
    else:
        report.append("- IndexNow: nothing changed")

    # Bing visibility (proxy for ChatGPT/Copilot retrieval)
    for label, query in [("site:trendibizz.com", "site:trendibizz.com")] + [(p, p) for p in PROMPTS]:
        present, position = bing_visibility(query)
        report.append(f"- Bing `{label}`: {'present' if present else 'not present'}"
                      + (f", position {position}" if position else ""))

    report += ["", "## Manual AI checks (weekly)", "",
               "Ask each prompt in ChatGPT, Perplexity and Gemini; record whether Trendi is",
               "named or linked. Bing visibility above is a proxy, not the AI answer.", ""]
    target = report_path(today)
    target.write_text("\n".join(report))
    STATE.write_text(json.dumps(state, indent=1))
    print("\n".join(report[:1] + [line for line in report if line.startswith("- ")]))
    print(f"report: {target}")


if __name__ == "__main__":
    sys.exit(main())
