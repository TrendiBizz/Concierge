# 2026-12-09 — YouTube security digest: method checked and fixed

## Cause

Jo's instruction (T3 Code, 2026-12-08) was to take daily cyber/security news from his YouTube
subscriptions, rewrite it for Trendi, and post it to LinkedIn, Facebook, Instagram and the
trendibizz.com blog after showing him the exact text.

The live Hermes job `youtube-security-digest` (Trendi Desk, `a2ead93e1794`, 08:30 NZDT) only
did the first half:

1. It produced drafts but never posted. Its cron prompt said "DRAFTS ONLY ... never post",
   and the publisher was a dry-run script that no step invoked.
2. The source list included `IndieHackerNews`, a product channel. On 2026-12-07 that produced
   two non-security stories (e-signature law and an audiobook server).
3. `fetch.py` marked a video seen before its transcript succeeded, so one yt-dlp failure
   could silently lose a story. It also used a 24-hour window, so a late run lost videos.
4. The blog path could not publish: `blog.py` read only the first metadata block, the
   2026-12-08/09 drafts had no metadata block at all, it rendered a second H1, and the
   default site path pointed at the repo root instead of `website/`.
5. `poster.py` sent the whole draft header (`Source:`, `Channel:`, `URL:`) as public post
   text, and one failing platform aborted every remaining platform in the run.
6. There was no preflight and no receipt trail, so a green cron status was the only
   evidence.

## Fix

- **Method** — `docs/YOUTUBE_SECURITY_DIGEST.md` maps Jo's five requirements (source, daily,
  rewrite, destinations, approval) to concrete steps, gates and receipts.
- **Source** — `channels.txt` now carries `security` / `off-brief` scope; `fetch.py` skips
  off-brief channels. `IndieHackerNews` is kept as `off-brief`, not fetched.
- **Fetch** — 36-hour window; transcript retries across three runs in `pending.json`; a
  video is not marked seen until it has a transcript or three attempts have failed; a
  `no transcript` result is reported, never invented.
- **Triage** — the prompt requires a security-only gate and a duplicate check against
  `appsec-social-drafts` before a story is covered.
- **Draft format** — `Status` plus source block, then `Slug/Title/Description/Date/Lede`
  for the blog. `draftmeta.py` also accepts the older split-block drafts and derives the
  metadata from the H1 and folder when it is missing.
- **Blog and feeds** — `blog.py` renders the page and sitemap; `feeds.py` adds the news index
  card and RSS item, idempotently; `poster.py` runs the SEO checks from the repo root and
  refuses to call a blog published without a URL.
- **Publishing** — `poster.py` strips all draft frontmatter, requires
  `approved_by: Jo` + `approved_at`, refuses a personal LinkedIn token, generates the
  Instagram image, records a receipt per platform, and continues after one platform fails
  (exit 1 at the end, successes in the ledger).
- **Preflight** — `check.py` verifies the source list, prompt clauses, cron, latest run
  evidence, blog template/feed paths and destination readiness.
- **Live job** — the cron prompt now says "publish only when Jo's own approval is recorded
  in approved.json", and all eight files are installed in
  `~/jo-jobs/youtube-security-digest/` (backups in `backups/`).

## Proof

| Check | Result |
|---|---|
| `python3 tools/hermes/youtube-security-digest/test_tools.py` | 6 tests, OK (2026-12-09 09:58 NZDT) |
| `python3 tools/hermes/youtube-security-digest/check.py` | 23 passed, 0 failed |
| Live `python3 poster.py` (dry run) | 0 processed; legacy 2026-12-02 approval correctly skipped, nothing sent |
| Live `python3 -I fetch.py` | `new_videos=0 ... off_brief_channels=1 first_run=False` |
| Blog render, 2026-12-07 split metadata | page + sitemap, correct title, one H1 |
| Blog render, 2026-12-09 no metadata | page + sitemap, H1 used once, no `<p>#` |
| 2026-12-07 bullet list | 2 `<ul>` / 9 `<li>`, zero `<p>- ` |
| Abort isolation | 3 items × 2 platforms, two failures; all others posted; exit 1; ledger only successes |
| Mutation checks | removing the frontmatter strip, the H1 strip, or the abort handler makes its test red |

**Chief verification:** `Status: PASS`, 2026-12-09 09:57 NZDT, read-only.
Report: `/Users/jo/.workwatch/reports/hermes/chief/2026-12-09-youtube-security-digest-verify.md`.
Chief independently reproduced the six checks, the cross-day abort case and the bullet
render, and confirmed repo/live files are byte-identical. Jo's first FAIL findings (header
leak, four blog failures, abort, bullets) are in the archived pass reports
`…-verify-pass1.md` and `…-verify-pass2.md`.

## Remaining / not claimed

- **LinkedIn is still blocked** on Jo's company-page OAuth consent for page `147051434`.
  The current token is `urn:li:person`, which the publisher refuses. The correct output
  until then is a blocked report, not a post.
- **The next scheduled run (2026-12-10 08:30 NZDT) has not happened yet.** It is the first
  run under the new prompt. Check `youtube-security-latest.md` for the approval queue and
  `check.py` for PASS. This record verifies the method and the code, not a live post.
- Nothing was posted, sent, deployed, deleted or spent while verifying. The real
  `website/` tree was not written to; all render tests used a temp copy.
