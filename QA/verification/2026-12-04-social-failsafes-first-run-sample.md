# 2026-12-04 Social failsafes + first-run sample data

## Cause (gaps found reading api/app/social/*)
- Only a global publish switch existed: no per-business kill switch, no daily cap.
- test-*/demo-* businesses could post live if accounts were ever connected.
- A far-overdue scheduled post (server down) would publish late; a crash in one post left it in `publishing` and could stop the batch; `publish-now` crash left `publishing` forever.
- Sample-data social posts (status `scheduled`, approved) would have published to a real owner's accounts once sample data reached real businesses.

## Fix
- `store.publish_block_reason`: test-/demo- slug, `rules.paused`, daily cap (default 20 / 24h, `rules.daily_limit`). Applied in scheduler and publish-now. Dry runs unaffected.
- `POST /owner/social/pause` (owner role) + Engage.tsx pause/resume button and "Posting blocked" badge; `/owner/social/status` returns `publish_blocked_reason`.
- `expire_missed_posts` (>24h late => failed, visible), `park_stuck_publishing` (>10 min => failed, no auto resend), per-post crash guard in run_due and publish_post_now.
- `id NOT LIKE 'demo-%'` in claim_due_posts and approve_and_claim_now.
- First-run: `POST /owner/sample-data` (owner role, refused once a real enquiry exists) + SampleDataPanel on the "STEP 1" screen with dashed SAMPLE DATA label, embedded dashboard, Clear button.

## Proof
- api/tests/test_social_failsafes.py (8) + test_demo_data.py owner test. Mutations: removing the block check fails 3; removing the demo-id guard fails the sample-post test. Full suite 2075 passed.
- Found by test: loop `continue` bug in refactor (already-posted account skipped whole post); fixed, covered by double-post test.

## Not verified
- No real network posting (by rule). Per-network publish flags and live_publishing remain off on the box until Jo enables.
