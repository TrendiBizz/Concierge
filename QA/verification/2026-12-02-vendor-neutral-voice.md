# Voice is vendor-neutral: registry, `auto` fallback, and two live providers

**Date:** 2026-12-02
**Area:** `api/app/voice.py`, `api/app/voice_providers.py`, `api/app/config.py`,
`api/app/asterisk_bridge.py`, `api/static/widget.js`, `api/app/provider_readiness.py`
**Commit:** `e71f2ef` + `a63d8dd` (checkpoints), deployed at `a63d8dd`.

## Cause

The vendor was hard-coded in three places: `voice.mint_token` branched on
`web_voice_provider`, `asterisk_bridge.provider_connection` branched on
`phone_voice_provider`, and `widget.js` branched on `voiceProvider` in five handlers. Adding a
vendor, or surviving a missing key, meant editing all three. Production was explicitly on
`openai_realtime`, so every website and phone voice session was tied to one vendor even though
the session contract (prompt, tools, tenant lock, limits) was already shared.

## Fix

- **`api/app/voice_providers.py`** — a registry of `VoiceProvider` adapters. Gemini Live and
  OpenAI Realtime implement `ready()`, `mint()`, `phone_connection()` and a `protocol` string.
  `voice.mint_token` resolves a provider instead of branching; the session is still built once by
  `voice.build_session`.
- **`auto`** — `WEB_VOICE_PROVIDER=auto` (new default) and `PHONE_VOICE_PROVIDER=auto` pick the
  first ready vendor in `WEB_VOICE_PROVIDER_ORDER` / `PHONE_VOICE_PROVIDER_ORDER`. An explicit
  provider is never silently replaced: a missing key names the env var.
- **Protocol descriptor** — mint returns `protocol` (`gemini-live` / `openai-realtime`).
  `widget.js` now has `VOICE_ADAPTERS` keyed by protocol with `connect`, `onOpen`, `sendAudio`,
  `truncate`, `onEvent`; no voice code branches on a vendor name.
- **Phone `auto` is resolved before the bridge chooses a loop** — `MediaBridge` picks
  `openai()`/`gemini()` and its audio framing from `self.provider`; passing the raw `auto` would
  run the Gemini loop against an OpenAI socket. `resolved_provider_name()` resolves it once in
  `handle()` and again in `MediaBridge.__init__` as a guard.
- **Readiness** — `/api/v1/provider-readiness` reports each provider's protocol and readiness
  under `telephony.voice_providers`; the step text is no longer Gemini-specific.
- Docs: `docs/VOICE_PROVIDERS.md` (how to add a provider) and `docs/SOCIAL_LINKEDIN.md`.

## Proof

- Full suite: **2034 passed, 19 skipped** (was 2023; 11 new tests).
- New `api/tests/test_voice_providers.py` covers: `auto` prefers Gemini with both keys; falls
  back to OpenAI without a Gemini key; honours a custom order; reports every vendor tried; an
  explicit provider wins; a missing key names `OPENAI_API_KEY`; unknown values are rejected at
  config load; phone `auto` uses the same registry; status exposes protocol/readiness.
- The adapter test in `api/tests/test_web_voice_openai.py` extracts the shipped `VOICE_ADAPTERS`
  under Node and checks both transports, both audio frames, the barge-in guard, and the
  `openai-insecure-api-key.` subprotocol.
- Mutation checks (restored after each):
  - skip `openai_realtime` in the `auto` loop → `test_auto_falls_back_to_openai_when_gemini_has_no_key` fails.
  - remove `&& playing.length` from the OpenAI adapter → the adapter test's idle assertion fails.
  - remove the `provider == 'auto'` resolution in `MediaBridge.__init__` →
    `test_media_bridge_resolves_auto_to_the_configured_provider` fails (`auto != openai_realtime`).
- Live probes **inside the deployed `trendi-api-1` after `deploy-api.sh`** (no audio, no inference):
  - OpenAI: client secret `200`; `session.created` (`gpt-realtime`); `session.updated`.
  - Gemini: auth token `200`; `setupComplete: true`.
  - Status: both providers `ready`; production explicit `openai_realtime` resolves to OpenAI;
    `auto` with both keys resolves to Gemini; `auto` without the Gemini key resolves to OpenAI.
- `KEY=./Concierge ./scripts/vps/verify-deploy.sh` → **exit 0**, all five trees match.

## Not verified

- A real browser microphone conversation (Jo) and `voice_ab_harness.py --live` (costs money,
  needs Jo's approval). The protocol handshake proves auth and session setup, not audio quality.
- The Rust shell remains Gemini-only; the dialplan must point at the Python bridge for OpenAI or
  `auto`.
