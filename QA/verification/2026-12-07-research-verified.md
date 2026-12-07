# 2026-12-07 — Verified research runs

## Why

A research answer is only useful if the owner can check it. A model asked to "research" will happily
invent a quote or a source, and a plain prompt cannot stop that.

## What changed

- The `researcher` profile can search with `search_web` (DuckDuckGo's no-JS page, no key or paid API),
  then fetches public HTTPS pages and records findings as `claim + source_url + exact quote`.
- `record_finding` checks the quote against the fetched page text (whitespace/case normalised). A quote
  that is not on the page is rejected and never stored.
- A rejected finding cannot silently become a source. At the end the runner appends
  **Verified sources (quote checked by Concierge)** with the unique URLs and quotes.
- If a research run records nothing, the result says it is unverified. If the report cites none of the
  recorded URLs, the runner prefixes that warning.
- `/owner/agent-runs/{id}` returns `findings`; Studio shows them under **Details**.
- Checkpoints are now decoded on read, so findings and conversation survive a restart.

## Proof

```
api$ TEST_DATABASE_URL=… pytest -q tests/test_agent_runtime.py
7 passed
```

Two research cases:
1. fabricated quote (`"No permit is needed"` against a page that says the opposite) → not stored,
   result carries the unverified warning;
2. real quote → stored as verified, source list appended, API returns the finding.

Studio: `tsc -b` + `vite build` pass.

## Not covered

- Search is DuckDuckGo's no-JS results page, not a contracted search API. It can rate-limit or change
  markup; the tool then returns a clear failure and the model can still use URLs it was given.
- The runner checks quotes, not the truth of the claim. It proves "the page says this", not "this is
  correct".
