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
1. **Prompts not visible in Bing** (fresh 2026-12-02 run): all five target prompts absent;
   `site:trendibizz.com` at position 10. Root cause is naming ("AI office" vs "AI receptionist"),
   not crawling. Compare Bing Webmaster's indexed count with the 58 sitemap URLs; re-measure after
   the naming/page work.
2. **Weakest prompt: "AI receptionist for small business".** No page or title targets small
   business. Recommendation only: one page at `/ai-receptionist-small-business` linked from
   `/ai-office`, `/pricing`, `/virtual-receptionist`. Needs approval before build.
3. **LinkedIn: merge `trendi-nz` into Trendi Limited (in progress).** Both pages confirmed:
   `147051434` = **Trendi Limited** (Jo is Super Admin) and `146891966` = **Trendi** (10
   followers, Jo is Super Admin). The 10 `trendi-nz` posts are already re-published on the
   retained page and exact-match verified
   (`QA/verification/2026-12-02-trendi-nz-posts-moved.md`). A live **Company Page** support chat
   is open with Preetham Kumar S; he has the retain/retire org IDs and is processing the merge.
   Case number pending. The names differ (`Trendi` vs `Trendi Limited`); the request explains both
   are TRENDI LIMITED (NZ company 9161240). **Do not use `/help/linkedin/ask/mda`** — it is the
   member-account merge form. The org account is still not connected in Studio; connect it for API
   publishing, then publish the Bordeaux draft at
   `~/jo-jobs/trendi-blog/drafts/2026-12-01-chu-bordeaux-linkedin.md`.
4. **Move personal Trendi posts to the page.** LinkedIn has no API to change a post's author;
   "move" = repost as the page + optionally delete the original (reactions/comments do not
   transfer). The pipeline published no LinkedIn posts, and the personal token has only
   `openid profile` (no `w_member_social`/`r_member_social`). Jo must supply the post URLs (or
   sign the browser in) and say whether the originals should be deleted. The 10 `trendi-nz` page
   posts are done.
5. **Voice live proof.** Both protocols now pass a live handshake (OpenAI client secret +
   `session.created`/`session.updated`; Gemini auth token + `setupComplete`). Still needed: a real
   browser microphone conversation by Jo, and `api/tests/voice_ab_harness.py --live` once Jo
   approves the spend. Text/email parity is covered by `test_llm_provider_parity.py`. The Rust
   shell stays Gemini-only.
6. **Hero "no extension" fix** and the Mobile Studio layout recheck, first-run tour
   `localStorage`, and real iPhone screenshots (from 2026-11-28b session).
7. **Stale docs/code:** `QA/verification/WORKFLOW_STATUS_2026-11-10.md` still says Grok is live;
   the old Grok demo in `concierge-stack/agent` is still present (Jo has not asked for deletion).
8. **Untracked session handoffs.** 15 `SESSION_HANDOFF_*.md` files sit untracked at the repo root.
   Agree a home (`docs/archive/`) before committing or deleting them. Nobody has claimed them.
9. **Something writes news directly to the box.** On 2026-12-02 a Bordeaux article and its
   index/RSS/sitemap rows were edited on production (`news/index.html.bak-20261202-082547`),
   bypassing the repo and the SEO gate. Recovered in `1d81a2b`; the writer is still unidentified.

### Pentest engine (summary — full list in its own handoff)

10. Copy `outputs/bughunter-integration-report.md` to
    `~/Reports/bughunter-integration/report.md` when outside the sandbox.
11. Decide the upstream hunt LLM provider; `engine/agent.py` (`claude -p`) is deliberately
    unwired. Add a local provider deliberately, never Anthropic as a side effect.
12. Push/PR `bughunter-integration` (now `c340ab5c`); review `artex-integration`; open the
    BugHunter and ARTEX tabs once. `trendi-self` authorization expired **2026-11-24** but the
    window is no longer enforced.
13. 51 of 51 catalogue tools ready; 20 optional manual tools not installed, Hydra blocked by the
    old shim, GhostStrats Windows release still Windows-box-only. Full list and the 2026-11-30
    proofs: `outputs/pentest-research-engine/HANDOFF.md`.
14. GhostStrats Windows release: test only on a dedicated Windows 10/11 box inside a signed
    engagement, after reviewing the unsigned binary.

## 3. Done

### 2026-12-04

- **Studio:** `trendibizz.com/studio` (build `BjkFKab_`, `e568a15`); `verify-deploy.sh`
  exit 0, `/studio` 200. Detail: `outputs/SESSION_HANDOFF_2026-12-04g.md`.
- **Quick Setup called three missing routes** (buttons were dead live); now uses
  `brand-suggestion`, `PATCH /owner/onboarding/profile`, `media/brand`,
  `knowledge/import-website`, checked by method+path. Proof:
  `QA/verification/2026-12-04-studio-quick-setup-real-endpoints.md`.
- **Hermes/T3: Antigravity off** — main `gemini-3-flash-preview`, `agy` disabled, T3 fallback
  DeepSeek, vision Gemini. Proof: `QA/verification/2026-12-04-hermes-vision-gemini.md`.
- **agy ACP image drop fixed:** `session/prompt` sends image blocks now; test 9 passed,
  mutation red (`78e956963c`).
- **Chief new chat verified** on `deepseek-flash` (text + image); the old 1057-message
  `local-89804080…` is poisoned — use a new session.
- **Update had reverted two fixes** (`_aoutcome` sync tolerance, 128 MiB uploads); restored
  (`2b1fccc83c`), durable on branch `jo-local` (updater merges, not resets).
- **Studio first screen:** Setup opens when a business needs it; Home leads with a server-checked
  Start here checklist; the brand header no longer clips. Build `BmabN6nm`.
  Proof: `QA/verification/2026-12-04-studio-first-screen-and-header.md`.
- **`test-db.sh`** no longer fails when the test port is served:
  `QA/verification/2026-12-04-test-db-idempotent.md`.

### 2026-12-02

- Ten `trendi-nz` posts re-published on Trendi Limited, exact-match verified —
  `QA/verification/2026-12-02-trendi-nz-posts-moved.md`.
- DNS/GEO cleared: 57 URLs, 0 failing, IndexNow 200, Bing `site:` position 10, five prompts absent.
- Voice vendor-neutral (`WEB_VOICE_PROVIDER=auto`), live OpenAI + Gemini handshakes —
  `QA/verification/2026-12-02-vendor-neutral-voice.md`, guide `docs/VOICE_PROVIDERS.md`.
- OpenAI web voice barge-in fixed — `QA/verification/2026-12-02-openai-web-voice-barge-in.md`.
- Box-only news/Caddy drift recovered — `QA/verification/2026-12-02-box-drift-news-caddy.md`.
- Hermes/T3: completion-only notify dedupe live —
  `QA/verification/2026-12-02-hermes-notify-dedupe.md`.

## 4. Next action

Jo: open a **new** Chief chat (the old one is poisoned) and restart T3 Code once so it re-reads
the disabled Antigravity provider. Then sign into LinkedIn and connect page 147051434 (item 3)
and publish the Bordeaux draft. Still waiting on Pukeko (item 0) and the voice mic test + spend
approval (item 5). If Jo is away, item 6 (hero/mobile) needs no accounts.
