# Pipedrive native connector (2026-12-05)

Cause: Pipedrive was "bridge only". Second connector in Jo's order.

Change: `api/app/crm_pipedrive.py` on the shared `crm_sync`/`crm_detect`; `integrations.py` (provider, OAuth with Basic client auth, `api_domain` kept with tokens, account name from `/v1/users/me`), `PIPEDRIVE_CLIENT_ID/SECRET` settings, matrix + docs. Defect found by the new test and fixed for both HubSpot and Pipedrive: `customer.created` and `customer.enquiry` ran concurrently and created the same person twice in the CRM; `crm_sync.contact_lock` now serialises the contact step per tenant.

Proof: `api/tests/test_crm_pipedrive.py` (8 tests, stateful FAKE Pipedrive): disabled without credentials, Basic-auth token call + encrypted storage, every event kind once and replay-safe, empty chat skipped, mapping override, pull create / no-echo / last-write-wins, failure recorded, concurrency, loop guard with a newer CRM clock. Mutations caught: no lock, no lead idempotency, no loop guard (the guard was first masked by the last-write-wins check in the pull test, so a direct test was added). Full suite green.

NOT proven: any live Pipedrive call; endpoint/field details listed UNVERIFIED in `docs/CRM_COMPATIBILITY.md`. Live check needs Jo's Pipedrive Developer Hub app (callback `<PUBLIC_BASE_URL>/integrations/pipedrive/callback`).
