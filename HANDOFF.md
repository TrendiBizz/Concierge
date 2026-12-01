# HANDOFF — Trendi Concierge

Canonical, rolling handoff every session reads after `docs/AGENT_WORKING_ORDER.md`.
Keep this file small (budget: 8000 bytes). Per-session detail lives in
`outputs/SESSION_HANDOFF_*.md`; the auto-written git state is
`outputs/SESSION_HANDOFF_LATEST.md`; history goes to `docs/archive/`.

## 1. Project and repo

- **Repo:** `/Users/jo/work-staging/concierge-integration`, branch `main` (deployed branch).
- **Deploy clone:** `~/trendi-site`. Deploy only via `scripts/vps/*.sh`; verify with
  `KEY=./Concierge ./scripts/vps/verify-deploy.sh` (exit 0 = repo and box agree).
- **Box:** `152.42.239.240`, release `20261108-vps`.
- **Pentest engine (nested repo, untracked here):**
  `outputs/pentest-research-engine` — its own handoff is authoritative for that project:
  `outputs/pentest-research-engine/HANDOFF.md`.
- **Model policy:** all pentest work runs on DeepSeek.

## 2. Outstanding

### Blocked / needs Jo

0. **Pukeko — one unanswered question (asked 2026-12-02).** Does "code for Pukeko" mean
   (a) authorise the pen-test engagement `outputs/pentest-research-engine/engagements/pukeko`,
   (b) mint a portal sign-in link, or (c) a codebase elsewhere? Nothing further runs until Jo
   answers. The engagement stub has an empty authorization and no scope.
1. **Prompts not visible in Bing** (fresh 2026-12-02 run after DNS recovered): all five target
   prompts absent; `site:trendibizz.com` at position 10. Root cause is naming ("AI office" vs
   "AI receptionist"), not crawling. Compare Bing Webmaster's indexed count with the 58 sitemap
   URLs; re-measure after the naming/page work.
2. **Weakest prompt: "AI receptionist for small business".** No page or title targets small
   business. Recommendation only, nothing written: one page at
   `/ai-receptionist-small-business` linked from `/ai-office`, `/pricing`,
   `/virtual-receptionist`. Needs approval before build.
3. **Parity proof run.** Both provider paths exist and are tested offline: web voice
   (`test_web_voice_openai.py`) and text/email (`test_llm_provider_parity.py`; every text and
   email path goes through `llm.py`). Still needed: `api/tests/voice_ab_harness.py --live`
   once Jo supplies the OpenAI key and approves the spend, plus a real browser microphone test
   by Jo. Keep Gemini working; the Rust shell stays Gemini-only.
4. **Hero "no extension" fix** and the Mobile Studio layout recheck, first-run tour
   `localStorage`, and real iPhone screenshots (from 2026-11-28b session).
5. **Stale docs/code:** `QA/verification/WORKFLOW_STATUS_2026-11-10.md` still says Grok is
   live; the old Grok demo in `concierge-stack/agent` is still present (Jo has not asked for
   deletion).
6. **Untracked session handoffs.** 15 `SESSION_HANDOFF_*.md` files sit untracked at the repo
   root. Agree a home (`docs/archive/`) before committing or deleting them. Nobody has claimed
   them.
7. **Something writes news directly to the box.** On 2026-12-02 a Bordeaux article and its
   index/RSS/sitemap rows were edited on production (`news/index.html.bak-20261202-082547`),
   bypassing the repo and the SEO gate. Recovered in `1d81a2b`, but the writer is still
   unidentified: find it and route it through `deploy-site.sh` before it ships unreviewed
   content or red-gates a deploy again.

### Pentest engine (summary — full list in its own handoff)

8. Copy `outputs/bughunter-integration-report.md` to
   `~/Reports/bughunter-integration/report.md` when outside the sandbox.
9. Decide the upstream hunt LLM provider; `engine/agent.py` (`claude -p`) is deliberately
   unwired. Add a local provider deliberately, never Anthropic as a side effect.
10. Push/PR `bughunter-integration` (now `c340ab5c`); review `artex-integration`; open the
    BugHunter and ARTEX tabs once. `trendi-self` authorization expired **2026-11-24** but the
    window is no longer enforced.
11. 51 of 51 catalogue tools ready; 20 optional manual tools not installed, Hydra blocked by
    the old shim, GhostStrats Windows release still Windows-box-only. Full list and the
    2026-11-30 proofs: `outputs/pentest-research-engine/HANDOFF.md`.
12. GhostStrats Windows release: test only on a dedicated Windows 10/11 box inside a signed
    engagement, after reviewing the unsigned binary.

## 3. Done 2026-12-02

- **DNS/GEO blocker cleared.** DNS resolves again (Tailscale resolver up); `geo-daily.py`
  succeeded: 57 URLs at run time (58 after the news article), 0 failing, all changed pages
  pinged (IndexNow 200), Bing `site:` at position 10, five prompts absent. Report:
  `QA/verification/geo-daily/2026-12-02.md` (gitignored). The 2026-11-25…12-01 runs were
  FAILED with no measurement.
- **Hermes iMessage spam fixed.** Completion-only trigger + content/run-key dedupe live; tests
  `tools/hermes/test-notify.sh`; proof `QA/verification/2026-12-02-hermes-notify-dedupe.md`.
- **T3 provider start diagnosed.** The ACP driver refuses inline images; keep DeepSeek and do
  not attach inline images on `deepseekHarness` threads. Runbook `docs/T3_PROVIDER_START.md`;
  proof `QA/verification/2026-12-02-t3-provider-start.md`. Model provider unchanged.
- **OpenAI web voice barge-in fixed.** `interrupt()` truncated a finished item, so every later
  barge-in showed "Voice hit a problem."; benign truncate/cancel errors now ignored. Tests and
  mutation checks in `QA/verification/2026-12-02-openai-web-voice-barge-in.md`; deployed and
  live on `chat.trendibizz.com/widget.js`.
- **Box-only news/Caddy drift recovered.** Bordeaux article, news index/RSS/sitemap and the
  `/api/v1/social-media/*` chat route brought into the repo; the article title/description
  were fixed for the SEO gate; sitemap and search index regenerated. `deploy-site.sh` and
  `verify-deploy.sh` both ended **OK, exit 0**.
  Proof: `QA/verification/2026-12-02-box-drift-news-caddy.md`.

## 4. Next action

Ask Jo the Pukeko question (item 0) and, while waiting, get the two answers item 3 needs
(OpenAI key + spend approval, and a real mic test). If Jo has not answered, do item 2 only
after approval, or item 4 (hero/mobile), which needs no network admin.
