# CRM compatibility (audited 2026-12-05, HubSpot connector built 2026-12-05)

What really exists, not what we would like to say. "native" = our own connector exists AND was tested. Say what the test was.

| CRM | Level | Out of Concierge | Into Concierge | Tested against |
|---|---|---|---|---|
| HubSpot | **native, two-way** | contacts, enquiries + chats (notes), calls, bookings (meetings), accepted quotes (closed-won deals), to-dos (tasks); idempotent via `integration_links` | contacts changed in HubSpot polled every 5 min, last write wins, loop guard; CSV import; write API | **a fake HubSpot only. No live portal used.** Needs our HubSpot public-app id/secret (`HUBSPOT_CLIENT_ID/SECRET`); disabled without them |
| Pipedrive | **native, two-way** | contacts (company as organisation), enquiries as leads (+ note), chats as notes, calls / bookings / to-dos as activities, accepted quotes as won deals; idempotent via `integration_links` | persons changed in Pipedrive polled every 5 min (API v2 `updated_since`), last write wins, loop guard; CSV import; write API | **a fake Pipedrive only. No live account used.** Needs our Pipedrive OAuth app (`PIPEDRIVE_CLIENT_ID/SECRET`); disabled without them |
| Xero | native connector | new customers -> Xero contacts; accepted quotes -> draft invoices (needs our Xero app credentials) | CSV import, write API | fake |
| ServiceM8 | native connector | enquiries -> ServiceM8 clients + Quote jobs (customer's own API key) | CSV import, write API | fake |
| Microsoft 365 Calendar | native connector | bookings written to the calendar | busy times read back | fake |
| Zoho CRM | **native, two-way** | contacts (company as account), form enquiries as leads, chats as notes, calls, bookings (events), to-dos (tasks), accepted quotes as closed-won deals; idempotent via `integration_links` | contacts changed in Zoho polled every 5 min (`If-Modified-Since`), last write wins, loop guard; CSV import; write API | **a fake Zoho only. No live account used.** Needs our Zoho API Console app (`ZOHO_CLIENT_ID/SECRET`); disabled without them |
| Salesforce, Jobber | **bridge only** (connectors being built one at a time, in that order: Salesforce, Jobber) | signed webhook (10 event types) into the CRM's webhook trigger, or via Zapier/Make | write API (`POST /api/v1/contacts`, key scope `write`), CSV import of their own export | n/a |
| any other CRM | bridge only | same signed webhook | same | n/a |

## HubSpot connector (what it does and does not)
- Connect: `POST /owner/integrations/hubspot/connect` returns the HubSpot authorize URL (scopes `crm.objects.contacts.read/write`, `crm.objects.deals.write`); tokens are encrypted (crypto_vault) and never returned or logged. 409 until our app credentials exist.
- Push: a record is created once and linked (`integration_links` kinds contact, note, call, meeting, deal, task). Reschedule/cancel/no-show PATCH the same meeting. A contact edited in Concierge is PATCHed once, then a field hash stops re-sends.
- Pull: `crm_sync.run_forever` every 5 minutes (also `POST /owner/integrations/hubspot/sync-now`). Polling, not HubSpot webhooks. Cursor on `hs_lastmodifieddate`; a CRM edit older than our copy is ignored (last write wins); a record whose fields hash matches what we last synced is skipped (so our own push never echoes back).
- Field mapping: `GET/PUT /owner/integrations/hubspot/mapping` (our fields email, phone, company, first_name, last_name -> HubSpot property names). Default is HubSpot's standard names. API only; no Studio screen yet.
- Auto-detect (shared by all connectors): `GET /owner/integrations/crm-detect` ranks guesses from connected integrations, CRM ids we already hold, scripts/forms on their website (SSRF-safe fetch) and DNS records of their email/site domain (DNS-over-HTTPS); `POST /owner/integrations/crm-detect/confirm` records the owner's choice as a hint only. It never connects or sends anything.

## Pipedrive connector
Same shape as HubSpot (shared `crm_sync`, `crm_detect`). Token call uses HTTP Basic client auth; the account's `api_domain` is stored encrypted with the tokens. Field mapping covers email, phone, first/last name (point them at custom-field keys); company is always an organisation. A per-tenant lock stops `customer.created` + `customer.enquiry` racing into two people (found by the Pipedrive test; applies to HubSpot too).
UNVERIFIED against a live account (from Pipedrive docs): v2 endpoints and field names (`persons`, `activities`, `deals`, `notes`, `organizations/search`), v1 `/leads`, `updated_since` ordering, activity `duration` format `HH:MM`, and whether a lead accepts a note via `lead_id`.

## Zoho CRM connector
Same shape as HubSpot/Pipedrive (shared `crm_sync`, `crm_detect`). OAuth sends `access_type=offline&prompt=consent`; the callback's `accounts-server` (data centre) is accepted only if it is one of Zoho's six accounts hosts, stored with the tokens, and used for refresh (Zoho does not re-issue the refresh token). API calls go to the `api_domain` Zoho returns, header `Zoho-oauthtoken`. Field mapping uses Zoho API names (`First_Name`, `Last_Name`, `Email`, `Phone`, `Account_Name`; point them at custom API names such as `Mobile_Number`); the mapping name check now allows mixed case. Last name is required by Zoho, so a one-word name goes in `Last_Name`.
Honest limits: a Zoho Lead is a standalone record, not linked to the Contact, so a form enquiry creates the Contact and a Lead; `appointment.completed` sets nothing (Events have no done flag); cancel/no-show write the word into the event description; deals carry no currency (org default).
UNVERIFIED against a live account (from Zoho docs): v6 endpoints and field names (`Contacts`, `Leads`, `Notes` with `Parent_Id`, `Calls` with `Call_Duration` as `m:ss`, `Events`, `Tasks`, `Deals` with stage `Closed Won`), `criteria=(Field:equals:value)` escaping, `If-Modified-Since` being inclusive with `sort_by=Modified_Time`, 204 for empty results, and the scopes `ZohoCRM.modules.ALL,ZohoCRM.org.READ`.

## Not built / not verified
- Not run against a live HubSpot portal. UNVERIFIED (from HubSpot docs, not from a live call): association type ids (note 202, call 194, meeting 200, task 204, deal 3), the scopes needed for engagement objects, `dealstage: closedwon` on the default pipeline (a custom pipeline will fail and show in `last_error`), and the 409 "Existing ID" message format.
- HubSpot, Pipedrive and Zoho pull cover contacts only (not deals/companies/engagements); no HubSpot/Zoho webhooks; custom properties beyond the five mapped fields are ignored.
- Owner free-text notes are not a Concierge object; only enquiry/chat messages become notes. Chats become a note on the first identified message, not one per turn.
- Salesforce, Jobber native connectors; Studio screens for mapping/detect/connect; Tradify and Fergus.
- Phase 2 ("use my CRM as the source of truth") is not designed or built; Jo decides after all five connectors.
