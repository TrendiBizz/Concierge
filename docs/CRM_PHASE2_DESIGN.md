# CRM Phase 2: "use my CRM as the source of truth" (DESIGN ONLY, not built; needs Jo's yes)

Status: draft 2026-12-05. Nothing here exists in code. Builds on the five native connectors (HubSpot, Pipedrive, Zoho, Salesforce, Jobber), all tested against fakes only (see `CRM_COMPATIBILITY.md`).

## 1. What Jo asked for
A customer who opts in: on every call, chat and quote, Concierge reads the CRM contact first and treats it as primary. Our copy is a cache refreshed on each pull. A CRM edit wins (no last-write-wins). We create a CRM contact only when none exists.

## 2. Today vs Phase 2
| | Today (Phase 1) | Phase 2 (opted-in tenant) |
|---|---|---|
| Who wins on conflict | newest modified time (`apply_remote_contact`) | CRM, always, for the five mapped fields |
| Read on call/chat/quote | our `customer_cases` row only | CRM lookup first, our row is the fallback |
| Pull | contacts changed since cursor, every 5 min | same, plus on-demand read-through (below) |
| Create | we push every new contact | we search CRM first; create only if no match |
| Our edits to mapped fields | pushed to CRM | not pushed; CRM value kept, edit refused or stored as a pending suggestion (decision A) |

## 3. Per-tenant opt-in
- `tenant_integrations.settings.source_of_truth = true` for that provider. Default false; existing tenants unchanged.
- One provider per tenant can be primary (decision B: if two CRMs are connected, owner picks one; others stay Phase 1).
- Owner endpoint `PUT /owner/integrations/{provider}/source-of-truth` (owner role, connected only, 409 otherwise). Studio toggle with plain warning text. Turn-off returns to last-write-wins; no data deleted.
- Not offered for Jobber at first (thin connector: no calls/deals, fuzzy search). Decision C.

## 4. Read path
New adapter method `get_contact(tenant_id, *, email="", phone="", external_id="")` returning the same normalised dict as `list_changed`.
1. Event arrives (inbound call, chat identified, quote request). Resolve identity as today (`casetimeline.case_for_event` by case key, email, phone).
2. If tenant is opted in: if `external_id` link exists, fetch by id; else search by email, then phone.
3. Apply result through one new function `crm_sync.apply_authoritative(tenant, provider, rec)`: overwrites mapped fields in the cache, writes the hash link, returns the record the call/chat uses.
4. Time budget: 800 ms for voice calls, 2 s for chat/quote. Over budget, error, 401/403/429/5xx, or token refresh failure: use the cache, never block, never fail the call. Log one `crm_read_fallback` event with the reason; surface the last one as `last_error` in Studio.
5. Circuit breaker per tenant+provider: after 3 failures in 60 s skip live reads for 5 min (cache only), then retry.
6. A short in-memory TTL (60 s) per contact avoids repeat lookups inside one conversation.
- Voice latency is the main risk: a live CRM call during an inbound ring adds a network hop. Mitigation: look up once at call start in parallel with greeting playback, use result from turn 2 on. Decision D: confirm that is acceptable.

## 5. Conflict rules (CRM wins)
- Mapped fields (email, phone, company, first_name, last_name): CRM value replaces ours on every successful read or pull. No modified-time comparison.
- Fields the CRM does not hold (call transcripts, our case timeline, tags, consent flags, DNC/opt-out): ours stay ours and are never overwritten. Opt-out is the exception to "CRM wins": if either side says do-not-contact we honour it (legal, spam act).
- CRM contact deleted or merged: pull sees 404/redirect on a linked id. Mark the link `orphaned`, keep our case, stop pushing, show a Studio notice; do not auto-delete. Merge: follow the vendor's merged-into id where the API gives it (HubSpot, Salesforce do).
- Two CRM matches (email matches one record, phone another): pick the email match; log ambiguity; never merge in the CRM.
- No CRM match: create one (only then), link it, store the hash. Race guard: existing `contact_lock`.

## 6. Loop guard and hash: what breaks
- `fields_hash` and the "hash" link remain, but meaning changes: hash = fields last read from CRM. Pull skips a record when hash unchanged (unchanged semantics).
- `apply_remote_contact` last-write-wins branch (`mod_ms < our updated_at -> skipped`) must be bypassed for opted-in tenants, or CRM edits made before our last local touch are lost. This is the one behaviour change to existing code; guarded by the flag and covered by a test that fails if the guard is removed.
- Push path: for opted-in tenants `push` stops sending mapped-field updates. Events (calls, notes, bookings, deals) still push; those are append-only and unaffected.
- Echo risk drops (we no longer write contact fields) but a missed hash write after `apply_authoritative` would cause one harmless re-apply; idempotent.
- Cursor: unchanged.

