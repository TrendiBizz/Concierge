# SESSION HANDOFF 2026-11-28a

## Git (FACT)
- main; checkpoint bot committed my voice work as 07c57eb (local, NOT pushed, NOT deployed). Uncommitted: .env.example (OpenAI vars), api/tests/test_openai_voice_bridge.py (whitespace-key assert), QA/verification/2026-11-28-openai-realtime-provider-and-ab-harness.md. Full suite: 2012 passed, 19 skipped.
- Use `env -u GIT_CONFIG_COUNT git ...`. Trailer: Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>. Never raw docker. No payments. Caveman replies.

## Done this session
- Found: Grok already removed from prod (a4b7bb6). Prod phone voice = Gemini 3.8 Live via Python bridge api/app/asterisk_bridge.py (Rust shell also Gemini-only). Website/browser voice = Gemini ephemeral tokens (api/app/voice.py). Old Grok Mac demo only in concierge-stack/agent/.
- Built opt-in OpenAI Realtime telephone provider: api/app/voice_openai.py, MediaBridge(provider=), PHONE_VOICE_PROVIDER=openai_realtime, OPENAI_API_KEY, config.phone_voice_ready(). Default stays gemini_live. Harness: api/tests/voice_ab_harness.py (+fake_realtime.py); `--selftest` free, `--live openai_realtime gemini_live --yes-spend` costs money, needs OPENAI_API_KEY/GEMINI_API_KEY env + macOS say.
- Mutation-checked (5 bridge, 1 harness). Nothing run against real OpenAI (no key yet): event names UNVERIFIED.

## Jo's latest ask (NOT started)
"Keep both solutions, switch to OpenAI for testing, tell me where you need the API key. Must be tested. Must also work in the chatbot box when voice is activated via microphone, and cater for text and emails; ensure it works the same way as our previous system."
Next actions:
1. Tell Jo where the key goes: server `/opt/trendi/shared/api.env` (OPENAI_API_KEY, PHONE_VOICE_PROVIDER) for the box; local shell env for the harness. Use request_secret tool (delivery file) rather than chat paste. Never commit it.
2. Website chatbot mic voice: today api/app/voice.py mints Gemini ephemeral tokens, browser connects direct to Gemini (website/main.js, widget). Add OpenAI path: server mints ephemeral client secret (POST /v1/realtime/client_secrets), browser uses WebRTC or WS; add provider setting for WEB voice (e.g. WEB_VOICE_PROVIDER, default gemini), keep tool set/tenant locking identical (voice.build_session, tools.voice_tools, flat tools -> OpenAI function tools via voice_openai.function_tools). Check flood limits (FLOOD_PROTECTION doc) still apply.
3. Text chat + email: these use api/app/llm.py (OpenAI-compatible, default Gemini chat_model gemini-3.8-flash, LLM_FALLBACK_*). Parity = same prompts/tools/RAG/CRM capture regardless of provider; allow LLM_BASE_URL/LLM_API_KEY pointing at OpenAI for testing; confirm email_secretary/email_drafts paths use llm.py. Add tests proving same tool/prompt behaviour across providers.
4. Parity proof: run existing suites + new tests; then once key exists run harness --live (ask Jo before spend; Jo said test, key coming). Update QA record. Do not deploy without verify-deploy flow (scripts/vps/deploy-api.sh, verify-deploy.sh, seo gate). Browser/voice must be tested on real mic by Jo.
5. Keep Gemini fully working (both solutions kept). Rust shell stays Gemini-only; if prod switches provider dialplan must point to Python bridge (scripts/vps/PHONE_SETUP.md section added).

## Open (older)
Mobile Studio layout recheck; first-run tour localStorage; real iPhone screenshots; stale doc QA/verification/WORKFLOW_STATUS_2026-11-10.md says Grok live; old Grok demo concierge-stack/agent still present (Jo not asked to delete).
2026-11-28b: OpenAI voice deployed (phone+web); next = Hero 'no extension' fix, text/email parity; see outputs/SESSION_HANDOFF_2026-11-28b.md
