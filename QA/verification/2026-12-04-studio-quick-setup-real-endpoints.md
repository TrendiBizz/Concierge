# 2026-12-04 — Studio Quick Setup called endpoints that do not exist

## Cause

The 2026-12-04 rewrite that replaced the 7-stage `OnboardingHub` with a single-page Quick Setup
(e568a15 and the four commits before it) invented three API calls that the API has never served:

| Quick Setup called | Real route |
| --- | --- |
| `POST /owner/onboarding/scan` | `GET /owner/onboarding/brand-suggestion?website=…` |
| `POST /owner/knowledge/crawl` | `POST /owner/knowledge/import-website` |
| `PUT /owner/onboarding` | `PATCH /owner/onboarding/profile` (plus `PUT /owner/media/brand`) |

`/owner/onboarding/scan` and `/owner/knowledge/crawl` were 404s, so **Auto-configure my Concierge**
always ended in "Request failed (404)" and never configured or launched a business.
`PUT /owner/onboarding` matched a path that only serves GET, so **Save & Launch** was a 405.

The old hub (before 2ae6a97) used the real routes; the rewrite lost them. The existing
`test_every_portal_api_path_exists_in_the_api` missed the PUT because it compared paths only,
not methods.

## Fix

`web/portal/src/OnboardingHub.tsx`:

- auto-configure reads `brand-suggestion`, saves with `PATCH /owner/onboarding/profile` and
  `PUT /owner/media/brand`, then imports knowledge with `POST /owner/knowledge/import-website`
  (the importer reads the tenant's `site_url`, so it must run after the PATCH);
- Save & Launch uses the same profile PATCH + brand PUT, and refuses an empty business name
  before the request instead of surfacing a 422;
- empty notify fields are omitted, because `phone_safe` would try to normalise an empty string.

`api/tests/test_portal_calls_real_endpoints.py` now records **method + path** for every
`api(...)` literal, so a call to an existing path under the wrong verb fails. Concatenated
calls (`api('/owner/social/approvals/' + token, 'POST')`) are matched by prefix under any verb,
because the call-site regex cannot see the verb after the concatenation.

## Tests updated to the current product

The same rewrite intentionally removed the 7-stage wizard and the auto-popup tour, which left
seven stale assertions red on `main` (8 failures in the full suite). They now assert the current
contract instead of the deleted one:

- `test_crawl_findings.py`: the tab header must not promise 5 or 7 steps; it must say Quick Setup.
- `test_onboarding_hub_20261124.py`: the hub must call the real routes above; every Quick Setup
  input keeps an example placeholder; the one-click action is present.
- `test_phone_first.py`: Next uses `setTab(needsSetup || !launched ? 'setup' : 'home')`; the
  first-run tour must not be auto-mounted over Quick Setup.
- `test_pwa_install.py`: the tour is not auto-mounted; the component keeps its Next/Back/done
  contract for a deliberate mount.
- `test_studio_shell.py`: the celebration still hangs off `onDone`, now including the
  `setNeedsSetup(false)`/`setLaunched(true)` state updates.

## Proof

Method-aware guard, red on a wrong verb and green after it is removed:

```
$ printf "export const probe = () => api('/owner/onboarding', 'PUT');\n" > web/portal/src/__mutation_probe.tsx
$ pytest -q tests/test_portal_calls_real_endpoints.py
FAILED ... test_every_portal_api_call_exists_in_the_api_with_that_method
1 failed, 1 passed
$ rm web/portal/src/__mutation_probe.tsx
$ pytest -q tests/test_portal_calls_real_endpoints.py
2 passed
```

Type-check and production build:

```
$ cd web/portal && npx tsc -b        # exit 0
$ npm run build                      # ✓ built in 471ms, assets/index-DR6dqf6o.js
```

The six affected test files: **69 passed**. Full suite after the fixes: **2057 passed, 19
skipped, 0 failed** (before: 8 failed / 2049 passed).

Deployed build `DR6dqf6o` (`deploy-studio.sh` exit 0, `/studio` 200). The live lazy chunk
`https://trendibizz.com/studio/assets/OnboardingHub-DpG20xDJ.js` now contains
`/owner/onboarding/brand-suggestion`, `/owner/onboarding/profile`, `/owner/media/brand` and
`/owner/knowledge/import-website`, and no `/owner/onboarding/scan` or `/owner/knowledge/crawl`.