## 7. Fields
Exactly the five mapped fields. Custom properties, owner, lifecycle stage, tags remain out of scope (as Phase 1). Mapping screen from job 2 is the control point.

## 8. Per-vendor cost and limits (UNVERIFIED, from vendor docs, no live call made)
| CRM | Read-through call | Limit that matters |
|---|---|---|
| HubSpot | search API `POST /crm/v3/objects/contacts/search` | search 5 req/s per token; daily cap per app tier |
| Pipedrive | `persons/search` | token-based daily budget per company; 429 on burst |
| Zoho | `Contacts/search?criteria=` | API credits per day by edition; search is credit-priced |
| Salesforce | SOQL query | org daily API request cap by edition; a read-per-call design can burn it on busy tenants |
| Jobber | GraphQL `clients(searchTerm)` | query cost throttle; fuzzy search |
Mitigation: 60 s TTL, one read per conversation, circuit breaker, link by id after the first match. Estimate: busy tenant 500 conversations/day = about 500 reads/day. UNKNOWN: whether that fits each customer's plan; check at pilot.
No money cost to us (customer's own CRM quota). No payment features involved.

## 9. Rollout
1. Build behind the flag, default off, no tenant opted in.
2. Fakes-only tests (below), mutation check, QA note.
3. Deploy dark. `verify-deploy.sh` exit 0.
4. Pilot: one real customer with their own developer-app credentials and a sandbox/test contact first (needs Jo: no live vendor has been tested yet). Cannot start before Phase 1 live check.
5. Per-vendor enablement one at a time: HubSpot first (largest, best docs), then Pipedrive, Zoho, Salesforce. Jobber later or never.
6. Kill switch: global setting `CRM_SOT_ENABLED=false` forces every tenant back to cache-only reads and Phase 1 conflict rules without a deploy.

## 10. Tests (all with vendor APIs faked)
- Opt-in off: behaviour identical to today (regression suite stays green).
- Opt-in on: CRM edit older than our copy still wins (the case that fails today).
- CRM down / slow (> budget) / 429 / token expired: call proceeds with cache, fallback logged, breaker opens and closes.
- No CRM match: one create, no duplicate under concurrent `customer.created` + enquiry (lock).
- Do-not-contact set on our side survives a CRM overwrite.
- Deleted/merged CRM record: link orphaned, case kept.
- Ambiguous match: email wins, no CRM write.
- Mutation check: remove the flag guard on the last-write-wins branch, test must fail.
- Real click path for the Studio toggle (browser test, same as job 2).

## 11. Risks
1. Voice latency or a CRM outage degrading calls: mitigated by budget, cache fallback, breaker. Residual: first call after cache is cold may greet without CRM data.
2. Staff edit CRM contact wrongly (typo in phone): Concierge then cannot recognise a returning caller by the old number. Mitigation: keep prior phone/email as alias on our case (decision E).
3. API quota burn on large tenants (section 8).
4. Surprise: owner expects "our edits sync" but they are now refused. Mitigation: clear Studio text; edits to mapped fields in Studio show "managed by <CRM>".
5. Everything is UNVERIFIED against live vendors; Phase 2 multiplies exposure to that gap because a wrong live behaviour now affects calls, not just background sync.
6. Privacy: more CRM personal data read live. Same OAuth scopes as Phase 1 (read already granted); no new data stored beyond the five fields.

## 12. Decisions for Jo
- A. Our edit to a mapped field when opted in: refuse (recommended) or keep as pending suggestion?
- B. One primary CRM per tenant (recommended).
- C. Exclude Jobber from Phase 2 (recommended).
- D. Voice: start CRM lookup in parallel with the greeting, use from turn 2 (recommended), or wait for it (slower, more reliable)?
- E. Keep old phone/email as aliases when CRM changes them (recommended).
- F. Build only after one live Phase 1 vendor check exists (recommended) or build now against fakes?

## 13. Effort (rough, INFERENCE unverified)
Core (`get_contact` per adapter x4, `apply_authoritative`, breaker, flag, endpoint, tests, QA note): about one long session. Studio toggle: part of job 2's screens.
