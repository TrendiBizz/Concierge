# 2026-12-04 Fresh install: every invitation starts at "put Concierge on your phone"

## Defect (Jo)
A new owner's emailed link must always begin as a brand-new install, never inherit another invite's state.

## Cause
The phone-step decision used per-browser memory (sessionStorage/localStorage). Leftovers from an earlier
invite on the same origin could hide the phone step. Fix (earlier same day): decide from the server's
`onboarding_progress.app_installed_at` (`App.tsx`: `setPhoneFirst(!isInstalled() && !p.app_installed_at && !phoneStepSkipped())`).

## Proof (live, real browser, ACME Construction `test-acme-construction`, box recreated with `send-owner-invite.sh --fresh`)
`QA/verification/fresh_install_browser.cjs` against https://trendibizz.com with two one-use links:
- A, clean browser: first screen "Start by putting Concierge on your phone"; server `app_installed_at` null; Next opens Quick Setup. PASS.
- B, browser with leftovers planted (`concierge.tour=done`, `concierge.phoneStep=skipped`) then a fresh invite: still starts at the phone step; `app_installed_at` null; phone step still shown after reload. PASS.
- Info: `needs_setup=false` for ACME (seeded name, website and 15 knowledge docs), by design in `needs_setup()`; the phone step is gated by `app_installed_at`, not `needs_setup`.
- Screenshots: `outputs/screenshots/1-phone-first-clean-browser.png`, `2-quick-setup-after-next.png`, `3-phone-first-dirty-browser.png`, `4-after-reload-same-tab.png`.

## Test
`api/tests/test_phone_first.py`. Mutation check: removing `!p.app_installed_at` from `setPhoneFirst(...)` makes `test_first_screen_after_sign_in_is_the_phone_step` fail; restored.
Also fixed a stale assertion: `test_home_qr...` expected the QR above the dashboard, but d3708c9 deliberately moved Home to lead with Start here; test now asserts QR is below.
