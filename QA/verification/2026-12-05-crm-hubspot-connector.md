# HubSpot native connector + shared CRM detector (2026-12-05)

Cause: HubSpot was "bridge only" (Zapier/webhook). Jo ordered native connectors one at a time, HubSpot first.

Change: `api/app/crm_sync.py` (shared mapping, loop guard, last-write-wins pull, poll worker), `crm_hubspot.py` (OAuth public app, push of contacts/enquiries/chats/calls/bookings/quotes/tasks, pull), `crm_detect.py` (shared auto-detect), wiring in `integrations.py`/`main.py`, `tasks.create` now emits `task.created` to connected CRMs only (not to webhooks), `tenant_integrations.settings` column, `HUBSPOT_CLIENT_ID/SECRET` settings, `CRM_SUPPORT` + `docs/CRM_COMPATIBILITY.md` updated.

Proof: `api/tests/test_crm_hubspot.py`, 11 tests against a stateful FAKE HubSpot (disabled-without-credentials, authorize URL, encrypted tokens never in API output, every event once and replay-safe, empty chat skipped, 409 reuse, mapping default/override/validation, pull create + no-echo, last-write-wins both ways, pull failure recorded, detect ranking + confirm hint-only). Mutation check: removing the hash guard, the last-write-wins check, or the call idempotency link each makes a test fail; restored, all pass.

NOT proven: any live HubSpot call. Association ids, scopes, `closedwon` stage and 409 message format come from docs and are listed UNVERIFIED in `docs/CRM_COMPATIBILITY.md`. Live check needs Jo to register a HubSpot developer app (redirect URI `<PUBLIC_BASE_URL>/integrations/hubspot/callback`) and supply client id/secret.
