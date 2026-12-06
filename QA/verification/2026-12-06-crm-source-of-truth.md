# 2026-12-06 CRM as source of truth (Phase 2)

## Missing
Design only (`docs/CRM_PHASE2_DESIGN.md`). On conflict our copy won when newer; no live read on call/chat/quote.

## Fix
- `crm_sync.py`: per-tenant opt-in (`settings.source_of_truth`), `PUT/GET /owner/integrations/{provider}/source-of-truth` (owner, connected only, 409 otherwise, one primary CRM per tenant, Jobber 404), kill switch `CRM_SOT_ENABLED=false`.
- `read_through`: 0.8 s budget for voice sources, 2 s otherwise, 60 s TTL, per-tenant breaker (3 fails/60 s -> cache-only 5 min), any error -> cache + `crm_read_fallback` in `last_error`.
- `casetimeline.reconcile` now wraps `_reconcile_core` and refreshes opted-in tenants from the CRM (all callers: voice, chat/enquiry, booking/quote).
- CRM wins on the 5 mapped fields (`write_authoritative`); old phone/email stay as aliases (`customer_addresses`); empty CRM values never blank ours; a number owned by another customer is never stolen. Pull path skips the last-write-wins compare for opted-in tenants.
- Push of mapped-field updates stops for opted-in tenants (HubSpot, Pipedrive, Zoho, Salesforce); events still push.
- Deleted CRM record: link kind `orphan`, case kept. Merged: lookup by email/phone relinks to the survivor.
- `get_contact` added to HubSpot, Pipedrive, Zoho, Salesforce adapters.
- Studio: "Use <CRM> as my source of truth" button + explanatory text (`CrmConnect.tsx`).

## Proof
`api/tests/test_crm_phase2.py` (10 tests, all pass): opt-in off = old behaviour and zero live reads; older CRM edit wins when on; TTL; 429/500/401 and slow (3 s vs budget) fall back, breaker opens and closes; our DNC (suppression) survives; deleted -> orphan, merged -> relinked; email wins ambiguity and no CRM write; mapped-field push stops; toggle rules and kill switch; other three adapters normalise and report gone.
Mutation: forcing the opt-in branch off in `apply_remote_contact` fails `test_opt_in_crm_edit_older_than_ours_still_wins...` (confirmed, then restored).
Studio builds (`pnpm run build`).

## NOT verified
- No live vendor call (no free dev account credentials on this box). Fakes only; Pipedrive/Zoho/Salesforce `get_contact` faked at the vendor-call layer.
- Voice "lookup in parallel with greeting" (decision D) NOT built: we wait up to 0.8 s then use cache.
- Ambiguity is resolved (email first) but not separately logged.
- Browser click path for the Studio toggle not run (no connected CRM sandbox in a browser here).
