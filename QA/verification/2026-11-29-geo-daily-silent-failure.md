# GEO daily — 2026-11-29: a failed run now leaves a record (and DNS is still down)

## What the run said

`python3 scripts/seo/geo-daily.py` → **FAILED**, exit 1. Report:
`QA/verification/geo-daily/2026-11-29.md`.

Nothing was measured today: sitemap not fetched, 0 pages checked, IndexNow not pinged, Bing
prompts not checked. Last complete measurement remains 2026-11-24 (44 URLs, 0 failing,
`site:` present at position 10, none of the five prompts present).

Commit: `5ab6aa8`. Note `QA/verification/geo-daily/` is gitignored, so the daily reports are
machine-local evidence; this record is the committed account of them.

## Blocker (unchanged since 2026-11-27, not ours to fix from agent sessions)

System DNS resolution is unavailable on this Mac. Verified now, not assumed:

- `scutil --dns` → `No DNS configuration available`
- `python3 -c "socket.getaddrinfo('trendibizz.com',443)"` → `gaierror [Errno 8]`; same for
  `example.com`, `www.bing.com`. Literal IPs resolve fine (`1.1.1.1` → ok), so it is name
  resolution, not the network.
- `curl https://example.com/` → `000` (could not resolve); `curl --resolve
  trendibizz.com:443:104.21.57.104 https://trendibizz.com/sitemap.xml` → **200**.
- `ifconfig en0` → interface active, `192.168.1.96`, no DNS servers handed out.
- Fix needs admin: `networksetup -setdnsservers Wi-Fi 1.1.1.1` →
  `AuthorizationCreate() failed: -60008`; `sudo` → `you do not exist in the passwd database`.

**Next action (needs Jo at the keyboard):** restore DNS in a normal login session —
`networksetup -setdnsservers Wi-Fi 1.1.1.1 8.8.8.8` (or fix the router's DHCP DNS), then
`python3 scripts/seo/geo-daily.py`.

## Defect found and fixed

**Cause.** `main()` called `get(SITEMAP)` with no guard. On the first `URLError` the script died
with a traceback and wrote nothing — no report, no state, no exit summary. The 2026-11-25 to
2026-11-27 outage therefore produced *no* records at all, and a broken day looked identical to
a day the check never ran. It was found by hand, not by the monitoring. 2026-11-27 recorded the
fix as "proposed but NOT applied"; it is applied now.

**Fix.** `scripts/seo/geo-daily.py`:
- `main()` → `int`, wrapping the measurements in `run(today)` inside try/except.
- `write_failure_report(today, error)` writes `QA/verification/geo-daily/YYYY-MM-DD.md` (via
  `report_path`, so a failed re-run gets `-2.md` and never overwrites a real report) with the
  error, what was *not* measured, an explicit "this is not evidence that the site is healthy",
  and the next step. It does not touch `.geo-state.json`, so the next good run still records a
  true delta.
- `__main__` now `sys.exit(main())` — exit 1 on failure, 0 on success.

**Test.** `api/tests/test_geo_daily.py`:
`test_network_failure_writes_a_failed_report_instead_of_dying_silently` (dead `get` → exit 1,
one FAILED report containing the cause and "not evidence that the site is healthy", no state
file) and `test_a_successful_run_exits_zero_and_writes_no_failed_report` (404 sitemap still a
normal report, exit 0).

**Proof.** `python3 -m pytest api/tests/test_geo_daily.py -q` → `9 passed`. Mutated the fix
(replaced `write_failure_report(today, error)` with `pass`) → `1 failed, 8 passed`; restored →
`9 passed`. Operational proof: the live run above, on the still-broken resolver, wrote
`QA/verification/geo-daily/2026-11-29.md` with `script exit code: 1` and exited 1, where before
it produced a bare traceback and no file.

## Action for today (recommendation only — nothing written or published)

Weakest prompt: **"AI receptionist for small business"**. Every audience page we have is
vertical- or country-specific (`ai-office-builders`, `ai-office-clinics`,
`ai-office-real-estate`, `ai-office-nz`), and no page or title targets small business at all
(`grep -il "small business" website/*.html` → no title matches). Recommended: one page at
`/ai-receptionist-small-business` — what a solo/small team actually needs (call volume,
after-hours cover, cost per month vs a part-time receptionist), the real price, and internal
links from `/ai-office`, `/pricing`, `/virtual-receptionist`. Requires approval before writing
or publishing.

## Open

- DNS blocker above — until fixed, GEO daily measures nothing and every report will be FAILED.
- `site:trendibizz.com` was position 10 on 2026-11-24; worth a Bing Webmaster Tools look once
  DNS is back (indexed count vs 56 sitemap URLs in this checkout).
- The five prompts were all absent from Bing as of 2026-11-24; that is a content/naming gap
  ("AI office" vs "AI receptionist"), not a crawl fault.
