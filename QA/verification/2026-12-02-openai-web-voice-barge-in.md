# OpenAI web voice: barge-in truncated a finished item, and benign errors alarmed the visitor

**Date:** 2026-12-02
**Area:** `api/static/widget.js` (website microphone, `WEB_VOICE_PROVIDER=openai_realtime`)
**Commit:** `e97a441` (widget + tests; the checkpoint bot committed it), deployed in `1c6181e`.

## Cause

The OpenAI branch of the widget kept `curItemId` after an assistant item finished playing.
On the next `input_audio_buffer.speech_started`, `interrupt()` sent
`conversation.item.truncate` for that completed item. OpenAI rejects truncating an item that
is not playing, and the widget's `error` branch unconditionally showed "Voice hit a problem.".
So a normal barge-in after the first reply looked like a failure. The telephone bridge already
avoids this by gating on queued audio (`_oa_interrupt`: `had_audio = bool(self.playback) or
self.speaking`), and it ignores truncate/cancel errors via `voice_openai.is_benign_error`.

The same error branch also treated our own truncate/cancel housekeeping as a failure.

## Fix

- `interrupt()` now sends truncate only while assistant audio is still queued (`playing.length`).
  A finished item is left alone; `curItemId` is cleared as before.
- Added `isBenignVoiceError(ev)`: errors whose code/message contains `truncat` or `cancel` are
  logged to the console but do not change the visitor-facing status, matching the bridge.

## Proof

Tests in `api/tests/test_web_voice_openai.py` extract the real widget functions and run them
under Node, so they test the shipped code rather than a copy:

- `test_openai_interrupt_never_truncates_an_item_that_finished_playing`
  - `playing=[]` → no event sent; `playing=[...]` → one truncate with `audio_end_ms: 1500`.
- `test_openai_benign_interruption_errors_do_not_alarm_the_visitor`
  - truncate/cancel errors true; `invalid_request` and `{}` false.

Mutation checks, each run in-session:

| Mutation | Result |
|---|---|
| remove `&& playing.length` from the truncate guard | idle assertion fails (`['conversation.item.truncate'] != []`) |
| remove `|| text.indexOf("cancel")` | `cancelled` case fails (`False != True`) |
| restore | both pass |

- `node --check api/static/widget.js` → OK.
- Full suite: **2023 passed, 19 skipped** (`scripts/dev/test-db.sh` then the documented pytest
  command). One warning: the pre-existing duplicate OpenAPI operation id in `social.py`.
- Deployed with `scripts/vps/deploy-api.sh`; live `https://chat.trendibizz.com/widget.js`
  contains `playing.length` and `isBenignVoiceError`.
- `KEY=./Concierge ./scripts/vps/verify-deploy.sh` → **exit 0**, repo and box agree.

## Not verified

No real OpenAI key or microphone was used in this session. Event names and the client-secret
flow match the current published GA Realtime API, and the 2026-11-28 live probe minted a client
secret and returned a `capture_lead` tool call, but Jo still needs to do the real browser mic
test and approve a live parity run (`HANDOFF.md` item 6). The Gemini path is untouched.
