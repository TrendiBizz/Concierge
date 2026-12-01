# 2026-12-02 — T3 provider start failures: real cause

## Symptom

5 of 20 turns in the previous pen-test thread died with T3's generic
`The provider could not start this turn` before any model or tool ran. The thread was
2.7 MB compressed; the Mac was memory-tight and LM Studio was later closed.

## Cause

The generic line hides an ACP adapter exception. Captured from T3's own trace
(`~/.t3/userdata/logs/server.trace.ndjson.3`, span `AcpAdapterV2.startTurn`,
2026-12-01T19:11:59Z, run ordinal 20):

```
ProviderAdapterTurnStartError: Failed to start run … on acpRegistry provider thread …
  [cause]: ProviderAdapterProtocolError: acpRegistry provider protocol error:
           ACP driver did not negotiate image prompt support.
```

The failing user messages had **inline image attachments**; the `deepseekHarness`
(DeepSeek) ACP driver is text-only and did not negotiate image prompt support. T3 fails the
whole turn at start instead of dropping the image. Memory pressure and the 2.7 MB session
were red herrings: every failure was immediate (7–400 ms) and every non-image retry worked.

Correlation over 2026-11-29…12-01 (`deepseekHarness`): **4/4 failed runs had ≥1 image;
0/17 completed runs had any.** Examples: ordinal 15 had 4 images, ordinal 20 had 1; the `?`
retries at ordinals 2, 13, 16, 21 (no image) all completed.

## Fix

- Repo: `scripts/dev/t3-last-provider-error.py` extracts the real cause and timestamp from
  T3's trace, so the next occurrence is one command away:
  `python3 scripts/dev/t3-last-provider-error.py` (or `--all`, `--log-dir`).
- Runbook: `docs/T3_PROVIDER_START.md` — keep DeepSeek; do not attach inline images in
  `deepseekHarness` threads; save the image and give a path, extract the text, or use a
  vision-capable provider for that one turn. Retry without the image is safe (no tool ran).
- The vendor adapter is inside the signed app bundle; it was not patched. Upstream item:
  T3 should reject/strip the image with an actionable message rather than fail the turn.
- **Model provider unchanged.**

## Proof

```
$ python3 scripts/dev/t3-last-provider-error.py
when: 2026-12-01T19:11:59Z
log:  /Users/jo/.t3/userdata/logs/server.trace.ndjson.3
cause:
  ProviderAdapterTurnStartError: Failed to start run …
  [cause]: ProviderAdapterProtocolError: acpRegistry provider protocol error:
           ACP driver did not negotiate image prompt support.
```

Test: `scripts/dev/test-t3-provider-error.sh` runs the extractor against a recorded failure
fixture and checks the timestamp plus the nested cause; an empty log must exit 1.

```
ok - provider-start cause and timestamp extracted; empty log exits 1
```

## Mutation check

Replaced the per-line `cause` print with only the outer first line (the nested `[cause]`
disappears). Test fails with `FAIL: real cause not printed`; restored file passes.
