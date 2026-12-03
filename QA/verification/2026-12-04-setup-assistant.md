# 2026-12-04 Setup assistant, website at checkout, test purchase

## Defect (Jo)
A new owner opened the emailed link and landed on an empty dashboard with only an install QR.
No questions, no setup.

## Cause
- Whether to open Setup hung on `sessionStorage['concierge.startAtSetup']`, a per-tab flag set
  only when a fresh `#invite=` link was redeemed. Any other way in (bookmark, installed app,
  second tab) went to Home. The guide tour was per-browser `localStorage` and only explained buttons.
- Nothing asked the server whether the business was set up. `trendibizz` (created 2026-11-16) had
  no `onboarding_progress` row and still opened on Home.
- Checkout (Stripe Payment Link) collected only email; the business had no website.
- Found on the way: the Setup hub's "add a knowledge note" posted `{content, kind}` to
  `/owner/knowledge`, whose model forbids extra fields and requires `text`, so it always failed (422).

## Fix
- API: `GET /owner/onboarding/progress` returns `needs_setup` (true until the hub's identity stage
  is done, the business launched, or it already has a name, website and read pages).
  `PATCH /owner/onboarding/profile` also takes `persona`, `min_notice_hours`, `max_days_ahead`.
- Studio: `SetupAssistant.tsx`, nine screens (website, business and trade, hours, services and
  prices, channels, bookings, tone, alerts, review). Opens whenever `needs_setup`; "Do this later"
  leaves a banner on Home. The tab flag is gone. Hub note posts `{title, text}`.
- Checkout: the pricing pay button opens a "Before you pay" dialog (business, website, email),
  `POST /api/checkout-intent` stores it in `checkout_intents` and the browser goes to Stripe with
  `client_reference_id`. The webhook reads it back (or a Stripe custom field `website`) and creates
  the business with its website. If our API is down the buyer still reaches Stripe.
- Test purchase: `POST /admin/billing/test-purchase` (admin) runs the same intent and provisioning
  with no TRB invoice number, no email and no operator alert; slug `test-…`; returns the link.
  Script: `scripts/vps/test-purchase.sh`.
- `start_business()` now uses the row `tenants.create()` returns. It used to look the slug up
  again, which would hand a second business the first one's row when the slug was taken.

## Proof
- `api/tests/test_setup_assistant_20261204.py` (4 tests, real Postgres). Mutation-checked: dropping
  the website from `provision()`, re-looking-up the slug, and `needs_setup` always false each fail it.
- Full suite: 2040 passed, 19 skipped. `site_seo.py check` OK; page API contract OK.
- Two pre-existing failures from d413f1a (news article missing from `tools/a2ui/pages.json` and the
  stale search index) fixed by regenerating both.
- Live: see "Deploy and live check" below.

## Follow-up: old welcome wizard deleted (Jo, 2026-12-04)
- `LegacySetup` and the helpers only it used (FileInput import, Business, readRaw, Capability/
  CAPABILITIES/Capabilities, Suggestion, ACCENT_PRESETS, TIMEZONES) removed from `web/portal/src/App.tsx`
  (476 lines). Tests that only pinned its text removed:
  `test_setup_detects_an_already_configured_business`,
  `test_the_chat_page_is_still_offered_as_a_link_but_not_as_an_app`. Portal build clean.
