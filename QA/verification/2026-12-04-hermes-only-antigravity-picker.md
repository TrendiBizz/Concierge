# 2026-12-04 — Hermes offered only Antigravity, no Google AI

## Symptom

After Antigravity was switched off, the Hermes model picker still offered only Antigravity
models; Jo could not select Google AI even though the key worked.

## Causes

Two separate pieces of stale state, both outside the main config:

1. **The Google AI credential was marked exhausted.** `hermes auth list` showed

   ```
   gemini (2 credentials):
     #1  GEMINI_API_KEY   api_key id=677f6f priority=0 env:GEMINI_API_KEY
         rate-limited (429) (5h 37m left)
   ```

   A 429 on one model (the Pro preview, which has no free quota) marked the whole credential —
   and therefore the provider — unavailable for 5h37m. The picker had nothing healthy to offer
   for Google AI, leaving Antigravity.

2. **The picker disk cache still carried Antigravity.**
   `~/.hermes/provider_models_cache.json` had an `agy` entry with 21 models
   (`gemini-4-neon-*`, `gemini-4-carbon-*`, `claude-opus-5-5-*`, …). Disabling the plugin does
   not prune that cache, so Antigravity stayed in the list.

## Fix

- Stored the Keychain key (`trendi-gemini-api-key`) as an explicit Hermes credential:
  `hermes auth add gemini --type api-key --label "Google AI Studio key"`.
- `hermes auth reset gemini` — cleared the 5h37m 429 cooldown.
- Removed the stale `agy` entry from `provider_models_cache.json` (backup:
  `/tmp/provider_models_cache.bak-*`).
- Moved the plugin out of the scanned directory so it cannot come back:
  `~/.hermes/plugins/model-providers/agy` → `~/.hermes/plugins-disabled/agy-20261204-152335`.
- Restarted the gateway.

## Proof

```
$ hermes status
  Model:        gemini-3-flash-preview
  Provider:     Google AI Studio
  Providers:    Google AI Studio, Anthropic, DeepSeek

$ hermes auth list
gemini (2 credentials):
  #1  GEMINI_API_KEY       api_key id=677f6f priority=0 env:GEMINI_API_KEY ←
  #2  Google AI Studio key api_key id=7ede66 priority=1 manual

$ hermes plugins list --plain --no-bundled | grep agy
(no output)

$ cat ~/.hermes/provider_models_cache.json | keys
['anthropic', 'deepseek', 'openai-api', 'gemini']

$ hermes -z "Reply with exactly: HERMES GOOGLE AI OK"
HERMES GOOGLE AI OK
```

`hermes model` itself is interactive-only (`Error: 'hermes model' requires an interactive
terminal`), so the picker state is verified through its cache, the credential list, the provider
status and a live turn.

## If the picker still shows Antigravity

Run `hermes model --refresh` once in a terminal; that wipes and re-fetches the picker cache. It
should now list Google AI Studio only (plus the other keyed providers), with no `agy` entry to
reprobe.
