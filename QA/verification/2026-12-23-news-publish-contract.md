# News publishing broke two site contracts (2026-12-23)

**Symptom:** "Concierge isolated verification" last passed on main on 16 December and failed on later runs. Three tests failed on 21 December.

**Cause:** `tools/hermes/youtube-security-digest/blog.py` hardcoded `inLanguage: en-NZ` and did not add new pages to `tools/a2ui/pages.json`. `site_seo.py check`, the gate that runs before publishing, tested neither rule. Separately, #113 added an "AI office in New Zealand" link to `/ai-office-cost`, against the 5 December rule that Trendi is never region-bound.

**Fix:** The generator writes `en` and registers the page. The gate now checks both rules. Six news pages, the inventory and the link were corrected.

**Proof:** Full API suite 2265 passed, 19 skipped. SEO gate OK on 93 pages. Link audit found no problems. With one old news page restored, the gate failed on `en-NZ` as intended.

**Not done here:** no deploy. The live copy of the generator in `~/jo-jobs/youtube-security-digest` needs `install.sh` after merge.
