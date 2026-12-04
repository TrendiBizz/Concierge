# Do our capture claims hold? (2026-12-04)
**Method:** real DB, real code paths (`chat.run_turn`, `enquiries.capture`, `voicemail_fallback._process`, `phone_relay.register_inbound`), fake model, then read every table back.
**FACT (measured):** chat: every message and every bot reply is saved; a basic question with no contact details still becomes a lead and an owner alert with the full dialogue; a named/numbered visitor gets a CRM contact and an inbound timeline entry; extraction from the words works when the model calls no tool. SMS/email/form/voicemail/phone all go through `enquiries.capture` (one lead, one alert, timeline, follow-up task).
**Gaps found and fixed:**
1. "Call me tomorrow after 3" lived only inside the message text; the follow-up was the generic task due next 9am. Now `leads.callback_requested/callback_when/contact_preference` + a "Call back X (tomorrow after 3)" owner task due in 1 h; "text me"/"email me" -> "Text X"/"Email X" tasks.
2. Complaints were not flagged. Now `leads.category` (question/quote/booking/complaint/callback/other); a complaint creates a task due in 30 min and an owner notice. Detection by words on EVERY channel (`app/intent.py`; "storm damage" and "refund policy" are not complaints) and by the chat model's `capture_lead` arguments (new `category`, `contact_preference`, `callback_requested`, `callback_when`).
3. The bot's replies were not on the contact timeline (customer side only). Chat/SMS replies are now recorded as outbound events.
Enquiries screen shows complaint / call back / prefers badges.
**Safety:** capture sends nothing to a customer (test asserts the outbox holds only owner alerts); repeats never double tasks.
**Proof:** `api/tests/test_capture_matrix.py` (mutation: removing `intent.apply` failed it).
**NOT verified / limits:** the real model's behaviour (it may not fill the new tool fields; the word detector is the safety net); English-only wording; an anonymous chat is a lead without a person record until they give a number or email; real inbound email (Cloudflare worker) and the real SMS gateway were not exercised, only their shared `capture` step.
