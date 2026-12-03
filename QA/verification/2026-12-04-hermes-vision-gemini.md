# 2026-12-04 — Hermes vision moved from Anthropic to Gemini

## Cause

Hermes `~/.hermes/config.yaml` pinned the auxiliary vision model to Anthropic:

```yaml
auxiliary:
  vision:
    provider: "anthropic"
    model: "claude-sonnet-4-6"
```

Jo cancelled the Anthropic/OpenAI subscriptions, so Hermes has no Anthropic credential
(`~/.hermes/auth.json` `providers: []`; the Keychain helper only exports `DEEPSEEK_API_KEY`
and `GEMINI_API_KEY`). Every vision call therefore failed to resolve a client.
`~/.hermes/logs/gateway.error.log` shows it repeatedly:

```
2026-12-04 12:17:59 WARNING agent.auxiliary_client: resolve_provider_client: anthropic requested but no Anthropic credentials found
2026-12-04 12:19:44 WARNING agent.auxiliary_client: resolve_provider_client: anthropic requested but no Anthropic credentials found
2026-12-04 12:22:27 WARNING agent.auxiliary_client: resolve_provider_client: anthropic requested but no Anthropic credentials found
```

Those failures bubbled up as `auth_permanent`, and at 12:07 the bot loop guard paused the
local session:

```
2026-12-04 12:07:13 INFO gateway.bot_loop_guard: Bot loop guard is holding (...) after a auth_permanent failure: bot messages start no turn until a human message arrives.
```

So the Hermes chat sat on the previous message instead of starting a turn.

## Fix

`~/.hermes/config.yaml` (lines 2517–2526), edited 2026-12-04:

```yaml
# Vision via Gemini direct (Google AI Studio, GEMINI_API_KEY from macOS Keychain).
# ... Do not route vision back to agy: it drops image blocks.
auxiliary:
  vision:
    provider: "gemini"
    model: "gemini-3-flash-preview"
```

`GEMINI_API_KEY` comes from macOS Keychain item `trendi-gemini-api-key` via
`~/.hermes/keychain-env.sh` (Hermes `secrets.command`), so no key was added to the repo or to
`.env`.

**Why not the provider default `gemini-3.6-flash`:** it returned HTTP 503 "This model is
currently experiencing high demand" for both text and image calls on 2026-12-04.
`gemini-3.5-flash-lite` also answered a live image call and is the documented fallback in the
config comment if the pinned model 503s.

No gateway restart is needed: `load_config()` is cached on the file signature and the
auxiliary client cache is keyed by provider+model, so a new turn resolves the new provider.

## Proof

1. Effective config read back through Hermes itself:

```
$ ~/.hermes/hermes-agent/.hermes/bin/hermes config get auxiliary.vision.provider
gemini
$ ~/.hermes/hermes-agent/.hermes/bin/hermes config get auxiliary.vision.model
gemini-3-flash-preview
```

2. Resolver check (`hermes doctor`):

```
  ✓ auxiliary task routing resolves: vision→gemini@generativelanguage.googleapis.com
  ✓ vision
```

Before the fix this line could not resolve (the log above records the failure); `anthropic`
with no credential is exactly the case the guard reported.

3. Live image call to the pinned model, with
`GEMINI_API_KEY` from the same Keychain item Hermes uses and a generated 200×100 probe
(red left half, blue right half, green centre bar):

```
model: gemini-3-flash-preview
http: 200
The image consists of three solid colors and simple geometric shapes:

*   **Background:** ... The **left half is a vibrant, solid red**, and the **right half is a vibrant, solid blue**.
*   **Foreground Shape:** In the exact center of the image, there is a **small, horizontal rectangle**.
*   **Foreground Color:** This central rectangle is a **bright, solid green**.
```

4. Confirmation that the pinned model choice was necessary:

```
gemini-3.6-flash  HTTP 503 {"error":{"code":503,"message":"This model is currently experiencing high demand..."}}
gemini-3.5-flash-lite OK: Red, blue, and green.
gemini-3-flash-preview OK: ...
```

## Also fixed — the fallback chain named the cancelled providers

`fallback_providers` was:

```yaml
fallback_providers:
  - provider: "anthropic"
    model: "claude-sonnet-4-6"
  - provider: "openai-codex"
    model: "gpt-5.4"
```

Both subscriptions are cancelled. When the main `agy` model hit its quota, Hermes fell back to
Anthropic, found no credential, and raised `auth_permanent` — the failure that tripped the loop
guard above. Replaced with the two providers that still have live keys:

```yaml
fallback_providers:
  - provider: "gemini"
    model: "gemini-3-flash-preview"
  - provider: "deepseek"
    model: "deepseek-v4-pro"
```

Proof:

```
$ ~/.hermes/hermes-agent/.hermes/bin/hermes config get fallback_providers
  - provider: gemini
    model: gemini-3-flash-preview
  - provider: deepseek
    model: deepseek-v4-pro
```

`deepseek-v4-pro` is in the live `https://api.deepseek.com/models` list for the Keychain
`deepseek-api-key` (the other id is `deepseek-flash`).

## Antigravity switched off (Jo, 2026-12-04)

Jo asked to turn Antigravity off entirely after the quota stops. Two places ran it:

**Hermes** — main provider and the provider plugin:

```yaml
model:
  default: "gemini-3-flash-preview"
  provider: "gemini"
fallback_providers:
  - provider: "deepseek"
    model: "deepseek-v4-pro"
  - provider: "gemini"
    model: "gemini-3.5-flash-lite"
```

`hermes plugins disable agy` → `⊘ Plugin model-providers/agy disabled.` and the running
gateway unloaded it.

**T3 Code** — `~/.t3/userdata/settings.json` had the provider enabled and as the fallback:

```json
"antigravity": {"driver": "antigravity", "displayName": "Antigravity", "enabled": true, ...}
"fallbackModelSelection": {"instanceId": "antigravity", "model": "gemini-4-neon", ...}
```

Now `antigravity.enabled = false` and the fallback is `deepseekHarness` /
`["deepseek-official","deepseek-flash"]` (this thread's own selection). Backup:
`/tmp/t3-settings.json.bak-20261204-123858`. A T3 Code restart is needed for its process to
re-read the file; the UI switch is Settings → Providers if it reverts.

Proof:

```
$ hermes status
  Model:        gemini-3-flash-preview
  Provider:     Google AI Studio
  Providers:    Google AI Studio, Anthropic, DeepSeek      # Antigravity gone

$ hermes -z "Reply with exactly: HERMES GEMINI OK"
HERMES GEMINI OK
```

## Operating note

- If a Hermes chat still shows the old message after this change, send one new human message
  in that chat: the loop guard releases on the next human message, not on a config change.
- Do not point `auxiliary.vision` back at `agy` (the ACP provider drops image blocks) or at
  `anthropic` (no credential).
- Backup of the pre-change config: `/tmp/hermes-config.yaml.bak-20261204-122300` (temporary).
