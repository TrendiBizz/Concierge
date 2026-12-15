# Optional add-on intake

The supplied React and Express design was adapted to the static site and FastAPI. The public catalog omits internal setup steps. Enquiries retain the validated pending manifest in the message column after the original text. Operator notifications include the summary. No entitlement, payment or service activation occurs.

Run tests/test_addon_intake.py, tests/test_site_enquiry.py and tests/test_addons.py with the repository test database from api. All 25 passed. The SEO checker passed for 79 pages. Local Chrome at 390px with intercepted network requests verified 22 Concierge options, selection carryover to setup, 15 SEO options and both POST payloads. No real enquiry or live delivery tested. Check offer wording and provider readiness before release.

## Public menus and consent validation

Added /concierge/add-ons and /seo/add-ons, registered both in search, sitemap and widget inventory, and routed both catalogs and POST /api/onboarding/addons through the website proxy. The public pages send only selected IDs and the business type through session storage. Intake and consents are collected in the corresponding setup form. No new provider is activated.

The original enquiry handler flattened the selection model before validation. The HTTP regression test now covers the actual route, including rejection of false consent without a second insert. The API tests omit each required field in turn and replace each checkbox with false to verify rejection.

Run node scripts/verify-addons.mjs with the API virtual environment available. Chrome at 390px exercised both drawers, filtering, individual and complete selections (22 and 15), form validation and the real FastAPI handlers via TestClient with mock persistence and notifications. All 81 pages passed the SEO check. Search index and proxy contract passed. The first full suite exposed seven site integration failures. After repair the rerun passed 2,260 tests with 19 skips.
