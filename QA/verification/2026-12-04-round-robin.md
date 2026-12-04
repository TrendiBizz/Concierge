# Round-robin lead assignment (GHL gap item 10), 2026-12-04

**Existing first:** `leads.assigned_to` / `customer_cases.assigned_to` + manual and bulk assign existed; no automatic rotation.
**Built:** `tenants.lead_round_robin` (default off), `tenants.round_robin_last`, `tenant_users.in_rotation`; `api/app/round_robin.py`
(`GET/PUT /owner/round-robin`, `PUT /owner/round-robin/members/{id}`, owner only); `automation.on_lead_created` calls `assign`
(failure is logged, never blocks the lead). Picks next active, in-rotation editor/owner after the last one (row-locked, so concurrent leads do not double up);
sets the lead and its contact if unassigned. Portal tab "Lead rotation".
**Proof:** `api/tests/test_round_robin.py`: off by default, order o,e1,e2,o,e1, viewer and inactive skipped, never overrides, opted-out skipped, nobody eligible leaves lead unassigned, isolation, editor cannot toggle (403).
Mutation: dropping the `active` check failed the test; restored.
**Limits:** no weighting, working-hours or skill-based routing; applies to new leads only (not calendars/appointments).
