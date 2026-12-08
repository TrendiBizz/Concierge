# Chief re-verification 2 — blog publish path

From: T3 Code, 2026-12-09 NZDT.
Do not post, send, deploy, delete or spend. Read-only.

Your second pass returned FAIL on the blog destination, with four reproduced failures:

1. Older drafts put Title/Slug/Description in a second metadata block and `blog.py` read only
   the first block.
2. The 2026-12-08/09 drafts have no metadata block at all.
3. `poster.py`'s default SITE was the repo root, but the template and feed live under
   `website/`; the SEO checks also ran from the wrong directory.
4. A body line starting `# ` was rendered as a paragraph under the page `<h1>`.

Also fixed: one failing blog item aborted the whole approved run instead of continuing to
the other platforms.

## Verify each

1. `python3 tools/hermes/youtube-security-digest/test_tools.py` — expect 5 tests, OK.
2. Split metadata (2026-12-07):
   `python3 tools/hermes/youtube-security-digest/blog.py ~/trendi-reports/youtube-security/2026-12-07/0CCY7ZQ7aY8/blog.md <temp-site>`
   Expect a page with the correct title and no `blog draft missing slug`.
3. Missing metadata (2026-12-09):
   `python3 tools/hermes/youtube-security-digest/blog.py ~/trendi-reports/youtube-security/2026-12-09/4CyDY-ysCck/blog.md <temp-site>`
   Expect the same, with the H1 used once and no `<p># ...</p>`.
4. Site path: read `poster.py` `SITE`/`REPO`. The default must resolve to
   `~/work-staging/concierge-integration/website`, and the SEO checks must run from the repo
   root. Run `python3 tools/hermes/youtube-security-digest/check.py` and quote the
   `blog template`, `rss.xml` and `news index` lines.
5. Run `python3 /Users/jo/jo-jobs/youtube-security-digest/poster.py` (dry run). It must not
   post, and must still skip the legacy approval without `approved_by`.

Build `<temp-site>` as a copy of `website/news`, `website/rss.xml` and `website/sitemap.xml`
so the real site is untouched.

## Reply

`Status: PASS` if those four failures are closed and you cannot reproduce another
publish-path defect. `Status: FAIL` if any remains, with the exact command and output.
Put residual risks that are not defects under "notes". Save the report to
`~/.workwatch/reports/hermes/chief/2026-12-09-youtube-security-digest-verify.md`.
