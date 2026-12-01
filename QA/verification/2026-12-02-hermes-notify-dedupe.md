# 2026-12-02 — Hermes iMessage duplicate "job finished" notifications

## Cause

Two defects compounded:

1. **Wrong trigger.** `~/.hermes/profiles/chief/scripts/report-notifier.sh` (Hermes cron job
   `7ae67a6ef346`, every 10 min) treated *any* report file newer than a stamp as a finished
   job. It matched `latest.md` as well as the dated report, and did not require a terminal
   `Status:` line, so a copy or a half-written report could fire it. One job writes both
   `YYYY-MM-DD-*.md` and `latest.md`; a tick boundary between the two writes produces a
   second push for the same job. It also always titled the push `Hermes · job finished`,
   even when it was a heartbeat for a quiet run.
2. **No idempotency.** `~/.local/bin/hermes-notify` sent on every invocation. When a send
   succeeded but the script's stamp did not advance, or two schedulers/callers fired, the
   identical title+body was delivered again. There was no content hash, no run key, no lock.

`chief/cron/output/7ae67a6ef346/` shows 9 pushes in the 12 ticks around 2026-12-02 06:30–
08:20, several with the same 2-file batch — matching the "two or three times per job" report.

## Fix

Repo source (installed to the live paths):

- `tools/hermes/hermes-notify` → `~/.local/bin/hermes-notify`
  - idempotency key = explicit `--key` or SHA-256 of title+body;
  - delivered keys are stamped in `~/.hermes/state/notify-dedupe/`, default window 6 h;
  - `mkdir` lock serialises concurrent senders;
  - `--dry-run` prints the decision and touches nothing; `--key`/`--window` for run-scoped
    dedupe.
- `tools/hermes/report-notifier.sh` → `~/.hermes/profiles/chief/scripts/report-notifier.sh`
  and `~/.hermes/scripts/report-notifier.sh`
  - only dated final reports (`YYYY-MM-DD-*.md`) are eligible; `latest.md` is never a trigger;
  - a report must contain a terminal `Status:` line, otherwise it is skipped as unfinished;
  - the lane's `latest.md` must exist and be at least as new as the dated report — the
    job's publish step writes it last, so this is the completion marker and a tick between
    the two writes waits instead of sending twice;
  - `find -mmin +0` waits out a report still being written across a tick;
  - one line per lane, and an explicit run key (`report:<sha of included lane/filenames>`) is
    passed to `hermes-notify`, so a retry or a repeated batch cannot re-send.
- `tools/hermes/test-notify.sh` — 11 checks, no real SMS.

Backups before install: `~/.local/bin/hermes-notify.bak-20261202-082721`,
`~/.hermes/profiles/chief/scripts/report-notifier.sh.bak-20261202-082721`,
`~/.hermes/scripts/report-notifier.sh.bak-20261202-082721`.
Installed checksums match the repo:
`fabec494…` (notify) and `2243c910…` (report-notifier).
The live stamp `~/.hermes/state/report-notifier.last` was reset to the install time so the
first tick would not replay history.

## Proof — no real iMessage sent

`tools/hermes/test-notify.sh` runs the real scripts with `osascript` stubbed on `PATH` and all
state in a temp dir. Result: **11 passed, 0 failed**.

```
ok - identical push deduped
ok - changed body is not deduped
ok - dry-run sent nothing
ok - explicit key deduped retry
ok - one push for a completed lane
ok - unfinished reports skipped (no status / no publish / stale publish)
ok - latest.md ignored
ok - lane listed once
ok - completed batch sent once
ok - repeat batch deduped after lost stamp
ok - stale lock recovered
```

Live dry-run against the real reports directory (no send, no state change):

```
$ HERMES_NOTIFY_DRY_RUN=1 HERMES_NOTIFIER_STATE=<old> \
    ~/.hermes/profiles/chief/scripts/report-notifier.sh
dry-run: would send title='Hermes · job finished' key=report:264cbf5a… bytes=597
notified: 21 report(s) — 15 loud, 6 quiet, 0 skipped
```

## Live confirmation (first tick after install)

The 08:30:50 tick caught a real completed job that wrote **both** files:

- `chief/2026-12-02-publish-chu-bordeaux.md` (08:30:45, `Status: needs Jo…`) — eligible
- `chief/latest.md` (08:30:47) — ignored by design

Output: `notified: 1 report(s) — 1 loud, 0 quiet, 0 skipped`. Exactly one push, not the
dated+latest pair. Job output:
`~/.hermes/profiles/chief/cron/output/7ae67a6ef346/2026-12-02_08-30-50.md`.

## Mutation checks

Each mutation was applied to a backup copy, the test run, then the file restored.

| Mutation | Expected failure | Observed |
|---|---|---|
| `already_sent` always returns 1 (dedupe removed) | duplicate/lost-stamp tests fail | 4 failed: identical push sent 2 times, changed body suppressed, key retry sent, repeat batch sent |
| `Status:` gate removed | unfinished report is notified | 1 failed: `did not skip unfinished report (2 loud, 0 skipped)` |
| `latest.md` matched again | lane listed twice | 1 failed: `lane listed 2 times` |
| stale-lock takeover removed | a crashed sender blocks all pushes | 1 failed: `stale lock blocked sends` |
| publish-completion gate removed | reports without a `latest.md` are notified | 1 failed: `did not skip unfinished reports` |

## Residual

`hermes-notify` still falls back to Telegram if iMessage errors. A message that iMessage
actually delivered but reported as failed would go to Telegram once and then be suppressed on
the next iMessage retry by the new stamp. That is acceptable: at most one cross-channel
duplicate, never a repeated iMessage. The vendor `report-notifier` copy under
`~/.hermes/scripts/` is kept in sync so a future manual run cannot bypass the fix.
