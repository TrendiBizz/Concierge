# Voicemail drops (GHL gap 3), 2026-12-05

**Gap:** GHL can leave a pre-recorded voicemail. We had no way to.

**Decision (needs Jo before it dials anything):** a drop is a phone call to a person, so consent and telemarketing law apply. Built it OFF: `VOICEMAIL_DROPS_ENABLED=false` by default, so drops only queue; no call is placed and no Twilio spend happens until Jo flips it. Legal wording is a question for Jo/lawyer (see handoff: voicemail wording question).

**Built:** `api/app/voicemail_drops.py`, tables `voicemail_recordings` / `voicemail_drops` (in RLS list), portal tab, help article, workflow action `voicemail_drop` (text = recording name).
- Gates when queueing AND again at dial time: owner authorised the `telephone` channel; lead has `consent_contact`; valid number; not in `opt_outs`; max one drop per number per 7 days; scheduled inside 09:00-19:00 local (next allowed window); dialling also skipped outside that window.
- Dialling only if enabled + Twilio creds + public https + the tenant has a designated number. Uses Twilio answering-machine detection: `/api/v1/phone/twilio/vmdrop/{id}` (signature-checked) plays the message only for `machine_end_*`; a human gets a hangup and nothing is played.
- Spoken scripts get the business name and an opt-out line added automatically; uploaded audio (https mp3/wav) needs the owner to confirm it already says both.

**Proof:** `api/tests/test_voicemail_drops.py` (4 tests, real Postgres, fake dialler, no real calls): each gate, queue-only when disabled, consent withdrawn after queueing is skipped, outside-hours stays queued, replay places once, human gets no message, bad signature 403, workflow action uses same gates, tenant isolation, viewer blocked. Mutation check: removing the dial-time re-check and letting humans hear the message made 2 tests fail; restored.

**Not done:** real placing was never exercised against Twilio (no spend, no real calls). No Do-Not-Call register lookup, no per-country rules beyond the gates above, no delivery-failure retry, no recording upload (https link or spoken script only).
