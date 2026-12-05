# Search methodology: keeping Trendi visible in search

Jo, 2026-12-05: "a critical piece of our strategy". This is the operating method. It builds on `SEO_GROWTH_ENGINE.md` (measure/links) and `GROWTH_LOOP.md` (page rules). It does not duplicate the Hermes `seo-engine` jobs; it tells them what to optimise for.

## 0. Honest limits (read first)
- **Top results cannot be guaranteed.** Google, Bing and AI answer engines decide. This method raises odds and makes progress measurable.
- **Baseline (28 days to 2026-12-05):** ~3 clicks, ~700 impressions, average position ~62. Top 10 for 0 of ~52 tracked terms. The site is young and has little authority.
- **We have no domain-authority data.** Do not claim a term is "easy" from guessing; only the SERP evidence below counts.
- **Head terms stay HARD** ("ai receptionist", "seo agency") until we earn links and brand mentions. Do not spend builds there.
- **The real bottleneck was execution**: briefs were written and never shipped. The `ship-seo` skill is the fix.

## 1. Principle: winnability first
Pick terms where the live top 10 is beatable by a focused page: forums and Q&A (Reddit, Quora, StackExchange) in the top 10, or at most one big brand in the top 5. Win there, accumulate links and brand mentions, then move up.

## 2. The loop (weekly)
1. **Universe.** `~/OpenBot/Shared/trendi-seo/terms.csv` (680 rows), GSC queries (service account in opportunities.py, or open-seo MCP), fresh-questions threads.
2. **Score and classify.** `scripts/seo/search_agent/opportunities.py` (Serper probe, default 30 credits/run, refuses under 300 balance). Output `outputs/growth/opportunities-<date>.{md,json}`.
3. **Act by class.**

| Class | Meaning | Action |
|---|---|---|
| WIN_NOW | page exists, not top 10 | sharpen: term in title, H1, lead; FAQ; links |
| MISMATCH | query lands on the wrong page | redirect or link intent to the right page, sharpen it |
| LIFT | page 4+ with impressions | substantive rewrite: answer, data, example; earn links |
| BUILD | no page, beatable SERP | new page only if >=3 threads or >=20 impressions; else improve |
| COMMUNITY | open thread that ranks for our term | draft a disclosed reply as Trendi, one verified link or none; Jo posts |
| HARD | big brands own the SERP | do not build; revisit after authority grows |

4. **Ship** with `ship-seo`: max 3 changes a week, each through `page_gate.py`, `site_seo.py check`, regional test, then Jo's deploy yes, IndexNow ping, row in `changes.csv`.
5. **Verify.** Re-probe the term; GSC monthly. Weeks 4-8 read impressions/position; no movement at week 8: rewrite; week 12: merge or remove.
6. **Authority** (slow lever, runs in parallel):
   - Community answers on threads that already rank (ranking-threads.json). Drafts only; Jo posts.
   - Free tools worth linking to (robots AI checker, indexing-time) and original data we can truly show.
   - AI-answer citation (GEO): answer-first pages, FAQ schema, crawler access (`/tools/robots-ai-check` is ours), llms.txt optional.
   - Bing: confirm indexed count vs the 58 sitemap URLs in Bing Webmaster.

## 2b. Tools (all in scripts/seo/search_agent/)
- `opportunities.py` score and classify. `ship.py --since <ref> [--deploy --yes]` gate, deploy on Jo's yes, verify, ping, log. `measure.py` weekly scorecard (`outputs/growth/scorecard.csv`) and per-page verdicts. Baseline 2026-12-05: 805 impressions, 0 clicks, avg position 61.1, 0 queries in top 20, 12 in top 50.

## 3. Cadence and owners
| When | What | Who |
|---|---|---|
| Daily 07:30 NZ | site health, GSC/Bing | Hermes `seo-daily-monitor` |
| Mon 06:45 / 07:00 | SERP ranks / audit | Hermes `serp-rank`, `seo-audit` |
| Mon 08:00 | weekly cycle: runs opportunities.py (step 4b), writes up to 2 briefs, lists ranking threads | Hermes `seo-weekly-cycle` (drafts only) |
| 08:00 / 20:00 | fresh-questions drafts | Chief job |
| On "ship SEO" | implement, gate, show diff, ask deploy | Claude `ship-seo` |
| Monthly | GSC pull, stop-loss review | Claude session |

## 4. KPIs (one line a week)
Pages shipped, pages improved, terms in top 10 / top 20 / top 50, GSC impressions, clicks, average position, replies drafted and posted, referring domains. Leading indicators first: shipped count and top-50 count move before clicks do.

## 5. What needs Jo
- Production deploy yes, every time (including the pending regional-binding commit d129573).
- Posting replies (we draft only).
- Any spend: Serper free credits only; no API billing.
- Approving new BUILD pages that touch positioning, and never any claim about integrations not on the site (no Dentrix).

## 6. Rules that never bend
Never region-bound. No invented customers, results, prices or integrations. Pukeko never promoted. Do not run `make_page.py`. Never weaken a gate to pass.
