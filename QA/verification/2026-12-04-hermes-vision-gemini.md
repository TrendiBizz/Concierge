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

## ACP image blocks no longer dropped (fixed 2026-12-04 12:55)

### Cause

The workaround above routed vision around `agy`, but the underlying ACP bug stayed:
`agent/acp_client.py` built every `session/prompt` from **text only**.

- `_render_message_content()` kept only parts with a `text` key, so an
  `image_url`/`input_image` part disappeared at rendering time.
- `_run_prompt()` sent a single `{"type": "text", ...}` block.

`agy` therefore never received a pasted screenshot; it answered as if the turn had no image.
This is why the note below said not to route vision back to `agy`.

### Fix

`~/.hermes/hermes-agent/agent/acp_client.py` (commit `78e956963c`):

- `_image_block_from_part()` converts OpenAI `image_url` (nested or string URL),
  `input_image`, and Anthropic-style `image.source` parts into ACP content blocks
  `{"type": "image", "data": "<base64>", "mimeType": "..."}`.
- `_collect_image_blocks()` gathers them across the transcript, capped at 12 images /
  10 MiB per prompt so a pasted album cannot blow the wire.
- `_run_prompt()` now takes `image_blocks` and sends text first, then the images.
- Remote (non-data) image URLs stay visible in the transcript as `[Image: <url>]`;
  the transcript also names each attachment (`[Attached image 1: image/png]`).

### Proof

Regression test `tests/agent/test_acp_image_blocks.py` (9 tests). The wire test starts a
fake ACP agent and asserts it receives `image:image/png`; a text-only turn still sends no
image block.

```
$ python3 -m pytest tests/agent/test_acp_image_blocks.py -q
9 passed

# mutation: prompt_blocks.extend([]) instead of the collected images
1 failed, 8 passed   # test_prompt_sent_over_the_wire_carries_the_image_block
```

Gateway restarted so the running process loads the commit: `hermes gateway restart`,
supervised PID 26350, all 12 profiles served.

Live image turn in a fresh **Chief** session after the restart:

```
$ hermes --profile chief chat --image /tmp/red.png \
    -q "What is the single dominant colour of this image? Reply with one word." --oneshot -Q
Red.
session_id: local-cd86d20a9e32a7183d0c99db1be0efbe74ec0c18cbc593c9702b403fc27245d0
```

## Operating note

- If a Hermes chat still shows the old message after this change, send one new human message
  in that chat: the loop guard releases on the next human message, not on a config change.
- `agy` stays off for its quota, not for image support: the ACP image drop above is fixed,
  so re-enabling it no longer loses attachments.
- Don't point `auxiliary.vision` at `anthropic` (no credential).
- The pre-fix ACP behaviour is pinned by the regression test; reverting `_run_prompt` to a
  text-only prompt turns that test red.
- Backup of the pre-change config: `/tmp/hermes-config.yaml.bak-20261204-122300` (temporary).

## Two local fixes were lost by the 2026-12-04 Hermes update (restored 13:02)

The update reset the checkout to upstream, silently reverting both local edits from earlier
in the day. The surviving `tests/agent/test_aoutcome_sync_result.py` went red, which is how
this was caught.

1. **`agent/auxiliary_client.py`** — `_aoutcome` was back to `await awaitable`, so an "async"
   aux client returning a finished response raised `TypeError` and the good response became a
   failure. Restored `_maybe_await` (`inspect.isawaitable`) and used it in `_aoutcome`.
2. **`hermes_constants.py`** — `WEBAPP_ATTACHMENT_MAX_BYTES` was back to 16 MiB, rejecting
   larger picked screenshots/video. Restored 128 MiB.

Proof:

```
$ python3 -m pytest tests/agent/test_aoutcome_sync_result.py -q
3 passed            # both tests failed before the restore
```

**Made durable:** the checkout was on a detached HEAD, and `hermes update` hard-resets a
detached/same-branch HEAD (local commits only parked behind an expiring rescue ref). It now
sits on branch **`jo-local`** with commits `78e956963c` and `2b1fccc83c`; the updater merges
`origin/main` into a custom branch instead of resetting, so the fixes survive. A future merge
conflict stops the update without changing anything rather than dropping the fixes.

Gateway restarted after the restore (supervised PID 40250); a fresh Chief turn still answers
`CHIEF-CHAT-OK`.

