# Voice providers — one session contract, swappable vendors

Website microphone voice and the telephone bridge both speak to a realtime provider. The vendor
is configuration, not code: `WEB_VOICE_PROVIDER` and `PHONE_VOICE_PROVIDER` choose an adapter from
`api/app/voice_providers.py`, and the browser picks a wire-protocol adapter from `widget.js`.

## The contract every provider shares

`voice.build_session(tenant, website=True)` is the single source of truth for:

- the system prompt (`rag.build_system_prompt`, channel `voice`) and the copy-delivery addendum;
- the flat tool specs (`tools.voice_tools`);
- the tenant's voice, voice-enabled flag and daily limit.

Every adapter receives that exact session, so switching vendors cannot change what the assistant
may say or which tools it can call. `voice.mint_token` applies the same tenant checks and the same
daily limit before any provider is called. The server key never leaves the server.

Each mint returns:

```json
{"provider": "openai_realtime", "protocol": "openai-realtime",
 "token": "ek_…", "url": "wss://…", "model": "gpt-realtime", "session": {…}}
```

`protocol` is what the browser keys on. `provider` is only the operator-facing vendor name.

## Selection and fallback

| Setting | Values | Meaning |
|---|---|---|
| `WEB_VOICE_PROVIDER` | `auto` (default), `gemini_live`, `openai_realtime` | Website microphone |
| `WEB_VOICE_PROVIDER_ORDER` | comma list, default `gemini_live,openai_realtime` | `auto` order |
| `PHONE_VOICE_PROVIDER` | `auto`, `gemini_live`, `openai_realtime`, `legacy_twilio_tts` | Telephone bridge |
| `PHONE_VOICE_PROVIDER_ORDER` | comma list, default `gemini_live,openai_realtime` | `auto` order |

`auto` picks the first provider whose key is present. If both keys are set it uses the first in
the order; to prefer OpenAI, set `WEB_VOICE_PROVIDER_ORDER=openai_realtime,gemini_live` (and the
phone equivalent). An explicit provider is never silently replaced: if its key is missing the
request fails with the env var name. This is deliberate — a silent fallback mid-incident is harder
to diagnose than a clear error.

For the telephone bridge, `auto` is resolved once before `MediaBridge` picks its event loop and
audio framing; the bridge never sees the raw `auto` value.

Production currently sets both `WEB_VOICE_PROVIDER` and `PHONE_VOICE_PROVIDER` to
`openai_realtime`. Setting either to `auto` makes the key presence decide without a deploy.

## Adding a provider

1. Add a `VoiceProvider` subclass in `api/app/voice_providers.py` with `name`, `protocol`,
   `label`, `env_var`, `ready()`, `mint()` and `phone_connection()`.
2. Add it to `PROVIDERS`. Use the same `session` dict; do not rebuild the prompt or tools.
3. If it speaks a new wire protocol, add one object to `VOICE_ADAPTERS` in `api/static/widget.js`
   keyed by the protocol string. If it speaks an existing protocol, reuse that adapter.
4. Add the key and any model/URL settings to `api/app/config.py`.
5. Tests: `api/tests/test_voice_providers.py` (selection/fallback/status) and the adapter test in
   `api/tests/test_web_voice_openai.py` (transport framing and barge-in).

No code outside those two files branches on a vendor name.

## What "agnostic" does and does not mean

- It does not invent a universal audio protocol. Gemini Live and OpenAI Realtime have different
  event names and audio formats; each is a small adapter. The *session* (prompt, tools, tenant,
  limits) is shared.
- The Rust shell remains Gemini-only. The telephone bridge is Python; point the dialplan there when
  using OpenAI Realtime or `auto`.
- A provider is only "ready" when its key is present. That is a configuration check, not a claim
  that the vendor accepted traffic; only a live session proves that.

## Verification

```bash
# selection and fallback (free)
cd api && PYTHONPATH=.. /Users/jo/work-staging/venv-concierge/bin/python -m pytest -q \
  tests/test_voice_providers.py tests/test_web_voice_openai.py tests/test_voice_gemini.py \
  tests/test_openai_voice_bridge.py

# live protocol handshake, no audio and no inference (free)
# run inside trendi-api-1: mint a client secret, connect, wait for session.created, close
```

The live handshake probe lives in the 2026-12-02 QA record; it mints a client secret and confirms
`session.created` / `session.updated` without requesting a response. A real microphone test and a
`voice_ab_harness.py --live` comparison still need Jo and a spend decision.
