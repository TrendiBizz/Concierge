# A2P 10DLC registration helper (GHL gap 4), 2026-12-05

**Gap:** US carriers block unregistered business texting; GHL walks owners through brand + campaign registration. We had nothing.

**Built:** `api/app/a2p_registration.py`, table `a2p_registrations` (RLS list), portal tab "US text registration", help article.
- Collects brand + campaign answers (prefilled from the business), deterministic "fill the wording" suggestion (no model call).
- 15-point checklist of the usual carrier rejections: EIN format, https site, full address, contact details, description length, 2+ real sample messages that name the business and include opt-out, opt-in explanation + https opt-in page, privacy/terms links, prohibited content (cannabis, gambling, loans, adult...), link shorteners.
- Packet endpoint only when every check passes. Lifecycle draft -> ready -> submitted -> approved; rejection returns to editable with the carrier's reason kept. Locked while submitted/approved. Owner role only. Tells non-US businesses it is not needed yet.

**No submission, no spend:** we never call a provider. The owner pastes the packet into their provider and reports back.

**Proof:** `api/tests/test_a2p_registration.py` (2 tests, real Postgres): each check fails when its field is broken, sole proprietor needs no EIN, packet blocked until ready, full lifecycle incl. reject-then-resubmit, locking, tenant isolation, editor blocked. Mutation check: removing the lock and the opt-out check made both tests fail; restored.

**Not done:** no provider API submission (needs Jo's yes: it spends money and uses real identity data), no EIN verification against IRS, no toll-free verification flow.
