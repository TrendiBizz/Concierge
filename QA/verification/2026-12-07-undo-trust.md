# 2026-12-07 — Undo log and explicit AI outcomes

## Why

An AI that can add a to-do needs a way back. Concierge had strong approval policy for customer-facing
actions, but no generic record of the reversible changes an AI made, and no one-click undo.

## What changed

- `undo_log`: tenant, actor, label, kind, JSON payload, created/undone timestamps. Added to RLS.
- Explicit kinds only: `delete_task` for an AI-created to-do, `restore_job` for job field/status edits,
  and `restore_lead` for enquiry status/value/notes edits.
- Undo re-checks the target before deleting: the task must still exist and still have the same title.
  If the owner edited it, undo refuses with 409 rather than deleting newer work. A second undo also 409s.
- Agent steps already record the tool name and its explicit result (`CREATED`, `REJECTED`, `FAILED`,
  `FETCHED`, `RECORDED`), so the UI shows what was attempted and what happened.
- Owner API `/owner/undo` and a **Recent AI changes** panel with an Undo button on the AI runs page.

## Proof

```
api$ TEST_DATABASE_URL=… pytest -q tests/test_undo.py tests/test_agent_runtime.py tests/test_routines.py
13 passed
```

Covers: agent-created to-do gets an undo entry, undo deletes it and marks the entry undone, second undo
409; an owner-edited to-do is refused with 409 and survives; another tenant gets 404. Routine-created
to-dos also record an undo entry. A job moved to in-progress is restored to scheduled; an enquiry moved
to won is restored to new.

Studio: `tsc -b` + `vite build` pass.

## Not covered

- Undo covers AI-created to-dos, job fields/status and enquiry fields/status. Photos, sends, invoices
  and other side effects are not reversed; restore the record, then handle the side effect yourself.
- The log is not a general audit trail; `casetimeline` and existing event tables remain the audit source.
