# Chief verification brief — YouTube security daily digest

From: T3 Code (Jo's session), 2026-12-09 NZDT.
To: Chief (`chief`).
Do not post, send, deploy, delete or spend. This is a read-only verification.

## Jo's instruction to verify against

Jo, 2026-12-08, T3 Code:

> test news from our Youtube subscriptions daily regarding cyber or security and post daily
> to our LinkedIn, Facebook, Instagram and Trendbizz.com blog. It should rewrite the data
> from our perpective and aalways show me before posting

## What changed

The live Hermes job `youtube-security-digest` (Trendi Desk, `a2ead93e1794`, 08:30 NZDT)
previously produced drafts and never posted. Its source list included a non-security channel,
its transcript handling could silently lose a video, and the blog path could not update the
news index or RSS feed.

The corrected method is `docs/YOUTUBE_SECURITY_DIGEST.md` in
`/Users/jo/work-staging/concierge-integration`. The code is in
`tools/hermes/youtube-security-digest/` and installed in
`/Users/jo/jo-jobs/youtube-security-digest/`.

## Verify, independently

1. Read the method doc and the live `prompt.md`.
2. Run:
   - `python3 tools/hermes/youtube-security-digest/test_tools.py`
   - `python3 tools/hermes/youtube-security-digest/check.py`
   - `python3 /Users/jo/jo-jobs/youtube-security-digest/poster.py` (dry run)
   - `python3 -I /Users/jo/jo-jobs/youtube-security-digest/fetch.py` (read-only check; it may write its own runtime state, nothing is posted)
3. Check each requirement:
   - **Source**: only cyber/security channels; `off-brief` channels are not fetched.
   - **Daily**: cron is enabled at 08:30 NZDT, last run fresh, 36-hour window.
   - **Rewrite**: drafts use Trendi voice and verified primary sources, not transcript copy.
   - **Destinations**: LinkedIn, Facebook, Instagram and the trendibizz.com blog each have a
     defined path; the blog updates news index + RSS + sitemap; Instagram has an image.
   - **Approval**: nothing posts without Jo's own approval in `approved.json`; a personal
     LinkedIn token is refused; blocked destinations are reported, not faked.
4. Look for one thing the method still gets wrong. If you find a defect, say exactly where
   and what the correct behaviour is. Do not fix it yourself.

## Reply format

`Status: PASS` or `Status: FAIL`.

Then a five-row table (Source, Daily, Rewrite, Destinations, Approval) with PASS/FAIL and one
line of evidence each. Then list any remaining gap that is outside the method's control
(for example LinkedIn company-page consent). Quote the exact command output you relied on,
not a summary of it.
