# Call tracking (GHL gap item 8), 2026-12-04

**Existing first:** `phone_numbers` (tenant can own many numbers), `phone_calls.to_number`, Twilio inbound `phone_relay.register_inbound`. No source attribution existed.
**Built:** `phone_numbers.source_label`; `api/app/call_tracking.py` (`GET /owner/call-tracking?days=`, `PUT /owner/call-tracking/{number}` editor+, 404 for any number not already owned);
`register_inbound` stamps the created lead's `utm` with `call_number` + `call_source`. Report = calls (phone_calls) and enquiries (leads.utm) per number.
Portal tab "Call tracking".
**NOT built (needs Jo's yes, costs money):** buying/provisioning extra numbers, dynamic number pool swapping on the website. Attribution works on any numbers the tenant already owns.
**Proof:** `api/tests/test_call_tracking.py` runs `register_inbound` (no Twilio, no real call), checks stamp, counts, isolation, unknown number 404, viewer 403.
Mutation: removing the utm stamp made the test fail; restored.
**Limit:** the Asterisk/own-PBX phone path is not stamped; Twilio path only.
