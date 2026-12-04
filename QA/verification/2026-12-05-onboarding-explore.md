# Onboarding shows every new feature and add-on (GHL item 9), 2026-12-05

**Gap:** onboarding (Quick Setup + Help centre launch checklist) covered only core setup. The features built in this GHL gap work were invisible to a new business.

**Built:** `api/app/onboarding_explore.py` (`GET /owner/onboarding/explore`), `web/portal/src/ExploreMore.tsx`, shown in the Help centre and on the Quick Setup screen as "More you can switch on: N of M used" with a Try it / Open button per feature. Covers: workflows, review replies, newsletters, contracts, WhatsApp, voicemail drops, US text registration (only shown to US businesses), gift cards, repeating invoices, forms, add-ons (plus which add-ons are switched on).
- "Used" comes from real data (a workflow exists, a contract was made, WhatsApp is connected), not from clicks, matching the launch checklist's rule. Optional: it never counts against launch.
- Every new feature also has a Help centre article and a Studio menu entry (added with each feature).

**Proof:** `api/tests/test_onboarding_explore.py`: every new-feature tab is offered in onboarding, points at a real menu screen and has a help article (so a future feature cannot ship unlisted); done flags follow real use; US-only item hidden for NZ and shown for US; other businesses' use does not count. Mutation check: dropping Gift cards from the list and the US gate made both tests fail; restored.

**Not done:** the 7-stage Quick Setup wizard itself is unchanged (new features are a panel, not new stages); no email nudge to businesses that have not tried a feature.
