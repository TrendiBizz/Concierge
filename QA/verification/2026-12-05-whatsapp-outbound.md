# WhatsApp business-initiated templates (GHL gap 8a), 2026-12-05

**Gap:** WhatsApp inbound and in-window replies existed (`meta_inbound.py`). A business could not start a conversation, so no outbound follow-ups or workflow steps.

**Built:** `api/app/whatsapp_outbound.py`, tables `whatsapp_outbound` (+ `leads.consent_whatsapp/_basis/_at`), RLS list, portal tab WhatsApp, help article, workflow action `whatsapp` (text = `template|var|var`), STOP handling in the Meta webhook.
- Opt-in is its own consent with the basis and time recorded; `consent_contact` is not enough. Template messages only (Meta-approved, validated name/language, variables cleaned: no empties/newlines).
- Gates at queue time AND send time: opt-in, valid number, not in `opt_outs`, max 3 per number per 7 days, only 08:00-21:00 local, Meta messaging enabled + a connected WhatsApp channel (else the message waits queued, nothing fails).
- A WhatsApp reply of STOP/UNSUBSCRIBE/CANCEL/END/QUIT withdraws consent, adds the opt-out, cancels queued sends (through the real signed webhook).
- Sent through the owner's own connected WABA token. Meta bills conversations to the owner's account; nothing here purchases anything.

**Proof:** `api/tests/test_whatsapp_outbound.py` (4 tests, real Postgres, fake Graph API, no message sent to Meta): every gate, 3/week cap, STOP, Meta payload shape (template components), consent withdrawn after queueing is skipped, outside-hours waits, replay sends once, Meta rejection recorded with Meta's reason, workflow gates, tenant isolation, viewer blocked, and the signed webhook STOP end-to-end. Mutation checks: removing the consent gates and the webhook STOP hook made tests fail; restored. Existing `test_n7_meta_inbound.py` passes.

**Not done:** creating/submitting templates to Meta (owner does that in WhatsApp Manager), media/button templates, delivery/read receipts, bulk WhatsApp campaigns. Never exercised against real Meta (no real messages sent).
