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
  `outputs/pentest-research-engine` — its own handoff is the authoritative list for that
  project: `outputs/pentest-research-engine/HANDOFF.md`.
- **Model policy:** all pentest work runs on DeepSeek.

## 2. Outstanding

### Blocked / needs Jo

0. **Pukeko — one unanswered question (asked 2026-12-02).** Does "code for Pukeko" mean
   (a) authorise the pen-test engagement `outputs/pentest-research-engine/engagements/pukeko`,
   (b) mint a portal sign-in link, or (c) a codebase elsewhere? Nothing further runs until Jo
   answers. The engagement stub has an empty authorization and no scope.
1. **DNS is unavailable on this Mac**, which blocks every GEO measurement.
   `scutil --dns` reports no configuration; `networksetup` needs admin. Fix at the
   keyboard: `networksetup -setdnsservers Wi-Fi 1.1.1.1 8.8.8.8`, then
   `python3 scripts/seo/geo-daily.py`. Until then every run writes only a FAILED report.
2. **Prompts not visible in Bing** (last good run 2026-11-24): all five target prompts
   absent, `site:trendibizz.com` at position 10. Root cause is naming ("AI office" vs
   "AI receptionist"), not crawling. Re-measure once DNS is back; compare Bing Webmaster
   indexed count with the 56 sitemap URLs.
3. **Weakest prompt: "AI receptionist for small business".** No page or title targets
   small business. Recommendation only, nothing written: one page at
   `/ai-receptionist-small-business` linked from `/ai-office`, `/pricing`,
   `/virtual-receptionist`. Needs approval before build.

### Done 2026-12-02

- **Hermes iMessage spam fixed.** `~/.hermes/profiles/chief/scripts/report-notifier.sh` now
  triggers only on a dated report with a terminal `Status:`, never `latest.md`; the live
  install matches `tools/hermes/`. `hermes-notify` now content/run-key dedupes (6 h, locked)
  and has `--dry-run`. Tests send no real SMS. Proof:
  `QA/verification/2026-12-02-hermes-notify-dedupe.md`. Confirmed live at the 08:30 tick:
  one job wrote dated + `latest.md`, and exactly one push went out.
- **T3 provider start diagnosed.** Not memory and not the 2.7 MB session: the real error is
  `ACP driver did not negotiate image prompt support`. Every failure (4/4) had an inline
  image; no success did (0/17). Keep DeepSeek; do not attach inline images on
  `deepseekHarness` threads. Capture with `scripts/dev/t3-last-provider-error.py`; runbook
  `docs/T3_PROVIDER_START.md`; proof `QA/verification/2026-12-02-t3-provider-start.md`.
  Upstream: T3 fails the turn instead of rejecting the image. Model provider unchanged.

### Open work in this repo

4. **Browser voice parity (OpenAI).** `api/app/voice.py` mints Gemini ephemeral tokens
   and the browser connects direct to Gemini. Add the OpenAI path: server mints an
   ephemeral client secret (`POST /v1/realtime/client_secrets`), browser uses WebRTC or
   WS, provider switch `WEB_VOICE_PROVIDER` (default `gemini`), identical tool set and
   tenant locking (`voice.build_session`, `tools.voice_tools`, flat tools →
   OpenAI function tools in `voice_openai.py`). Keep the flood limits.
5. **Text chat + email parity.** Both go through `api/app/llm.py` (OpenAI-compatible,
   default `gemini-3.8-flash`, `LLM_FALLBACK_*`). Parity means same prompts, tools, RAG
   and CRM capture per provider; `LLM_BASE_URL`/`LLM_API_KEY` must be able to point at
   OpenAI for testing. Add tests proving identical tool/prompt behaviour per provider.
6. **Parity proof run.** Run the existing suites plus the new tests, then the harness
   `--live` once Jo supplies the key and approves the spend. Update the QA record. Keep
   Gemini fully working; the Rust shell stays Gemini-only. Browser/voice needs a real
   microphone test by Jo.
7. **Hero "no extension" fix** and the Mobile Studio layout recheck, first-run tour
   `localStorage`, and real iPhone screenshots (from 2026-11-28b session).
8. **Stale docs/code:** `QA/verification/WORKFLOW_STATUS_2026-11-10.md` still says Grok is
   live; the old Grok demo in `concierge-stack/agent` is still present (Jo has not asked
   for deletion).
9. **Untracked session handoffs.** 15 `SESSION_HANDOFF_*.md` files sit untracked at the
   repo root. Agree a home (`docs/archive/`) before committing or deleting them. Nobody
   has claimed them.

### Pentest engine (summary — full list in its own handoff)

10. Copy `outputs/bughunter-integration-report.md` to
    `~/Reports/bughunter-integration/report.md` when outside the sandbox.
11. Decide the upstream hunt LLM provider; `engine/agent.py` (`claude -p`) is deliberately
    unwired. Add a local provider deliberately, never Anthropic as a side effect.
12. Push/PR `bughunter-integration` (now `c340ab5c`); review `artex-integration`; open the
    BugHunter and ARTEX tabs once in a browser. `trendi-self` authorization expired
    **2026-11-24**.
13. **Done 2026-11-30:** one umbrella, six collections, no tiers — `GET /api/umbrella`
    maps 6 layers, 8 entry points, 12 test families and 52 tools grouped offensive (12),
    web/API (14), network/TLS (6), OSINT (10), code (5), binary (5); `POST
    /api/umbrella/run` is the single run entry point. Any tool can run from any
    engagement; the only precondition is the "I am using an offensive tool" acknowledgement
    per run. Supervision is reported, not enforced as a tier: GhostStrats launch needs the
    same box, every entry carries a supervision mode, and ARTEX control is `pause` only.
    Engagement date windows no longer expire — `window` is reported (current /
    not_started / ended) and never enforced, so `trendi-self` (ended 2026-11-24) runs
    again; the document hash, actions, scope and canary still verify.
    All 19 automated tools are installed and unblocked; 5 of the 8 OSINT entries are
    installed user-owned, and `POST /api/osint/plan` returns a command for any subject with
    an advisory `in_scope` flag. The Tools tab reads the same catalogue (51 tools, 43
    ready, 51 of 51) instead of a second inventory. Burp and Caido are gone (mitmproxy
    replaces them), BloodHound.py and instaloader replace their uninstallable
    counterparts, and everything except Metasploit is installed user-owned. Proof:
    `outputs/pentest-research-engine/docs/verification/2026-11-30-collections.md`.
    Remaining there: 20 manual tools not installed (optional), Hydra blocked by the old
    shim, GhostStrats Windows release still Windows-box-only.
14. GhostStrats Windows release is local-catalogue-only: test only on a dedicated Windows 10/11 box
    inside a signed engagement, after reviewing the unsigned binary.

## 3. Next action

Ask Jo the Pukeko question (item 0) and do nothing under that engagement until answered.
While waiting, pick up item 4 (OpenAI browser-voice path), which needs no network admin.
Keep item 1 (DNS) at the top of the blocked list.
