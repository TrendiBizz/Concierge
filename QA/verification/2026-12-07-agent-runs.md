# 2026-12-07 — Durable agent runs with role profiles

## Why

Concierge could ask a question or run an event workflow, but it had no bounded AI worker that could
survive a restart. Long work either died with the request or had to be re-run from the beginning.

## What changed

- `agent_runs` + `agent_steps`: tenant-scoped runs, a checkpoint after every model turn, time/round
  budgets, result/error, cancel and steer. Both tables added to the RLS tenant list.
- Three Markdown role profiles in `api/app/agent_profiles/`: general, researcher, quote_chaser.
  A profile declares its tools, minutes and rounds. Unknown tools or a bad name are rejected.
- Allowlisted tools only: business context, list open to-dos, create one to-do, fetch a public HTTPS
  page, record a finding with a checked quote. No send, charge, delete or shell.
- Owner API under `/owner/agent-runs`; Studio tab **AI runs** with start, status, steps, stop.
- On app start the worker resumes queued/running rows from their checkpoint.

## Proof

```
api$ TEST_DATABASE_URL=… pytest -q tests/test_agent_runtime.py
8 passed
```

Covers: profile parsing, tenant isolation (other business gets 404), viewer role cannot start,
tool call creates exactly one to-do and records a step, a fabricated quote is rejected while a real
one is recorded, cancel changes a live run to cancelled, and a run with a saved checkpoint resumes
from the prior conversation instead of starting over.

Studio: `tsc -b && vite build` passes; new lazy page builds.

## Not covered

- No web search provider. The researcher fetches pages the model chooses by URL; it does not discover
  URLs itself.
- A run lives in the API process. A restart resumes it; two API replicas are not coordinated.
