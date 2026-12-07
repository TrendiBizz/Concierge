# 2026-12-07 — Agent ops in onboarding and Studio

## What changed

- **First-run tour**: new step "Let AI do one job" explaining bounded AI runs and timezone routines,
  with an **Open AI runs** button. The intro no longer says "four things" as the tour grew.
- **Onboarding checklist** (`/owner/onboarding/explore`): two real-use items, `agentruns` and
  `routines`. They mark done only when a row exists in `agent_runs` / `routines`, not on a click.
  Both point at the real Studio tabs and have help articles, so the existing onboarding/menu/help
  drift test covers them.
- **Help articles** for AI runs and Routines, including the limits: no sends, quote checking proves
  what the page says, undo is for AI-created to-dos.
- **Interval UI**: the routine form now asks for the working-window start and end instead of showing
  an unused time field.
- **Message trimming**: a long agent run keeps its recent turns without orphaning an assistant tool
  call from its tool result, which would make the next model request invalid.

## Proof

```
api$ TEST_DATABASE_URL=… pytest -q tests/test_agent_runtime.py tests/test_onboarding_explore.py tests/test_help_coverage.py
14 passed
api$ TEST_DATABASE_URL=… pytest -q
2237 passed, 19 skipped
```

Studio: `tsc -b` + `vite build` pass. Onboarding test asserts every offered item points at a real
Studio tab with a help article.
