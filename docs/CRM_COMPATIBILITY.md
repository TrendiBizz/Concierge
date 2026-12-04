# CRM compatibility (audited and built 2026-12-05)

What really exists, not what we would like to say.

| CRM | Level | Out of Concierge | Into Concierge |
|---|---|---|---|
| Xero | **native connector** | new customers -> Xero contacts; accepted quotes -> draft invoices (needs our Xero app credentials) | CSV import, write API |
| ServiceM8 | **native connector** | enquiries -> ServiceM8 clients + Quote jobs (customer's own API key) | CSV import, write API |
| Microsoft 365 Calendar | native connector | bookings written to the calendar | busy times read back |
| HubSpot, Salesforce, Pipedrive, Zoho, Jobber | **bridge only** | signed webhook (10 event types) into the CRM's webhook trigger, or via Zapier/Make | write API (`POST /api/v1/contacts`, key scope `write`), CSV import of their own export |
| any other CRM | bridge only | same signed webhook | same |

Built today: per-CRM CSV column recognition on import (HubSpot, Salesforce, Pipedrive, Zoho, Xero, Jobber, ServiceM8, Google/Outlook-style), per-CRM CSV export (`GET /owner/export/contacts?format=csv&crm=hubspot|salesforce|pipedrive|zoho|xero|jobber|servicem8`), write API with idempotent upsert and CRM id links (`integration_links`), honest matrix at `GET /owner/integrations/crm-compatibility`.

NOT built: native OAuth connectors for HubSpot/Salesforce/Pipedrive/Zoho/Jobber; automatic two-way sync (CRM-side edits reach us only if the CRM or Zapier/Make pushes them to the write API); a field-mapping screen (custom fields ignored); Tradify and Fergus (named in an old comment, never built). Building a native connector needs each vendor's developer app and review, which is Jo's call (time, not money).
