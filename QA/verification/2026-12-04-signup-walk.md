# New-signup walk, end to end (2026-12-04)

**How:** local API on a scratch database, Studio served by Vite with a proxy, real browser. Tenant created through the admin API, owner invited,
invite link opened exactly as an owner would (`/studio#invite=...`), then phone-first page -> Quick Setup -> Save & Launch -> Home, then every one of the 27 menu screens opened on the empty tenant (JS errors and failed requests captured), then the Help centre.

**Broke, fixed, proved:**
1. Invite page hung on "Signing you in..." forever when the request failed or the effect re-ran (result ignored after cleanup). Now always finishes. Test: `test_invite_page_finishes_sign_in_even_if_its_effect_reruns`.
2. Quick Setup read `website` / `owner_notify_email` / `owner_notify_phone` but the server sends `site_url` / `notify_email` / `notify_phone`: the page never prefilled, and Save & Launch then **overwrote the stored website with blank** (a customer's checkout website was lost, which also made "identity" fail). Fixed names; an empty box never overwrites.
3. Quick Setup sent `launch: true`; the server field is `launched`. So `launched_at` was never set and the server's "add knowledge before launch" gate never ran. Now sends `launched: true`; a 409 shows "Saved. Before you launch, add: knowledge ... Then come back and press Save & Launch." instead of a failure. Browser-verified both paths (no knowledge -> message; knowledge present -> Home, launched_at set, site_url kept).
Tests: `api/tests/test_portal_contract.py` (mutation: `launched` -> `launch` failed the test).

**Checked fine:** all 27 screens render on a fresh tenant with no JS errors; Help centre opens, searches, shows the live checklist; 503s seen locally are features switched off on the scratch server (social, email drafts) and the pages degrade without crashing.
**Findings not changed:** `SetupAssistant.tsx` and `FirstRunTour.tsx` are unmounted (the assistant was removed on purpose in 0c11ff2, Quick Setup is the path); no real website or email could be reached from the sandbox, so website import, brand suggestion, embeddings and live channel tests were not exercised.
