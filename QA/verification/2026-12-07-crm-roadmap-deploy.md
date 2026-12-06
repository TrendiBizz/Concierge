# CRM roadmap: full suite, merge, Studio deploy (2026-12-07)

Branch `t3/complete-crm-roadmap` @ `ef8e68d` → `main` @ `8367c01`.

## Full suite

`scripts/dev/test-db.sh` then the documented pytest command, 2240 collected:

```
2221 passed, 19 skipped, 1 warning in 179.17s (0:02:59)
```

No test hung. The previous run stopped at ~93% because its Postgres cluster was in `/tmp`
and the midnight temp cleanup removed `PG_VERSION` and `postmaster.pid` while the suite was
running (found in `~/work-staging/pgdata-concierge-test/log.txt`; the project default
`PGTEST_DIR` is under `~/work-staging`, not `/tmp`). A fresh cluster completed the run.
This is a session-setup trap, not a product or test defect; the default path is already
durable.

## Merge and deploy

- Merge commit `8367c01` on `main` (no conflicts; three unrelated local SEO/video commits
  were rebased in first).
- `scripts/vps/deploy-studio.sh`: build `Cfm20A0m`, `/studio` 200.
- API app unchanged in this commit, so no API deploy; `verify-deploy.sh` before and after
  reported `api/app: matches (189 files)`, `website/site: matches (84 files)`,
  `OK: repo and box agree`.
- `scripts/seo-gate.sh`: `PASS=22 FAIL=0 WARN=0`, `GATE RESULT: PASS`.

## Live checks

- `https://trendibizz.com/studio` 200, title `Trendi — Concierge`, new bundle
  `assets/index-Cfm20A0m.js` (matches the build stamp).
- In a real browser session (existing demo sign-in), clicked Home, Contacts, Bookings, Jobs,
  Pipeline, Quotes, Agency, Starter packs; opened the sidebar's `More` groups and the Home
  `Customise` panel. No page error text, no blank screens.
- `https://trendibizz.com/portal/test-slug` and `/quote/test` now return the API's JSON 404
  (`application/json`), proving Caddy forwards `/portal/*` and `/quote/*` to FastAPI rather
  than the static site. A valid slug still needs a live customer to prove the 200 page; the
  route and API tests were already green.

## Not verified

Same caveats as the per-item notes: no live Xero/QuickBooks calls (fakes only); voice
parallel lookup not built; agency custom domains stored only; embed JS not driven in a
browser; authenticated flows in this check used the demo tenant, not a paying customer.
