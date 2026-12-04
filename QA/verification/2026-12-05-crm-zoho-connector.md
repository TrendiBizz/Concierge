# Zoho CRM native connector (2026-12-05)

Cause: Zoho CRM was "bridge only". Third connector in Jo's order (HubSpot, Pipedrive, Zoho, Salesforce, Jobber).

Change: `api/app/crm_zoho.py` on the shared `crm_sync`/`crm_detect`; `integrations.py` (provider `zoho`, OAuth with `access_type=offline&prompt=consent`, per-data-centre accounts server taken from the callback's `accounts-server` and checked against a fixed allowlist, stored with the tokens and reused for refresh, `Zoho-oauthtoken` header, account name from `/crm/v6/org`), `ZOHO_CLIENT_ID/SECRET` settings, matrix + docs. Shared fix: `crm_sync.PROP_RE` was lowercase-only, which would have rejected every real Zoho/Salesforce field name (`Last_Name`, `Foo__c`); now mixed case.

Proof: `api/tests/test_crm_zoho.py` (13 tests, stateful FAKE Zoho incl. 204-for-empty): disabled without credentials, offline-consent authorize URL, accounts-host allowlist, token call to the right data centre and encrypted storage, refresh uses stored data centre and keeps the refresh token, every event kind once and replay-safe, existing Zoho contact found not duplicated, empty chat skipped, mixed-case mapping override (and bad name rejected), pull create / no-echo / last-write-wins, empty 204 pull and failure recorded, concurrency, loop guard with a newer CRM clock. Mutations caught (each made a test fail, then reverted): no contact lock, no lead idempotency, no push hash guard, lowercase-only regex, no 204 handling, no accounts-host allowlist.

NOT proven: any live Zoho call; endpoint/field details are UNVERIFIED in `docs/CRM_COMPATIBILITY.md`. Live check needs Jo's Zoho API Console server-based app (redirect `<PUBLIC_BASE_URL>/integrations/zoho/callback`), only when a customer asks.
