# Early Hints Link preload (2026-12-05)
Cause: Cloudflare Early Hints turned on, but origin sent no `Link: rel=preload`, so nothing to hint.
Fix: `website/_headers` `/*` block sends Link preload for the 4 site fonts. Test: api/tests/test_site_headers.py (mutation-checked: broken font path fails).
Proof: see deploy output below / live `curl -sI`.
