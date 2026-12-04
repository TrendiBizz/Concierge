# 2026-12-04 — Setup "Configuring…" looked frozen

## Cause

Auto-configure reads the customer's site and then imports its pages — up to ~40 s for the scan
and ~55 s for the import. While that ran, the button's only change was its label, from
"Auto-configure my Concierge →" to "Configuring…". No movement, no clock, no phase text, so the
page read as frozen.

It was worse than it looked: one shared `busy` boolean drove three buttons, so during a scan the
Save button also said "Saving…" and the widget button said "Checking…", none of which was true.

## Fix

`web/portal/src/OnboardingHub.tsx`

- `busy` is now the action that is running (`'configure' | 'save' | 'verify' | null`), so only
  the button that was pressed shows a busy label; the others are just disabled.
- the configure button renders a rotating ring plus an elapsed-seconds counter
  (`Configuring… 12s`), so the page visibly keeps working through a long scan;
- Save and Verify carry the same ring for their own states;
- the status line says the wait is expected: "this can take up to a minute. Keep this tab open."

`web/portal/src/shell.css`

- `.c-spinner` / `@keyframes c-spin` draw the ring. Under `prefers-reduced-motion: reduce` the
  global rule stops all animation, so the ring is drawn brighter instead of rotating: a visible
  busy marker without motion.

## Proof

New regression test
`api/tests/test_onboarding_hub_20261124.py::test_auto_configure_shows_a_spinner_and_a_live_counter_while_it_runs`
asserts three spinner elements (one per busy button), the per-action checks, the elapsed counter,
the keyframes and the reduce-motion rule.

Mutation check — all three spinner classes renamed, the test goes red; restored, it goes green:

```
mutated: 1 failed in 0.50s
restored: 4 passed in 0.80s
```

Type-check and build:

```
$ cd web/portal && npx tsc -b      # exit 0
$ npm run build                    # ✓ built in 506ms
```

Deployed with `scripts/vps/deploy-studio.sh`: build `DNU-871g`, `/studio` 200. The live chunk
`https://trendibizz.com/studio/assets/OnboardingHub-k6C9_4pj.js` contains `c-spinner` three
times, with `Configuring…`, `Saving…` and `Checking…`. Full suite: **2058 passed, 19 skipped**.
