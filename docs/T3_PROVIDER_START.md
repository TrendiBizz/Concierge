# T3 "The provider could not start this turn" — real cause and workaround

**Status:** diagnosed 2026-12-02. The defect is in T3 Code (vendor), not in this repo and not
in the model provider. The repo-side fix is the diagnostic script; the user-side fix is the
workaround below. The model provider was **not** changed.

## Symptom

T3 shows the generic line `The provider could not start this turn` before the model runs any
tool. The previous session saw 5 of 20 turns die this way on the `deepseekHarness`
(`deepseek-official/deepseek-flash`) provider. The thread was 2.7 MB compressed and the Mac
was memory-tight at the time; LM Studio was closed. Those were coincidences — they were not
the cause.

## Real error

```
ProviderAdapterTurnStartError: Failed to start run … on acpRegistry provider thread …
  [cause]: ProviderAdapterProtocolError: acpRegistry provider protocol error:
           ACP driver did not negotiate image prompt support.
```

T3's ACP adapter refuses to start a turn when the user message contains an inline image and
the ACP driver did not advertise image prompt support. The failure happens during turn
start, so it is instant and no tool or model call happens.

## Evidence

- Captured from `~/.t3/userdata/logs/server.trace.ndjson.3`, span
  `AcpAdapterV2.startTurn`, 2026-12-01T19:11:59Z, run ordinal 20.
- Every recent `deepseekHarness` run from 2026-11-29 to 2026-12-01 was correlated with its
  user message:

  | Status | Run | Attachments |
  |---|---|---|
  | failed | ordinal 1, 23:01 | 1 image |
  | failed | ordinal 12, 03:31 | 1 image |
  | failed | ordinal 15, 03:49 | 4 images |
  | failed | ordinal 20, 19:11 | 1 image |
  | completed | ordinals 2–11, 13–14, 16–19, 21–22 | 0 images |

  **4 of 4 failures had an image; 0 of 17 successes did.** A `?` retry without the image
  completed every time.
- Reproduction query (read-only):

  ```sql
  SELECT r.status, r.requested_at, r.ordinal, json_extract(m.payload_json,'$.attachments')
  FROM orchestration_v2_projection_runs r
  JOIN orchestration_v2_projection_messages m
    ON m.message_id = json_extract(r.payload_json,'$.userMessageId')
  WHERE r.provider='deepseekHarness' AND r.requested_at >= '2026-11-29'
  ORDER BY r.requested_at;
  ```

## Capture the real error next time

T3 already writes the trace; no need to relaunch it.

```bash
scripts/dev/t3-last-provider-error.py           # newest failure
scripts/dev/t3-last-provider-error.py --all     # every recorded failure
```

Exit 0 means a failure was found and printed; exit 1 means none in the log directory. Pass
`--log-dir` for another machine. If the printed cause is not the image message, the runbook
below does not apply — read the cause it prints.

## Workaround (keep DeepSeek as the provider)

1. **Do not attach inline images** in `deepseekHarness` threads. The adapter is text-only.
2. To work from a screenshot, save it to disk and give the path, or extract the text first
   (`sips`/OCR) and paste the text.
3. To use the image itself, run that one turn on a provider that advertises image prompts
   (the provider list is T3's; this is a per-turn choice, not a provider change), then return
   to DeepSeek. This runbook does not change the configured provider.
4. Retrying the same message without the image succeeds. The retry is safe: the failed turn
   ran no tool.
5. When T3's ACP adapter starts advertising/handling image prompts, the workaround can be
   removed.

## Not fixed here, and why

T3's adapter lives inside the signed `/Applications/T3 Code (Beta).app/Contents/Resources/
app.asar` bundle. Patching it would be an unsigned vendor modification, would be undone by
the next update, and is outside this repo. The permanent fix belongs upstream: T3 should
reject or strip the image with an actionable message instead of failing the whole turn.
Recorded as an upstream item in `HANDOFF.md`; the repeated "provider error" is not a T3
install problem and not a memory problem.
