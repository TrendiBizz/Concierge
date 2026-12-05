# 2026-12-05 Studio screens: CRM connect, field mapping, auto-detect

Cause: all five CRM connectors were API-only; an owner could not connect, map fields, sync or auto-detect from Studio.
Fix: `web/portal/src/CrmConnect.tsx`, rendered at the top of Integrations & API (Settings). Per CRM card: Connect (hidden when the
server has no app credentials, with the reason shown), Sync now, Field mapping (not for Jobber: fixed fields), Disconnect.
"Find my CRM" runs crm-detect and "It is X" posts crm-detect/confirm. "What each CRM really does" shows crm-compatibility
including the not-built list (no overclaims). The five CRMs no longer appear twice (removed from the generic list).
Proof: `node QA/verification/studio_crm_screens_browser.cjs` (real local API + Postgres, Vite Studio, Chrome clicks): 22 PASS.
Covers real nav to Settings > Integrations & API, mapping PUT then server state, sync click, detect, confirm, matrix, disconnect,
Connect redirect to HubSpot authorize (intercepted; no vendor contacted). Mutation check: showing Connect when disabled fails
"Pipedrive (no credentials) has NO connect button".
Not covered: a connected Jobber card (source only), live vendor OAuth, the OAuth return banner (`?integration=` opens the tab, no result message shown).
