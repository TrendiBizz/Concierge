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

### Agent ops follow-ups

- Agent runs are leased in Postgres (300 s, heartbeat every round); a hard crash delays another
  worker by up to 300 s. Routines use a compare-and-set claim. Five interrupted attempts fail a run.
- Research searches DuckDuckGo's no-JS page (no key, no paid API); it can rate-limit. Quote checking
  proves the page says it, not that the claim is true.
- Undo covers AI-created to-dos, job fields/status and enquiry fields/status. Photos, sends and
  invoices are not reversed.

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
8. **Untracked session handoffs.** 15 `SESSION_HANDOFF_*.md` at repo root; agree a home before commit/delete.
9. **Something writes news directly to the box.** On 2026-12-02 a Bordeaux article and its
   index/RSS/sitemap rows were edited on production, bypassing the repo and SEO gate;
   recovered in `1d81a2b`, writer still unidentified.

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

Studio first-screen, Quick Setup routes, T3 image prompts, DeepSeek-only picker; QA `2026-12-04-*.md`.

### 2026-12-06

- CRM roadmap items 1-9 (CRM source of truth, jobs, portal, Xero/QuickBooks, widgets, starter packs,
  surveys, agency, rough edges) deployed from branch `t3/complete-crm-roadmap` (API + Studio, no
  migration). Caddy now proxies `/portal/*` (was 404). QA: `QA/verification/2026-12-06-*.md`.
  Merged to `main`. No live Xero/QuickBooks calls (fakes only).

### 2026-12-09

- YouTube security digest method + code fixed (source gate, transcript retries, approval-to-feed
  path, receipts). Chief verified PASS. QA: `QA/verification/2026-12-09-youtube-security-digest.md`.
  First live run under the new prompt is 2026-12-10 08:30; LinkedIn still blocked on OAuth.

### 2026-12-07

- Agent ops shipped from `feat/agent-runtime-routines-research` (`41ee4c00`, merged to `main`):
  durable AI runs, routines, quote-checked research and undo for AI to-dos. Deployed; verify exit 0,
  seo-gate PASS. Suite **2234 passed, 19 skipped**. QA: `QA/verification/2026-12-07-agent-*.md`, `-routines.md`, `-research-verified.md`, `-undo-trust.md`.
- Full suite green on `ef8e68d`: 2221 passed, 19 skipped, 179 s; old "hang" was `/tmp` PG cleanup.
- Merged `ef8e68d` (Studio router, transitions, skeleton, idle prefetch) into `main` (`8367c01`), pushed; Studio deployed.
- `verify-deploy.sh` exit 0 (`OK: repo and box agree`); `seo-gate.sh` `PASS=22 FAIL=0`,
  `GATE RESULT: PASS`.
- Proof: `QA/verification/2026-12-07-crm-roadmap-deploy.md`.

## 4. Next action

Check the 2026-12-10 08:30 YouTube digest with `python3 tools/hermes/youtube-security-digest/check.py`
and read `~/.workwatch/reports/hermes/trendi-desk/youtube-security-latest.md`.
Then open Studio -> **AI runs**, start a General run and check the steps + result.
Then create one **Routine** (weekly to-do) and confirm it appears with a next-run time. The first
LLM run is unproven: tests use a fake model. Still waiting on Pukeko (item 0),
the voice mic test + spend approval (item 5), and the LinkedIn page connection (item 3).
