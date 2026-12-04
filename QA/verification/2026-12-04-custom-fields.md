# Custom fields on contacts (GHL gap item 9), 2026-12-04

**Existing first:** none (grep custom_field: nothing). Contacts are `customer_cases`.
**Built:** table `custom_field_defs` (text, number, date, select, checkbox; max 30), `customer_cases.custom` jsonb; `api/app/custom_fields.py`
(`/owner/custom-fields` CRUD, `/owner/contacts/{case_key}/custom` GET/PUT); contact list returns `custom` and filters with `cf_key` + `cf_value`
(value normalised by type, so `5.0` matches 5, `false` matches unchecked). Delete of a field clears it from all contacts.
Portal: field manager + filter on Contacts, details editor in the contact card.
**Proof:** `api/tests/test_custom_fields.py` (type validation, undefined field 422, filter, delete cleanup, tenant isolation, viewer 403).
Mutation: select-choice check disabled -> test failed (`assert 200 == 422`), restored.
**Limits:** equality filter only (no ranges); saved lists do not yet remember the custom filter; no import column mapping; no custom fields on forms yet.
