# Pukeko removed from demo/promo-facing text, 2026-12-04
- Rule (Jo): Pukeko is a separate business; never in demo, video or promotion.
- Found: portal Company/website placeholders (Companies.tsx, owner.html) showed "Pukeko Construction"/pukekoconstruction.co.nz to every customer; SEO plan listed a Pukeko case study.
- Fix: generic placeholders; case study struck from docs/SEO_GROWTH_ENGINE.md; guard `api/tests/test_no_pukeko_in_promo.py` (demo_data, api/static, web/portal/src, website). Mutation: restoring the placeholder fails it.
- Checked: live homepage + sitemap have 0 mentions; no Pukeko in demo_data.py or outputs/video-assets.
- Left (internal, not promo): tests, ops scripts, real tenant slug, and scripts/seo/backlinks outreach to Pukeko (asks them for a link; not shown in any promo).
