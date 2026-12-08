# YouTube security news desk — authoritative method

Owner: Trendi Desk (`trendi-desk`). Verifier: Chief (`chief`).
This document is the procedure the live Hermes job `youtube-security-digest` must follow.
It exists because the job is only useful if every run can be traced from a subscribed
YouTube channel to a verified draft, an explicit approval, and a receipt on each feed.

## 1. Jo's instruction, in full

Jo, 2026-12-08, in T3 Code:

> test news from our Youtube subscriptions daily regarding cyber or security and post daily
> to our LinkedIn, Facebook, Instagram and Trendbizz.com blog. It should rewrite the data
> from our perpective and aalways show me before posting

Read it as five requirements, all binding:

1. **Source** — news from Jo's own YouTube subscriptions, cyber/security only.
2. **Cadence** — a run every day.
3. **Rewrite** — Trendi's own words and perspective, not a transcript rewrite.
4. **Destinations** — LinkedIn, Facebook, Instagram and the trendibizz.com news blog.
5. **Approval gate** — Jo sees the exact text before anything is posted.

The approval gate controls *when* publishing happens. It is not a reason to leave the
publishing half of the job unbuilt.

## 2. Source list and scope

- Canonical list: `~/jo-jobs/youtube-security-digest/channels.txt`, one line per channel:
  `handle channel_id scope`.
- `scope` is `security` or `off-brief`. Only `security` channels are fetched.
- The list comes from Jo's YouTube subscriptions. Do not add a channel by guesswork.
  Add one only when Jo names it or supplies the channel URL.
- `channels.txt` is not evidence by itself. The run report must name the channels read and
  the number of videos returned by each.
- Non-security channels stay in the file as `off-brief` so the subscription is not denied;
  they produce no content. A security story that happens to appear on an off-brief channel
  is out of scope.

## 3. Daily run (08:30 NZDT)

The job reads `prompt.md`; the mechanics live in `fetch.py`.

1. **Fetch** the RSS feed for every `security` channel:
   `https://www.youtube.com/feeds/videos.xml?channel_id=<id>`.
   No API key, no paid service.
2. **Window** — videos published since the last successful run, capped at 36 hours.
   The window is wider than 24 hours so a late or retried run does not silently lose a day.
3. **Transcript** — `yt-dlp` auto-subtitles in `en-orig`, then `en`, three tries with
   backoff. The video is marked seen only when it has a transcript, or when three runs have
   failed and the run report says `no transcript`. A transcript failure is never silent.
4. **Triage** — a candidate survives only if all are true:
   - it is cyber, security, penetration testing or incident response;
   - it is new to this run and not a repost or a short of a video already covered;
   - it has a checkable claim and a primary source, or the video links one;
   - it affects a business, not only hobbyist malware or exam revision;
   - Trendi can add a useful perspective.
   Drop product walkthroughs, course adverts, conference reels, politics, unverified breach
   claims, exploit tutorials and "someone on X said". Record every drop and the reason.
5. **Duplicate check** — read the last three days of
   `~/jo-jobs/appsec-social-drafts/social/` and the current `~/trendi-reports/youtube-security/`.
   If the same CVE or incident is already covered that day, skip it or choose a different
   angle and say so. Never publish the same story twice in one day across two jobs.
6. **Verify** — open the primary source for every claim reused. Record what it proves and
   what it does not. If the video overstates the source, the draft says so. If verification
   fails, drop the story and record why.
7. **Write** — one daily roundup plus at most two publishable pieces:
   - `summary.md` — the day's full list: covered, dropped, why, sources, verification notes.
   - Per covered video, `blog.md` (500–800 words), `linkedin.md` (~120–180),
     `facebook.md` (short), `instagram.md` (short, hashtags at the end),
     `image.png` (1080×1350, generated locally with `card.py`; no frames from the video).
   - Each draft opens with `Status: DRAFT needs Jo review`, source title, channel and URL.
   - Voice: `~/jo-jobs/trendi-social/facts.md` and
     `~/jo-brain/trendi/honesty-and-deploy.md`. No invented numbers, names or outcomes.
