# Try Concierge and included add-ons: live check (2026-12-23)

- **Deployed:** `0ede603c` (#114, #118, #119, #120, #121). Tooling, API and site published with the repo scripts.
- **Parity:** `verify-deploy.sh` exit 0. `seo-gate.sh` printed `GATE RESULT: PASS`. IndexNow accepted 22 URLs.
- **News:** no live-only article before the deploy. All sitemap URLs answered 200 after it.
- **Demo, real model:** it gave the correct price, said it had no detail on a question the site does not cover, and refused a loopback address with a port.
- **Page cache:** the first answer about add-ons said "no extras included". The demo keeps page text for ten minutes and still held the pre-deploy wording. After it expired, two out of two answers said all 22 are included. Wait ten minutes before testing the demo after a content deploy.
- **Browser:** 1280px and 390px, no sideways scrolling, form to answer works. `?internal=1` turned analytics off.
- **Defect found and fixed:** field example text was browser grey at 3.15:1 on navy. `website/styles.css` now sets it, covered by `api/tests/test_try_site.py`.
- **Measurement note:** `/ai-office-cost` changed in this deploy (add-on wording and one link) inside its window to 30 December. Read that review with this date in mind.
