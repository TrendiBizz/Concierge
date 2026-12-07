# 2026-12-07 — stale site checks after the 301 redirect change

## Cause

Commit `534bfe20` deliberately changed three legacy comparison URLs from 410 Gone to 301 to their
replacement pages, to keep link equity. The test still asserted 410, so the full suite had one stale
failure unrelated to the agent work. The generated search index was also behind the current pages.

## Fix

- `api/tests/test_site_redirects.py` now asserts the intended 301 target for
  `trendi-vs-smith-ai`, `trendi-vs-goodcall` and `trendi-vs-upfirst` (with and without slash/.html).
  This is not a weakened test: it still checks the exact target and that no old page file exists.
- Regenerated `website/ui/search-index.json` with `scripts/seo/build_search_index.py`.

## Proof

```
api$ pytest -q tests/test_site_redirects.py tests/test_site_trendi_ui.py::test_search_index_is_fresh_and_only_lists_sitemap_pages
7 passed
$ python3 scripts/seo/build_search_index.py --check
search-index.json up to date
```
