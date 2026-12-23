# Save every call, at any hour (2026-12-23)

Request: Concierge must save any call that arrives after hours or on a public holiday.

## Cause

The call path never reads the clock, so an answered call was already saved at any hour. Calls were lost, or
saved without the caller's number, for other reasons:

1. **No caller number.** `caller_number()` matched the dialplan's own UUID against Asterisk's Uniqueid, which
   can never be equal. None of the 8 real calls stored in production has a number.
2. **Refused calls left nothing.** When the business was paused, switched off, over its daily limit or not
   authorised, `register()` raised before writing a row. The Twilio path did the same.
3. **Half-finished setup.** A failure after the call row was written left it `in_progress` with no enquiry or alert.
4. **Restarts.** A bridge stopped mid-call never ran `finish()`, and nothing closed the row later.
5. **Bridge, API or database down.** Nothing recorded the call. The fallback voicemail was off in production, and
   could not have worked: Asterisk 20.6's `audiosocket_exec` returns -1 on every failure, which ends the dialplan
   before the voicemail lines. The older tests only checked the text of the dialplan.

## Fix

- `prepare()` and `phone_relay.register_inbound()` save a refused or failed call through
  `missed_calls.save_unanswered()`: call row, enquiry, one owner alert. One enquiry per caller per hour; every
  call keeps its own row. These rows do not count towards the daily limit.
- `caller_number()` matches on the channel's `CONCIERGE_CALL` variable.
- `reconcile_unfinished()` closes calls that lost their bridge.
- The dialplan notes each call on disk and runs AudioSocket inside `TryExec`; the API turns unsaved notes into
  missed calls. The bridge hangs up after a goodbye so the voicemail greeting does not follow it.

## Proof

- `api/tests/test_every_call_saved.py` (Postgres, database clock moved): weekday, weeknight, Sunday 3am, Christmas
  Day, Boxing Day observed, New Year's midnight, Waitangi Day; seven refusal or failure causes; restarts; notes.
- `api/tests/test_pbx_safety_net_live.py`: the rendered dialplan in Asterisk, in CI job `phone-dialplan-asterisk`.
  8 passed on Asterisk 20.6.0 at dc9f6ca2 (run 51260654158). The first run (51258972749) failed all 8 because of the
  harness: the packaged `asterisk.conf` has `[directories](!)`, a template Asterisk ignores, so it ran the stock
  `/etc/asterisk`. The startup check passed anyway, because "There is no existence of 'business-acme' context"
  contains the name it looked for. The harness now writes a real section and matches the loaded context.
- Twelve mutations of the fix were tried and each one failed a test.

## Switch-on script, checked before the release

`enable_call_safety_net.sh` ended with `asterisk -rx 'dialplan show' | grep -q CALL_FILE` under `pipefail`. `grep -q`
leaves at the first match and podman then fails on the closed pipe. The same pattern, read-only on the live PBX, failed
10 of 25 times, so a good install could have been rolled back. The script now reads the whole output first. It also:
refuses when it cannot read the number of calls (it assumed 0), starts the PBX again on the old dialplan if the new
container does not start (it exited with the line down), and restores the container name if podman changes it.
`api/tests/test_enable_call_safety_net.py` runs the script: 5 pass; 4 of the 5 fail on the previous version.
Rendering the live routes in a temporary folder on the server gave an identical `pjsip.conf`.

## Not covered

- No real call was placed.
- A call that never reaches the PBX (carrier fault, line not registered, server down) cannot be saved here.
- Studio's saved call hours and blocklist still do not affect calls: Concierge answers at every hour.

## Release (2026-12-23, 06:29 to 06:35 UTC, approved by Jo)

- PR #125 merged as e45bd05a; `sync-tooling.sh`, `deploy-api.sh` (exit 0), then `enable_call_safety_net.sh` (exit 0).
  No call was active when checked before the sync, the API deploy and the PBX restart.
- After: line Registered; the live dialplan has the call note, `TryExec(AudioSocket(...))` and voicemail steps; the PBX
  reaches the bridge; the PBX can write a note and the API can remove it; `verify-deploy.sh` exit 0.
- Undo the PBX part: `enable_call_safety_net.sh --rollback /opt/trendi/backups/call-safety-net-20261223-063338`.
- Found during the release: podman 4.9.3 rejects `podman logs <name> --since ...`, so `cutover_to_tenant.sh` could never
  see the bridge become ready. Options now come first. The other `podman ... | grep -q` checks run under `pipefail`
  (both cutover scripts and `redeploy-api.sh`, where a false miss would skip refreshing the bridge) now read all output.
- Still to do: one real after-hours call by Jo, checking the number, transcript and alert.
