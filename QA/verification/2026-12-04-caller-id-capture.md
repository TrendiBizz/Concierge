# Caller ID capture on every call path (2026-12-04)

Ask (Jo): most phones have caller ID, so at minimum capture it, on every path, withheld IDs included.

## Cause (gaps found by the matrix)
- Twilio sends stand-in numbers for withheld callers that look real: `+266696687` (anonymous), `+7378742833`, `+2562533`, `+8656696`, `+86282452253525`. `phone_relay` only checked `+digits`, so a withheld caller got an invented number on the lead and the contact. Voicemail did the same (`266696687` became `+266696687`).
- The PBX bridge stored the carrier's raw form (`0215551234`) in `phone_calls.from_number`; the call row and the lead disagreed, and a placeholder digit string passed its own check.
- Three paths, three readers.

## Fix
- New `api/app/caller_id.py`: one `clean(raw, country_code)`; E.164 when real, plain digits when the country is unknown, `""` for anonymous/private/unknown/restricted/empty/stand-in/repeated-digit numbers.
- Used by `phone_relay.register_inbound` (call row and lead), `asterisk_bridge.caller_number` (+ `register` passes the business's country code), `voicemail_fallback._process`.
- A withheld call is still logged as an enquiry with a follow-up to-do and an owner alert; no contact is created for it, so strangers never share one.

## Proof
`api/tests/test_caller_id_matrix.py` (real Postgres, no real calls/SMS): Twilio, PBX bridge (real `prepare()`, faked AMI) and voicemail spool, each with national and international forms, a repeat caller landing on the same contact, a caller who never speaks (lead + task + owner alert from caller ID alone), and 15 withheld forms. Mutation-checked three ways (placeholders off, PBX reader reverted, repeated-digit guard off): each made the test fail.

## Not verified
Real carrier traffic: what a given NZ carrier sends for withheld calls is assumed from Twilio's documented list and Asterisk's usual `anonymous`/`unknown`. A new stand-in value would need adding to `PLACEHOLDER_DIGITS`.
