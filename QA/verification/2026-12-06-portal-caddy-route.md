# Customer portal 404 on the apex (2026-12-06)
- Cause: Caddy matchers (apex @studioapp, concierge @owner) did not list /portal/*; `/portal/<slug>` hit the static site 404.
- Fix: add `/portal/*` to both lists in scripts/vps/Caddyfile. Test: api/tests/test_caddy_portal_route.py (mutation-checked: fails without the path).
- Proof: see curl results appended after sync-tooling.
