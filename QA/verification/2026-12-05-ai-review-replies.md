# AI review replies v2 (GHL gap 5), 2026-12-05

**Gap:** drafts existed only on request. GHL's Reviews AI replies automatically.

**Built (api/app/reviews.py, tenants.review_reply_mode, Reviews.tsx):**
- Mode per business (owner only): `manual` (default, as before), `draft` (every new review gets an AI draft, left pending), `auto_positive` (4-5 star reviews whose reply was written by the model and contains no offer/promise/`$` are approved for the website widget).
- Reviews of 3 stars or less always raise an owner alert and a to-do, whatever the mode, and are never auto-approved.
- Auto mode refuses canned template text (model down) and any reply containing refund/compensation/discount/free/guarantee/voucher/%/$ words; those stay pending for the owner.
- `POST /owner/reviews/draft-pending` drafts all reviews that have none (max 20). All model calls go through `llm.py`.
- Nothing is ever posted to Google/Facebook. "Approved" only means the reply may show beside the review on the owner's website widget.

**Proof:** `api/tests/test_review_auto.py` (real Postgres, fake model): each mode, offers held, template held, low rating alert + one task, owner-only setting, tenant isolation. Mutation check: letting offers/templates auto-publish and removing the low-rating alert made the test fail; restored. Existing `test_reviews.py` still passes.

**Not done:** Google review import is still the existing manual/`gbp_reviews_enabled` path; posting replies to Google is not built (needs Google API approval). The prohibited-word list is English only.
