# 2026-11-30 — session-start handoff restored; startup gate made trustworthy

**Scope:** repo tooling and docs, no product code. Parent repo
`/Users/jo/work-staging/concierge-integration` (branch `main`) and the nested pentest
repo `outputs/pentest-research-engine` (branch `bughunter-integration`).

## Defect 1 — the canonical handoff did not exist

**Cause.** `AGENTS.md` tells every session to keep `HANDOFF.md` small and
`scripts/dev/startup-budget.sh` budgeted it, but the file was absent from the repo root.
The nested pentest handoff pointed at it as the parent rollup, so both docs described a
file that was not there. Continuity lived only in per-session `SESSION_HANDOFF_*.md`
files, 15 of them untracked.

**Fix.** Wrote `HANDOFF.md` as the canonical rolling handoff with the three contract
sections (project/repo, the full outstanding list carried forward — DNS/GEO blocker,
Bing absence, small-business page, browser-voice parity, text/email parity, parity proof
run, hero/mobile items, stale docs, untracked handoffs, and the pentest-engine pointers —
and one concrete next action at 4,604 bytes, inside the 8,000 budget).

**Proof.** `bash scripts/dev/test-startup-budget.sh` → `PASS HANDOFF.md: every repo path
resolves`.

## Defect 2 — a missing startup file was skipped, not failed

**Cause.** `startup-budget.sh` used `[ -e "$1" ] || return 0`, so an absent file was
indistinguishable from a file within budget. That is why Defect 1 went unnoticed: the
check printed `ok` for a handoff that did not exist.

**Fix.** Added a `require` pass that fails, by name, when `AGENTS.md`, `HANDOFF.md` or
`docs/AGENT_WORKING_ORDER.md` is missing. `check()` still skips missing optional files.

**Proof (red then green).** `scripts/dev/test-startup-budget.sh` builds a throwaway repo
mirror and asserts: healthy tree exits 0; with `HANDOFF.md` removed the script exits 1
and prints `MISSING HANDOFF.md`; an over-budget file still exits 1.

Mutation check: commenting out `require HANDOFF.md` turns the second case red
(`FAIL missing HANDOFF.md still exits 0 (regression: file is optional)`); restoring it
returns `RESULT: PASS`.

## Defect 3 — the startup gate was already red, so it protected nothing

**Cause.** At `HEAD` (`d77ec4b`) the budget script exited **1** on two machine-written
files: `outputs/SESSION_HANDOFF_LATEST.md` 5,006 > 4,500 and
`outputs/.session_notes.md` 3,673 > 2,500. A gate that is red in a healthy checkout is
read as noise; nobody looked at its output, which is what let Defects 1 and 2 sit.

**Fix.**
- `outputs/.session_notes.md` was a near-duplicate of `SESSION_HANDOFF_2026-11-28a.md`
  (diff: one trailing line). Archived the full file to
  `docs/archive/session-notes-2026-11-28a.md` and replaced it with a 219-byte live note,
  per the "archive history, do not raise the budget" rule.
- `outputs/SESSION_HANDOFF_LATEST.md` is machine-written and cannot be archived by hand;
  its budget was below what the writer produces. Set it to 6,000 (catalogue: 5,006) and
  commented that the cap catches runaway growth rather than prompting an archive.

**Proof.** `bash scripts/dev/startup-budget.sh` now prints five `ok` lines and exits 0.
The regression test's fourth case runs the real repo and fails if it ever goes red
again, so "red and ignored" is itself now a test failure.

## Defect 4 — docs said 43 tools, the catalogue had 44

**Cause.** `docs/OFFENSIVE.md` said `GET /api/offensive/tools` returns 43 tools.
`offensive.rs` has 44 `ToolSpec` entries: GhostStrats was added and the sentence was not
updated. An operator reading the docs undercounted the menu.

**Fix.** Corrected the sentence to 44 and added `scripts/check-doc-drift.sh`, which
counts `ToolSpec` entries in the Rust source and compares them with the number in the doc.

**Proof.** Before the doc fix the check exited 1 (`catalogue has 44 tools, ... says 43`).
After it: `PASS catalogue and docs agree: 44 tools`. Mutation check: setting the sentence
back to 43 exits 1 again; restoring it passes.

The same check now also proves the test menu is complete: `docs/TEST_MENU.md` was written
as the plain-English menu of every test the app can run (12 scan stages, all 44 catalogue
tools, the WSTG case families, the AI/LLM tests, the reporting tests, and an explicit
out-of-scope list). `check-doc-drift.sh` fails if any catalogue tool has no row in the
menu. Mutation check: deleting the Caido row produces
`FAIL ... does not mention: Caido`; restoring it passes.

Committed in the nested repo as `d8b5247a` (docs + drift check) and `e7f719b9` (test
menu + menu-coverage check) on `bughunter-integration`, and pushed to
`origin/bughunter-integration` (`c258d9dd` at the tip). `cargo test --workspace` is green
(27 + suite passes) and the parent `verify-deploy.sh` reports `OK: repo and box agree`
against `main @ 7596ca8`.

## Defect 5 — a handoff pointed at a path that did not exist

**Cause.** The nested handoff named
`/Users/jo/work-staging/concierge-integration/HANDOFF.md` as the parent rollup. It did not
exist (Defect 1), so an agent following it hit a dead end.

**Fix.** Created the parent file (Defect 1) and extended the nested handoff to say the
file is required and which checks enforce it.

**Proof.** `scripts/dev/test-startup-budget.sh` extracts every absolute repo path from
`HANDOFF.md` and the nested handoff and fails if any does not resolve. Mutation check:
rewriting the reference to `NOPE-HANDOFF.md` produces
`FAIL ... dangling repo path(s)` naming the path; restoring it passes.

## What a future session should know

- Run `bash scripts/dev/startup-budget.sh` and
  `bash scripts/dev/test-startup-budget.sh` at session start; both must be green.
- A red startup gate is a defect, not a warning. Fix it or remove the file from the gate.
- Do not raise a human-doc budget to fit history; archive to `docs/archive/`.
- Machine-written files get a ceiling that matches the writer, not an archiving prompt.
