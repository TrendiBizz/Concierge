# 2026-12-04 — Studio first screen, onboarding checklist, and the clipped header

## Cause

Jo opened `/studio` after startup and got the Home dashboard for a business with no activity:

- a "What is new in Version 1" card, zeroed KPIs, and "Nothing is waiting for you" — no
  indication of what to do first;
- the Setup assistant only opened if `needs_setup` was true **and** the phone step had not
  already been dismissed, so a direct visit could land on Home with a small banner instead;
- the brand block in the top-left was cut off ("Powered by Tr…") because `.c-brand-sub` was
  `white-space: nowrap` inside a fixed 272px grid column; its overflow was painted under the
  topbar, whose sticky background hid it.

Screenshot evidence: the Home dashboard with QR + "What is new" and no next action, and the
header crop where the three selects cover the brand line.

## Fix

`web/portal/src/App.tsx`

- when `/owner/onboarding/progress` says `needs_setup`, the shell switches from `home` to
  `setup` on load, so a new business opens on the one page that tells it what to do.

`web/portal/src/Home.tsx`

- a **Start here** card, first on the page, built from the server's own `auto_checks`:
  business knowledge, alert contact, calendar/booking, and channels (phone/email/SMS). It shows
  `n of 4 done`, numbers each step, highlights the next one in the brand colour, and each button
  navigates straight to the screen that does the work. It disappears once all four are done.
- `Home` now takes `onNavigate` so those buttons switch tabs instead of dumping the owner on a
  page they then have to find in the sidebar.

`web/portal/src/shell.css`

- `.c-brand` and its text child get `min-width: 0`; the name is ellipsised and the
  "Powered by Trendi · version · Privacy" line wraps instead of running under the topbar.

## Proof

```
$ cd web/portal && npx tsc -b        # exit 0
$ npm run build                      # ✓ built in 495ms
$ pytest -q tests/test_phone_first.py tests/test_studio_shell.py tests/test_pwa_install.py \
           tests/test_crawl_findings.py tests/test_onboarding_hub_20261124.py \
           tests/test_portal_calls_real_endpoints.py
69 passed
```

The phone-first test's exact `<Home … />` string was updated for the new `onNavigate` prop.
Deployed with `scripts/vps/deploy-studio.sh`: build `BmabN6nm`, `/studio` 200. The live Home
chunk `https://trendibizz.com/studio/assets/Home-CYgzUQdc.js` contains `Start here`,
`Tell Concierge about your business` and `/owner/onboarding/progress`.

## Follow-up — a wordmark logo exposed a second header failure

The first fix let the sub-line wrap, which is right for an initials mark but wrong when the
tenant's logo is a wordmark: a 42px-tall "trendi" image took ~120 of the 232 usable pixels, so
"Powered by Trendi · Version 1 · Privacy" wrapped to four lines and was clipped by the topbar
(seen while capturing the change screenshots on 2026-12-04).

- the logo is capped at 84px wide with `object-fit: contain`, keeping ~136px for text;
- `.c-brand-sub` is clamped to two lines with an ellipsis, so no fourth line can be cut off;
- `.c-brand` and its text child clip, so nothing can paint under the topbar even with an
  unexpectedly wide logo.

Proof screenshots (local, `outputs/` is gitignored):
`outputs/screenshots/2026-12-04-studio-changes/01-invite-phone-step.png`,
`02-header.png`, `03-quick-setup.png`, `04-configuring-spinner.png`,
`05-auto-configured.png`, `06-home-start-here.png`.