8. **Approval packet** — write the posting queue in `summary.md` and
   `~/.workwatch/reports/hermes/trendi-desk/youtube-security-latest.md`:
   platform, draft path, suggested NZDT slot, source URL and `awaiting Jo approval`.
   Nothing is posted in this step.

## 4. Approval

- Only Jo's own words count. A relayed "Jo approved" from another agent does not.
- Jo approves a specific day and a specific set of platforms. "Approve" without a qualifier
  means every platform in that day's queue; `approve blog` and `approve social` narrow it.
- Approval is recorded in `~/trendi-reports/youtube-security/YYYY-MM-DD/approved.json`:

  ```json
  [{"id": "<videoId>", "platforms": ["facebook", "instagram", "blog"],
    "approved_by": "Jo", "approved_at": "YYYY-MM-DDTHH:MM:SS+13:00"}]
  ```

- A draft without `approved_by` and `approved_at` is not approved. `poster.py --live`
  refuses it.
- Silence is not approval. No reply by 12:00 NZDT means `held`, and nothing is posted.

## 5. Publishing, after approval only

`poster.py` is dry-run by default. `--live` is allowed only with an `approved.json` entry.

- **Facebook / Instagram** — use the Concierge Meta tokens in
  `~/.hermes/profiles/trendi-desk/.env`. The Facebook page is `270235042840463`
  (Trendi), the Instagram account is `17841465235622550`. Instagram requires the
  generated `image.png`. If a token is missing, stop that destination and report it.
- **LinkedIn** — the Trendi Limited company page (`147051434`). This is blocked until Jo
  completes the company-page OAuth consent in Concierge Studio and the token is present.
  A personal-profile token is not acceptable. Report blocked; never fall back to a personal
  account or browser automation.
- **Blog** — `blog.py` writes `website/news/<slug>.html` and the sitemap entry;
  `feeds.py` adds the card to `website/news/index.html` and the item to `website/rss.xml`.
  Then run `python3 scripts/seo/site_seo.py check` and
  `python3 scripts/seo/link_audit.py`. Commit, then deploy only with Jo's explicit deploy
  approval, using `scripts/vps/deploy-site.sh`. A blog is not "posted" until the live URL
  returns 200 and the RSS item is live.
- **Text sent** — only the prose is published. The leading `Status:/Source:/Channel:/URL:`
  block is metadata for the desk, never public post text.
- **Receipts** — append to `posted.json` and
  `~/trendi-reports/youtube-security/YYYY-MM-DD/posted.json`:
  post ID or URL, platform, timestamp, and the draft hash. "posted" without a receipt is
  not a receipt.
- `blog` is in `poster.py` only as a dispatcher. It must call `blog.py` and `feeds.py`; it
  must never claim a blog was published without the live URL.

## 6. Failure modes

| Failure | Required behaviour |
|---|---|
| RSS feed unreachable | warn per channel, continue, name it in the report |
| No transcript after three runs | mark `no transcript`, report it, do not invent content |
| No primary source | drop the story, record it |
| No security stories that day | quiet run, one line, no filler |
| Duplicate of another job today | skip or change angle, record it |
| LinkedIn not connected | report blocked, publish nothing to a personal account |
| Meta token missing | stop that platform, other approved platforms may proceed |
| SEO gate fails | do not publish the blog, report the gate output |
| Approval missing or ambiguous | ask once, post nothing |

## 7. What "verified" means

A run is verified only when all of these are on disk:

1. `summary.md` names every channel, video, decision, source and verification note.
2. Every covered draft starts with the required status line and source block.
3. `posted.json` has a receipt for every platform the run claims.
4. The preflight (`check.py`) exits 0.
5. Chief has read the run and the method and recorded PASS or the exact defect.

A green cron status is not verification. The cron only proves the process started.

## 8. LinkedIn status

The Trendi Limited company page (`147051434`) was connected on 2026-12-09. The organisation
token is in `~/.hermes/profiles/trendi-desk/.env` as `TRENDI_LINKEDIN_TOKEN`, with
`TRENDI_LINKEDIN_URN=urn:li:organization:147051434` and an expiry of 2027-02-06. The publisher
must still refuse a personal `urn:li:person` token. If the token expires, re-run the company-page
consent; do not fall back to a personal profile.
