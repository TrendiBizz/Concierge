# 2026-12-06 Industry starter packs (snapshots, structure only)

## Missing
New businesses started empty; no way to preload a trade's setup (GHL "snapshots").

## Fix
`api/app/starter_packs.py`: packs for plumber, electrician, builder, cleaner, dentist (dentist added to workflow templates). Each preloads: names for the five pipeline stages (`tenants.stage_labels`, shown on the Pipeline board), two follow-up workflows (lead thanks, review ask), three saved replies, an enquiry form (with consent field), three price-list items, two contact custom fields, review replies in `draft` mode.
- `GET /owner/starter-packs`, `POST /owner/starter-packs/{id}/apply` (owner role).
- Additive and idempotent: existing workflows / replies / form / skus / fields are skipped and reported; stage names are never overwritten once set; review mode only moves off `manual`. Price-list items are created INACTIVE at price 0 so placeholder prices cannot reach a customer. No contacts added, nothing queued to send.
- Studio: "Starter packs" tab (Sales group) and the same card on the Setup page (onboarding).

## Proof
`api/tests/test_starter_packs.py`: all five packs validate with the same form/workflow rules as hand-made ones; apply adds the expected counts; the owner's own reply text and product price are untouched; zero contacts added and zero outbox rows; second apply adds 0; a second pack does not overwrite stage names; other tenant unaffected; editor role 403; stage labels reach `/owner/crm/pipeline`.
Mutation: letting a pack overwrite an existing saved reply fails the test (confirmed, restored). Studio builds.

## NOT verified
Browser click path. Pack content (wording, example prices left at 0) is generic, written without a trade expert or a real customer's review. NZ spelling not audited. The pipeline stays five fixed stages (names changeable, not count).
