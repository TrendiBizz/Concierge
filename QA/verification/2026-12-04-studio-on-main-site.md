# Studio moved to https://trendibizz.com/studio/ (2026-12-04)

## Cause
Jo: Studio is an integral part of the site, yet it lived at concierge.trendibizz.com/studio and
trendibizz.com/studio answered 404. The split came from the first VPS setup (dfe44b7, 2026-11-08);
no recorded reason.

## Fix
- `scripts/vps/Caddyfile`: `@studioapp` on trendibizz.com proxies /studio, /studio/*, /owner/*,
  /owner-ui, /onboarding, /quote/*, /invoice/*, /booking/*, /upload/*, /receipt/*,
  /api/v1/public-design/*, /api/v1/calendar/*.ics to the API, ahead of the static website, and
  `log_skip`s them (they carry tokens). Webhooks and OAuth callbacks stay on concierge.trendibizz.com
  only, where Stripe, Meta, Brevo, Google, LinkedIn, TikTok, X, Xero and M365 have them registered.
  The old host keeps serving everything it served; only /studio/install there 301s to the new host.
- Sign-in carry-over (`web/portal/src/moveHost.ts`): on the old host, Studio swaps the stored session
  for a one-hour single-use sign-in ticket (`/owner/auth/install-ticket`) and opens
  https://trendibizz.com/studio/#invite=<ticket>. Owners and installed phone apps are not signed
  out; the session token never enters a URL.
- API defaults (`config.py`): onboarding_url, owner_portal_url, stripe_portal_return_url on the apex.
  Box env OWNER_PORTAL_URL set by `scripts/vps/set-studio-origin.sh` (backs up api.env first).
  Email text (sales, releases), iPhone web clip URL, install page, legacy onboarding page updated.
- Pre-existing bug fixed: payment receipt links were built from PUBLIC_BASE_URL (the chat host, which
  has no /receipt route) and answered an empty 404. Now built from the Studio origin.
- Passkeys: relying party follows onboarding_url, so it is now trendibizz.com. Box had 0 passkeys
  registered, so none break.
- Website: 129 links in 61 pages now point to https://trendibizz.com/studio/; `site_seo.py` treats
  /studio/ as an app path on this host.

## Proof
- `api/tests/test_studio_on_main_site.py` (8 tests). Mutation-checked: building the receipt link from
  PUBLIC_BASE_URL again, and removing `log_skip @studioapp`, each fail it.
- Full suite: 2046 passed, 19 skipped. `site_seo.py check` OK.

## Deploy and live check (2026-12-04)
- Order: sync-tooling (gateway, Caddyfile valid), set-studio-origin.sh, deploy-api, deploy-studio,
  deploy-site (Cloudflare purged everything: the edge held the website's old 404 for /studio/).
- `verify-deploy.sh` exit 0; `seo-gate.sh` GATE RESULT: PASS.
- 200: trendibizz.com/studio/, /studio/install, /studio/manifest.webmanifest, /owner/version,
  /owner-ui; concierge.trendibizz.com/studio/ and /webhooks/brevo still 200; trendibizz.com/webhooks/stripe
  404 (webhooks deliberately not on the apex).
- trendibizz.com/studio/ GET: `cache-control: no-store`, cf-cache-status BYPASS (edge does not cache it).
- Box API reads owner_portal_url=https://trendibizz.com/owner-ui, onboarding_url=https://trendibizz.com/studio.
- Website access log: no /studio or /owner lines after the probes (log_skip works).
- Live Studio bundle on the old host contains the install-ticket carry-over.
- Live browser check `QA/verification/studio_move_browser.cjs` (14/14 PASS, headless Chrome, test
  tenant test-acme-construction): invite sign-in on the new host; old-host session carried across
  signed in with no token in any URL; signed-out old-host visitor lands on the new sign-in; old install
  page redirects; manifest scope and service worker on the new host. Box stripe_portal_return_url =
  https://trendibizz.com/studio/.

## Security: session in an httpOnly cookie (4a55610)
- Risk: Studio now shares an origin with the marketing pages and their third-party scripts (GA,
  Cloudflare insights, chat widget); a token in localStorage was readable by all of them.
- Fix: POST /owner/auth/cookie sets the session as `concierge_session`, HttpOnly, Secure,
  SameSite=Strict, Path=/. Studio keeps only "cookie" in storage and sends it as its bearer;
  current_user then reads the cookie. Old stored tokens migrate on next visit. Logout ends the session
  and clears the cookie. Cross-site POSTs are refused by the owner_boundary origin check (403).
- Website pages already send a strict CSP (no inline script, allowlisted script hosts,
  frame-ancestors none), checked live on /pricing.
- Proof: 5 tests in test_studio_on_main_site.py (flags, fallback, logout, cross-site 403, Studio
  storage); mutation: httponly=False fails it. Full suite 2051 passed. Live: cookie flags read from
  the browser jar, document.cookie cannot see it, storage holds only "cookie".
