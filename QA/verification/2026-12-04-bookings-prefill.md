# 2026-12-04 — Bookings asked the customer to type what their own website already says

## Cause
The Bookings screen opened every business on a hard-coded Mon-Fri 09:00-17:00 and asked the owner
to tick the right days. Nothing read the opening hours from the site Concierge had already
imported, so the customer did data entry we could do, and an ambiguous "Allow Concierge to book
agreed appointments" tickbox sat on top of it.

## Fix
- `api/app/site_hours.py` reads hours from the business's own public page: schema.org
  `openingHoursSpecification` / `openingHours`, then a conservative text match ("Mon-Fri 7am-5pm").
  Ambiguous or impossible times are dropped, never guessed.
- `GET /owner/onboarding/booking-suggestion` reads the tenant's `site_url` through the same
  read-only public path as the brand suggestion. It writes nothing and returns empty hours on
  failure, so the screen still works.
- Studio Bookings now pre-fills the days and times from that suggestion and says
  "We read these opening hours from <site> — change anything that is wrong."
- The enable tickbox is gone. Saving usable days enables booking; "Turn customer booking off"
  is the explicit off switch. The required day ticks are marked, and Save refuses zero days.

## Proof
- `api/tests/test_site_hours.py` — 6 passed: JSON-LD specification, `openingHours` line, visible
  text, ambiguous text ignored, impossible/reversed times dropped, and the endpoint read path.
- Mutation: `_to_hhmm` forced to return None → 3 tests failed; restored → 6 passed.
- `pnpm run build` (tsc + vite) — passed.
- `api/tests/test_onboarding_hub_20261124.py` + `test_c3_onboarding.py` against the throwaway
  Postgres — 9 passed.

## Live end-to-end (2026-12-04, build Dtf2EwSp)
Headless Chrome, throwaway tenant `booking-prefill-2` (deleted after):
- Bookings tab reached; the "Allow Concierge to book agreed appointments" tickbox is gone.
- Required day hint present; the screen shows either "We read these opening hours from …" or
  "We could not read your opening hours from your website."
- `/owner/onboarding/booking-suggestion` answered **200**; no page errors.
- Pressing Save with the pre-filled days turned customer booking on.
- Fresh tenants get Mon-Fri 09:00-17:00 from the database. That placeholder now counts as unset
  while booking is off, so the site read actually runs; once saved and enabled, stored hours win.
