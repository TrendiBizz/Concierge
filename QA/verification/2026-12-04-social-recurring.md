# Recurring social posts (GHL gap item 5), 2026-12-04
- Gap: no way to repeat a post (weekly tip etc.).
- Change: `social_series` table; `/owner/social/series` (list/create/stop/delete); worker step `recurring.run_due_series` in the social scheduler loop; "Repeating posts" card on the Social page.
- Safety: each due date makes ONE DRAFT only (owner still approves via the existing flow, so pause/test-block/daily-cap failsafes still apply); runs even when live publishing is off because it only drafts. Date moves before the draft is made (a crash skips a post, never duplicates). Missed stretch = one draft, not a burst. Disconnected account = no draft, event `series.draft_failed`, series kept.
- Proof: api/tests/test_social_series.py (validation, one draft per due date, max_runs stop, no burst, disconnected account, tenant isolation, viewer 403). Mutation: removing the catch-up loop fails the test.
- Not done: per-post images/media on a series; posting at a time of day (draft appears when worker runs on the due date).
