# 2026-12-04 — T3 "Provider error" on every turn with a screenshot

## Cause

The T3 Code error modal said only "The provider could not start this turn". The server trace
carries the real cause for the two failures at 12:48 and 12:49:

```
ProviderAdapterTurnStartError: Failed to start run run:thread:…:ordinal:24
  on acpRegistry provider thread …
  [cause]: ProviderAdapterProtocolError: acpRegistry provider protocol error:
           ACP driver did not negotiate image prompt support.
    at AcpAdapterV2.startTurn (…/runtimeLayer-CMUqXtti.mjs:25290)
```

The ACP driver is the DeepSeek Harness (`~/bin/dsh-t3` → `dsh --profile t3-acp`). Its bundle
(`@deepseek-ai/dsh-acp-app/cordis.patch.yml`) pinned:

```yaml
- id: acp
  config:
    provider: deepseek-official
    model: deepseek-v4-flash      # not in the model catalog
```

`supportsAcpImagePrompts()` asks the LLM service for that model's `inputModalities`. The catalog
(`@deepseek-ai/dsh-llm-deepseek`) only knows `deepseek-flash` (text + image) and
`deepseek-v4-pro` (text). The unknown id throws, the helper returns false, and ACP advertises
`promptCapabilities.image: false` for the whole connection. T3 then throws before starting any
turn that carries an image — which is every screenshot Jo sends. The error is instant (0.3 ms),
not a timeout or a rate limit.

## Fix

`~/.dsh-t3/profiles/t3-acp/cordis.patch.yml` now overrides the ACP bridge entry:

```yaml
- id: acp
  config:
    provider: deepseek-official
    model: deepseek-flash
```

`deepseek-flash` is the catalog id for DeepSeek-V4.1-Flash and declares
`inputModalities: ["text", "image"]`, so the handshake advertises image prompts and T3 accepts
screenshots.

## Proof

One ACP `initialize` request over stdio against the real profile, reading
`agentCapabilities.promptCapabilities.image`:

```
before:  image: False   agent {'name': 'deepseek-harness-acp', ...}
after:   image: True    agent {'name': 'deepseek-harness-acp', ...}
```

The probe is `/tmp/acp_probe.py` (spawns `~/bin/dsh-t3`, sends `initialize`, prints the
capability). The before run reproduces the exact condition in the server trace; the only change
between the two runs is the profile patch above.

## What this means operationally

The ACP harness negotiates this capability **once, at connection start**, and the running
`dsh --profile t3-acp` process is shared by every thread (one process, checked with `pgrep`). That
process still holds the old handshake, so T3 Code must be quit and reopened once for the new
capability to take effect. This is a one-time restart to load the fix, not a per-error
workaround. Conversations are stored server-side and survive the relaunch.

Not related: Antigravity quota (turned off earlier today) and the fallback model selection. The
`ProviderAdapterProtocolError` is raised before any model call is made.
