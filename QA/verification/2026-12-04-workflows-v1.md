# Workflow builder v1 (GHL gap item 6), 2026-12-04
- Gap: no way to define "when X, do Y" follow-ups.
- Change: `workflows` table; `/owner/workflows` (list/create/on-off/delete); `workflows.run` hooked into `on_lead_created` and `on_appointment_status(completed)`; portal Workflows tab. Triggers: lead_created, appointment_completed. Condition: lead score label. Steps (max 5, 10 workflows/business): sms, email, task, owner_alert, each with a delay up to 30 days.
- Safety: customer sms/email only with consent_contact and only through the outbox (STOP, suppression, sms_enabled still apply); each step deduped per (workflow, person, step) so replays never double-send; a failing workflow never blocks the lead/booking; runs only on new events, not past leads.
- Proof: api/tests/test_workflows.py (validation, consent gate, replay dedupe, placeholders, score condition, on/off, tenant isolation, viewer 403). Mutation: dropping the email consent check fails it.
- Not done (v1 limits): branching/if-else, waiting for a reply, other triggers (invoice overdue, quote accepted, form submitted, tag added), editing a workflow (delete + recreate), visual canvas, marketing-consent sends.
