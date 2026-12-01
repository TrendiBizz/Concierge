# LinkedIn: the company page is not connected, and personal posts cannot be re-authored

**Date:** 2026-12-02
**Area:** social publishing / LinkedIn
**Code:** no change needed; `linkedin_organization` OAuth and publisher already exist.

## What is true now

- Jo created a new Trendi company page, id **147051434**.
- The dedicated organisation OAuth app is configured and publishing is enabled. No
  `linkedin_organization` row exists in `social_accounts`, so **the page is not connected**.
- Connected LinkedIn accounts are personal only:
  - `trendi-oauth-staging` → Jo van der Burgh (`MVaoPxLzg9`), scopes `openid profile`
  - `pukeko-construction` → Conrad Schiess (`wBMfNZ4KQ1`), scopes `openid profile`
  Both lack `w_member_social`, so neither can post even if the policy allowed it.
- Hermes's 2026-12-02 browser check returned `login:false`; it generated an organisation consent
  URL but never completed it (state TTL 10 minutes). **Hermes did not update the page.**
- The new page cannot be checked without a LinkedIn login: `https://www.linkedin.com/company/147051434/`
  redirects to `/uas/login`.

## What was done

- Documented the one-time connect path and the constraints in `docs/SOCIAL_LINKEDIN.md`.
- Confirmed the pipeline has published **no** LinkedIn posts: `social_posts` has no published
  `linkedin` result; the only LinkedIn row is one draft under `trendi-oauth-staging`.
- Confirmed LinkedIn has no API to change a post's author. "Move" = repost as the page and
  optionally delete the personal original; reactions and comments do not transfer.
- Personal posts cannot be enumerated with the current token (no `r_member_social`), and deleting
  them needs `w_member_social`. Jo must supply the post URLs and approve deletion.

## Next step (needs Jo)

1. Sign into LinkedIn, open `https://concierge.trendibizz.com/studio/` → **Social accounts and
   drafts**, click **Connect LinkedIn company Pages**, approve page 147051434. The Studio tab
   exchanges the code; the callback page cannot.
2. Verify `social_accounts` has `network='linkedin_organization'`, `external_id='urn:li:organization:147051434'`.
3. Publish the pending Bordeaux draft at
   `~/jo-jobs/trendi-blog/drafts/2026-12-01-chu-bordeaux-linkedin.md`.
4. For the personal posts: supply the post URLs (or sign the browser in so they can be read) and
   say whether the originals should be deleted after the page copies are live.
