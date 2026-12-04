# Workflows v2 (GHL gap 1), 2026-12-05

**Gap:** v1 had 2 triggers (lead_created, appointment_completed) and 4 actions. GHL has dozens plus an AI assistant.

**Built (api/app/workflows.py):**
- Triggers added: appointment_booked, appointment_cancelled, appointment_no_show, missed_call, quote_accepted, tag_added (8 total). Hooks: `automation.on_appointment_booked/on_appointment_status`, `missed_calls.evaluate_call`, `quotations` accept path, `tier2.add_contact_tag`.
- Action added: `add_tag` (immediate; never fires tag_added, so no loops). Condition added: `tag` for tag_added.
- AI assistant: `POST /owner/workflows/draft` (llm.py) turns a description into a validated workflow draft. Never saves, never sends; bad model output returns 502.
- Schema: dropped the two-value trigger CHECK (app validates). Portal: trigger buttons, tag field, "Draft it for me".
- Safety unchanged: consent-gated, outbox-only, deduped per (workflow, subject, step), failures never block the triggering event.

**Ordering bug avoided:** the cancel/no-show path calls `outbox.cancel_for_appointment` first; running workflows before it would cancel the workflow's own SMS. Workflows run after the cancel.

**Proof:** `api/tests/test_workflows_v2.py` (5 tests) plus the existing workflow tests pass on a real Postgres. Mutation check: moving the workflow run before the outbox cancel makes `test_cancel_trigger_through_real_status_path` fail; restored.

**Not done / limits:** no if/else branching, no wait-for-reply, no webhook action, no visual canvas (form builder only). Max 5 actions and 10 workflows unchanged. No real SMS or calls (tests use the outbox only).
