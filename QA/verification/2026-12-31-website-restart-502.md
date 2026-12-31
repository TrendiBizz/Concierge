# 2026-12-31: 502 during website restart

**Cause.** `deploy-site.sh` restarts the `website` container. Caddy's `reverse_proxy website:8080` had no retry, so requests during the restart got 502. Bing Webmaster reported 7 5xx on 2026-12-30 (4 deploys that UTC day). A bingbot-UA probe (0.2s interval) during a deploy on 2026-12-31 got 599x200 + 1x502 at 12:57:10 NZDT, and the gateway access log showed that 502 for /news.

**Fix.** `lb_try_duration 10s` / `lb_try_interval 250ms` on the website proxy (same as the API routes). Test: `api/tests/test_caddy_website_retry.py` (mutation-checked: fails without the block).

**Proof after fix.** See the probe result below.

Probe after fix (2026-12-31, same bingbot-UA probe on /news at 0.2s, 140s window spanning a full `deploy-site.sh` run of d192f647 that restarted `trendi-website-1`): **562x200, 0x502**. Before the fix the same probe got 1x502 out of 600.