## Chief new chat confirmed (2026-12-04 12:55)

The old Chief chat `local-89804080…` (1057 messages) is poisoned: it carries per-session
model overrides (`grok`, `anthropic/claude-sonnet-4-6`) that 404/429 regardless of config.
Do not reuse it.

A fresh Chief session uses the profile default (`deepseek-flash`) and answers:

```
$ hermes --profile chief chat -q "Reply with exactly this token and nothing else: CHIEF-CHAT-OK" --oneshot -Q
CHIEF-CHAT-OK
session_id: local-f07cfc576e2b8527ae53feef77ab4c5a94e7812a74cb41972f2faf97d32fa0b7
(profile_name=chief, model=deepseek-flash, billing=deepseek)
```

`hermes gateway list` reports all 12 profiles (including `chief`) served by the one gateway.
So Bots tab → Chief → **+ new session** works; only the old session is unrecoverable.

## Video routing and the video-drop bug (2026-12-04 13:15)

### Routing

`video_analyze` resolved its provider from `auxiliary.vision` and could take only a model
override, so a profile could not send video somewhere else than still images. It now routes
through the `auxiliary.video` block (provider, model, timeout), and the tool gate
(`check_video_requirements`) resolves the same task.

Config applied to all 12 profiles (`~/.hermes/config.yaml`, `profiles/*/config.yaml`):

```yaml
auxiliary:
  video:
    provider: "gemini"
    model: "gemini-3-flash-preview"   # video + audio capable
    timeout: 180
```

Eight profiles (`dr-eggbot`, `omega-harness`, `pukeko`, `seo-engine`, `spam-shield`,
`the-brain`, `trendi-desk`, `usage-saver`, `workwatch`) still pointed `auxiliary.vision` at
`anthropic` with no credential; those now resolve Gemini. Chief and omega-boss keep their
cheaper `gemini-3.1-flash-lite` vision model, while their video goes to 3-flash-preview.

```
$ hermes --profile chief doctor
  ✓ auxiliary task routing resolves: video→gemini@generativelanguage.googleapis.com, vision→gemini@...
  ✓ video
```

### The bug: Gemini never received the video

On the Interactions wire (used for Gemini 3+), `image_url` data URLs were only accepted when
the MIME was an image type. A `video/mp4` data URL was silently dropped, so a video question
reached the model as text only and the model **invented** a video (observed: a Ferrero Rocher
unboxing for a test pattern). Fixed in
`plugins/model-providers/google/interactions.py`: `video/*` now becomes
`{"type": "video", "mime_type": ..., "data": ...}`, the shape Google accepts.

Live API proof (native `/v1beta/interactions`, 2 s testsrc clip): the response usage reports
`input_tokens_by_modality: [{"modality": "video", "tokens": 176}, ...]`, and the text describes
the test pattern. A regression test pins the video step; removing the branch turns it red
(56-test file green, 1 failure on mutation).

`vision_tools` also sends Gemini video bytes in an `image_url` part: Gemini's OpenAI-compatible
endpoint rejects `video_url` ("Invalid content part type") and the OpenAI SDK drops the part
before sending.

Commits: `02a1784fc1` (task routing), `a0ddada99e` (Interactions video + test).

### Subscription vs API (answer to Jo, 2026-12-04)

A Gemini app subscription (Google AI Pro/Ultra) covers the app and Antigravity/CLI usage; it
does **not** include Gemini API calls. API usage is billed separately in AI Studio, and the
current key is on the free tier:

```
Gemini HTTP 429 (too_many_requests): Rate limit exceeded for model gemini-3-flash
(limit: 20 requests per day on Free Tier). Please retry in 7h50m or upgrade your tier.
```

The old "Google account in Gemini CLI = API quota" route is gone: the installed CLI answers
"This client is no longer supported for Gemini Code Assist for individuals. To continue using
Gemini, please migrate to the Antigravity suite." Hermes's subscription-backed route is
Antigravity (`agy`), which is off for its 5-hour quota and has no video content block in ACP.

So `video_analyze` needs billing enabled on the AI Studio key
(https://aistudio.google.com/apikey). Otherwise video review is manual in the Gemini app /
Antigravity. The video fix stays valid either way; it is the API quota, not the code, that
blocks a live Hermes run today.
