# Salesforce native connector (2026-12-05)

Cause: Salesforce was "bridge only". Fourth connector in Jo's order (HubSpot, Pipedrive, Zoho, Salesforce, Jobber).

Change: `api/app/crm_salesforce.py` on the shared `crm_sync`/`crm_detect`; `integrations.py` (provider `salesforce`, OAuth at login.salesforce.com with `api refresh_token`, `instance_url` from the token reply stored encrypted as the API host, account name from `SELECT Name FROM Organization`), `SALESFORCE_CLIENT_ID/SECRET` settings, matrix + docs. The stored instance host is checked against `https://*.salesforce.com|force.com` before every call (it comes from a token reply, so it is an SSRF surface). SOQL string values are escaped; mapping names are identifier-checked (shared `PROP_RE`) before use in SOQL.

Proof: `api/tests/test_crm_salesforce.py` (13 tests, stateful FAKE Salesforce with a small SOQL reader, 204 on PATCH): disabled without credentials, host allowlist (http, lookalike, metadata IP refused), token call + encrypted instance url, refresh keeps refresh token, bad instance url blocks every call and is recorded, every event kind once and replay-safe, SOQL quote escaping + existing contact found, empty chat skipped, custom-field mapping (injection-shaped name rejected), pull create / no-echo / last-write-wins, failure recorded, concurrency, loop guard with a newer CRM clock. Mutations caught (each failed a test, then reverted): no lock, no lead idempotency, no push hash guard, no host check, no SOQL escape, no 204 handling, no opportunity contact role, instance_url dropped.

NOT proven: any live Salesforce call; details UNVERIFIED in `docs/CRM_COMPATIBILITY.md`. Live check needs Jo's Salesforce connected app (callback `<PUBLIC_BASE_URL>/integrations/salesforce/callback`), only when a customer asks.
