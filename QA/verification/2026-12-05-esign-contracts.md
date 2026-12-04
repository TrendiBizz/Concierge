# E-sign contracts (GHL gap 2), 2026-12-05

**Gap:** only quote acceptance existed. GHL has standalone documents/contracts sent for signature.

**Built:** `api/app/contracts.py` (+ `contracts` table in schema.sql, in RLS list), portal tab Contracts (`web/portal/src/Contracts.tsx`).
- Owner: create/edit draft, send (email via outbox only, deduped), void, list. Editing is draft-only; sent text is locked.
- Signer: public `/contract/{token}` (unguessable token, noindex). Drafts are not public. Sign = typed full name + tick box.
- Audit kept: signed time, typed name, IP, user agent, SHA-256 of title+text. Signing re-checks the hash, so a body edited after sending cannot be signed (409).
- Idempotent: a second sign changes nothing; signed contracts cannot be voided; voided ones cannot be signed. Owner gets an alert on signing.
- Placeholders {business}, {signer_name}, {date} filled at creation.

**Proof:** `api/tests/test_contracts.py` (2 tests, real Postgres): lifecycle, lock after send, no-tick/short-name rejected, audit fields stored, idempotent, tenant isolation, viewer role blocked, tamper and void block signing. Mutation check: disabling the hash check made `test_tamper_and_void_block_signing` fail; restored.

**Not done / limits:** typed-name signature only (no drawn signature, no PDF export, no multi-signer, no reminders, no witness). The page says it is not for documents the law needs on paper or witnessed; this is a tool, not legal advice. No real emails sent in tests (outbox rows only).
