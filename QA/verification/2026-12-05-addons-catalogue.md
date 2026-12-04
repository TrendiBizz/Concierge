# Add-ons catalogue (GHL gap 8b), 2026-12-05

**Gap:** GHL charges extra for AI Employee, branded client portal, dedicated email IP, HIPAA, online listings, premium prospecting, premium support, SEO, WhatsApp, white-label mobile app, hosting and domain purchasing. We had no catalogue, no per-business switch, and no honest statement of what exists.

**Built:** `api/app/addons.py`, table `tenant_addons`, portal tab Add-ons, help article. All 12 listed with how each is provisioned (`included` / `operator` / `purchase`) and an honest build status:
- built: AI Employee (included), WhatsApp, Premium support (staffing decision is Jo's).
- partial: Branded client portal, Online listings, SEO (what is missing is written on the card).
- NOT built, all of which cost real money or need a third party: Dedicated email IP, HIPAA, Premium prospecting, White-label mobile app, Hosting, Domain purchasing. Owners cannot request these; the page says "not built yet".
- Owner can request a ready add-on; an operator switches it on (`/admin/tenants/{slug}/addons/{key}/enable`). A `purchase` add-on cannot be enabled without `approved_by` naming who approved the spend. **This module never buys, charges or signs anything**; the response says `charged: false`.
- `ADDONS_ENFORCED` (default false): when true, WhatsApp outbound requires the switch (402 otherwise). Off means nothing changes for any business today.

**Decisions for Jo:** prices; whether to turn `ADDONS_ENFORCED` on and for which features; whether to build any of the six not-built items (each needs spend: dedicated IP, HIPAA audit, prospecting data, app-store accounts, hosting, registrar).

**Proof:** `api/tests/test_addons.py`: catalogue complete (12 names, nothing that costs money claimed as available), request/enable lifecycle, spend approval required, enforcement default off then on (402 until enabled), tenant isolation, editor blocked, admin endpoints need the admin token. Mutation check: disabling enforcement and the approval check failed the test; restored.
