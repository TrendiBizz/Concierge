# Box-only news article and Caddy route recovered from production

**Date:** 2026-12-02
**Area:** `website/`, `scripts/vps/Caddyfile`, `tools/a2ui/pages.json`
**Commit:** `1d81a2b` (site + Caddy), `1c6181e` (checkpoint with the page inventory entry).

## Cause

`verify-deploy.sh` reported drift in `website/site` and `scripts/vps` while `api/app`,
`api/static` and `api/migrations` matched. The box had content that did not exist in git:

- `website/news/chu-de-bordeaux-breach.html`, a 2 December 2026 news article, plus its rows in
  `news/index.html`, `rss.xml` and `sitemap.xml`.
- An extra `/api/v1/social-media/*` path on the `chat.trendibizz.com` Caddy block.

The box also held `news/index.html.bak-20261202-082547`, i.e. the index was edited in place on
production. This is exactly the drift the 2026-11-15 rule exists to catch. A clean API deploy
was impossible because `deploy-api.sh` ends in `verify-deploy.sh`.

## Fix

Brought the box state into the repo, then fixed the defects it carried:

- Article `BreadcrumbList` position 3 named the 1Password article; now names this article.
- Article `body class` was `page-1password-breach-what-to-do`; now `page-chu-de-bordeaux-breach`.
- SEO gate failures: title 62 chars (limit 60) and description 198 (limit 160). Shortened to
  57 and 133 in the article, news index and RSS, keeping the same claim and caveat.
- Regenerated `website/sitemap.xml` with `python3 scripts/seo/site_seo.py sitemap --write`
  (never hand-edited), rebuilt `website/ui/search-index.json`, and corrected the RSS
  `lastBuildDate`.
- Registered `news/chu-de-bordeaux-breach.html` in `tools/a2ui/pages.json` (the A2UI inventory
  test requires every HTML page).
- `scripts/vps/Caddyfile` is now byte-identical to the live box (adds the social-media path;
  no trailing newline, matching production).

## Proof

- `python3 scripts/seo/site_seo.py check` → `OK: 59 pages — canonical, robots, h1, snippet,
  dates, links, sitemap and IndexNow key all agree`.
- `python3 scripts/seo/link_audit.py` → `59 pages checked / no problems`.
- Full API suite: **2023 passed, 19 skipped**.
- `deploy-site.sh` → `OK: repo and box agree`; Cloudflare cache purged; IndexNow HTTP 200 for
  `https://trendibizz.com/news` and `/news/chu-de-bordeaux-breach`.
- Standalone `KEY=./Concierge ./scripts/vps/verify-deploy.sh` → **exit 0**.
- Live article returns the corrected `<title>` and `page-chu-de-bordeaux-breach`.

## Note for the next session

Production content still gets edited on the box by something outside this repo (the `.bak`
file and the 08:25 mtime are the evidence). The next deploy will surface any further drift.
Find and stop that writer, or route it through `deploy-site.sh`, before it publishes unreviewed
content or fails the SEO gate again.
