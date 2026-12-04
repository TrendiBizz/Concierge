# SEO video suggestions vs trendibizz.com (2026-12-05)
Audit of every `website/*.html` page (49) against the video's list. No defect found, no site change, no deploy.
- Titles 20-60 chars, meta descriptions 70-160 (only `concierge-welcome.html` is shorter: it is `noindex`).
- One H1 per page, no skipped heading levels.
- Schema on every indexable page (FAQPage where an FAQ exists, DefinedTermSet on glossary, VideoObject on help, BreadcrumbList).
- AI crawlers allowed in `robots.txt` (policy 2026-11-23); `llms.txt` present.
- Direct 12-70 word answer paragraph right after the H1 on every page.
- All images have alt text; only above-the-fold logo is not lazy-loaded.
- `site_seo.py check`: OK, 60 pages.
- Lighthouse (live): home 98/100/100/100, /ai-office and /pricing 100 on performance, accessibility, best practices, SEO; LCP 0.9-1.4 s.
Skipped on purpose: DataForSEO (paid; needs Jo's yes), competitor analysis (needs that data).
