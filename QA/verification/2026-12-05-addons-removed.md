# 2026-12-05 Add-ons: six not-built items removed
**Order (Jo):** remove dedicated_email_ip, hipaa, premium_prospecting, white_label_app, hosting, domain_purchasing from the catalogue. Customers use their own email infrastructure and domains (email_domain.py connect-existing path).
**Change:** `api/app/addons.py` CATALOGUE now 6 items (ai_employee, whatsapp, branded_portal, online_listings, seo, premium_support). Rows already in `tenant_addons` for removed keys are ignored (onboarding filters `k in CATALOGUE`).
**Tests:** `test_addons.py` expects 6 names, none of the removed keys, no `not_built` item; the not-built guard is still tested by faking one item.
**Mutation check:** re-adding one removed key to CATALOGUE fails `test_catalogue_is_complete_and_honest`.
