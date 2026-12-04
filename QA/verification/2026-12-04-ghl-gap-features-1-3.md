# 2026-12-04 GHL gap features 1-3
Cause: gap audit (docs/GHL_GAP_AUDIT_2026-12-04.md). Fix: contact tags + bulk tag + tag filter + saved views (`/owner/contacts/bulk-tags`, `/owner/contacts/tags`, `/owner/saved-views`); inbox search, starred (`/owner/starred`), needs-reply filter; recurring invoices (`invoice_schedules`, `/owner/invoices/{id}/repeat`, hourly worker, no burst after missed periods, stops at max_runs, per-business isolation).
Proof: tests/test_contact_tags_views.py (2), tests/test_recurring_invoices.py (2), mutation (burst guard removed) fails the test. Full suite 2079 expected.
Not done: coupons, review reply AI/widget, social recurring, workflows, forms, call tracking, custom fields, round-robin assign. Recurring copies are created only; nothing is emailed/texted automatically.
Note: earlier `tsc --noEmit` checked nothing; real check is `tsc -p tsconfig.app.json --noEmit` (build uses tsc -b).
