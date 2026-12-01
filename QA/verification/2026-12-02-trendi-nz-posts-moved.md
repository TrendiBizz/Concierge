# Ten trendi-nz posts re-published on Trendi Limited (147051434)

**Date:** 2026-12-02
**Area:** LinkedIn Company Pages
**Commits:** `d5dc118` (capture + migration script), this record.

## What was done

The ten posts publicly visible on `trendi-nz` were captured before the page merge, then
re-published one by one on the retained page **Trendi Limited** (`147051434`) through its Page
composer. The source page is still live; the merge will delete its copies.

All ten source texts are present on the new page, **exact-match verified** from the public
`https://www.linkedin.com/company/trendi-limited/posts/` JSON-LD (10 live, 10 source, zero
duplicates, zero missing). No media was attached to the source posts beyond the page logo.

| # | Original date | New post |
|---|---|---|
| 1 | 2026-11-29 | https://www.linkedin.com/posts/trendi-limited_the-1password-breach-what-happened-whether-activity-7533632831084859393-4crq |
| 2 | 2026-11-27 | https://www.linkedin.com/posts/trendi-limited_aisecurity-appsec-mcp-activity-7533632946826678273-x0Kx |
| 3 | 2026-11-27 | https://www.linkedin.com/posts/trendi-limited_cybersecurity-cloudsecurity-infosec-activity-7533633022231744512-VBRk |
| 4 | 2026-11-20 | https://www.linkedin.com/posts/trendi-limited_your-customers-need-answers-your-business-activity-7533633126862880768-9Fxp |
| 5 | 2026-11-18 | https://www.linkedin.com/posts/trendi-limited_concierge-ai-receptionist-and-ai-office-activity-7533633184089980928-T0Qf |
| 6 | 2026-11-18 | https://www.linkedin.com/posts/trendi-limited_aisearch-seo-robotstxt-activity-7533633229468405760-02s0 |
| 7 | 2026-11-17 | https://www.linkedin.com/posts/trendi-limited_ai-smallbusiness-customerservice-activity-7533633277249654785-CzWz |
| 8 | 2026-11-15 | https://www.linkedin.com/posts/trendi-limited_four-website-checks-from-the-last-fortnight-activity-7533633326277066753-Mpmt |
| 9 | 2026-10-31 | https://www.linkedin.com/posts/trendi-limited_three-things-from-the-last-fortnight-worth-activity-7533633376436817921-sHmM |
| 10 | 2026-10-29 | https://www.linkedin.com/posts/trendi-limited_seo-websitesecurity-smallbusiness-activity-7533633428026621955-hzAg |

The new posts carry today's publication date; LinkedIn cannot backdate. `--label-original-date`
remains available in `scripts/social/repost-linkedin-posts.py` for any future replay.

## Merge status (separate from the post copy)

- Super Admin confirmed on both pages: Jo van der Burgh on **Trendi Limited** (`147051434`) and
  **Trendi** (`146891966`, 10 followers).
- The names differ: **Trendi** vs **Trendi Limited**. LinkedIn's merge criteria say the names must
  match; the support ticket explains that both are TRENDI LIMITED (NZ company 9161240) and the
  difference is the legal suffix.
- A live **Company Page** support chat is open with Preetham Kumar S. He has the two org IDs and
  the retain/retire instruction, and is processing the merge. Case number pending.
- **Do not use** `https://www.linkedin.com/help/linkedin/ask/mda` — that is the member-account
  merge form, not a Company Page merge.

## Capture before the merge

Source content and the new URLs are in
`marketing/linkedin/trendi-nz-posts.json`; the dry-run-first replay tool is
`scripts/social/repost-linkedin-posts.py`.
