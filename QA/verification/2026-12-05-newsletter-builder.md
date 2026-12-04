# Newsletter builder + per-campaign stats (GHL gap 7), 2026-12-05

**Gap:** the campaign engine (consent-gated, capped, unsubscribe) existed but was admin-token only, plain text, with only sent/failed counts. No owner builder, no click/open stats.

**Built:** `api/app/newsletter.py` (owner API under `/owner/newsletters`), `campaigns.blocks` column, outbox hook (`outbox._deliver` sends the block-built HTML for campaign mail), portal tab Newsletters, help article.
- Blocks only (heading, paragraph, button, image, divider): never raw HTML. Everything escaped; button/image URLs must be https; only `{first}`/`{business}` placeholders.
- Goes through the existing campaign engine, so all its safety stays: marketing consent only, opt-outs never mailed, unsubscribe link + header, recipient cap, cooldown, spread sending, preview-then-confirm count, `campaigns_enabled` switch (off until the operator turns it on; the page tells the owner).
- Stats per newsletter: sent/waiting/failed, unique people who clicked + click rate, per-link clicks (needs `TRACKED_LINKS_BASE`; the page says when off), and provider "opens" labelled a rough signal. No tracking pixel (see engagement.py rationale).
- Owner can build/preview as editor; only owner role can send/cancel.

**Bug found by the test:** upper-casing heading text in the plain-text version turned `{first}` into `{FIRST}` and crashed sending; fixed (no case change).

**Proof:** `api/tests/test_newsletter.py`: unsafe blocks rejected, consent filter (2 of 3 leads), audience count must match, editor cannot send, HTML escaped + personalised + tracked buttons + unsubscribe, click recorded once, stats numbers, tenant isolation, plain campaigns untouched. Mutation check: removing HTML escaping and tenant scoping made the test fail; restored.

**Not done:** no test-send-to-myself, no scheduling for later, no template library, no A/B, no segments beyond status/score/age, no SMS newsletters (the old admin campaign path still does text). Weekly newsletters would hit the 30-day campaign cooldown (a safety setting, `campaign_cooldown_days`); not changed without Jo's yes.
