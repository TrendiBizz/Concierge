# End-of-call alert: summary first (2026-12-23, replaces PR #22)

- **Cause:** the alert held only the transcript, although `call_insights` already wrote a summary later for Studio. A call with no words reached the owner ten minutes later as "Inbound telephone enquiry", and the same blank text was pushed to devices as the call started.
- **Why not merge #22:** main has since gained one alert per enquiry (`enquiry_alerts`). #22 wrote its own alerts and waited up to 30 seconds for the model inside `finish`, but the voice shell gives up after 10 seconds. The missing parts were rebuilt on main's engine.
- **Fix:** `finish` saves the call and queues the full transcript, then adds the summary while the alert waits its normal 45 seconds. A slow or failed model costs only the summary. A silent call says "Missed call, no message left."
- **Left out of #22:** splitting long texts into up to ten SMS parts, because the rule is now one alert. A long text keeps the summary, the start of the transcript, a Studio link and the recording link.
- **Proof:** `api/tests/test_owner_call_alert.py` (real Postgres). Removing the summary, the missed-call wording, the push hold or the markup removal each fails it. Full suite 2297 passed, 19 skipped.
- **Not proven:** no real phone call was placed. That needs Jo.

## PR #122 after deploy (form example text)

`8ad3f1e0` deployed: `verify-deploy.sh` exit 0, `GATE RESULT: PASS`, 97 of 97 sitemap URLs 200. On the live `/try-concierge` page all three placeholders compute to `rgb(242, 247, 255)` at opacity 0.72.

## PR #123 after deploy

`51e53bd4` deployed to the API, phone bridge and site: `verify-deploy.sh` exit 0, `GATE RESULT: PASS`. A made-up transcript through the live model returned a valid summary and next step in 2.7 s (API container) and 2.0 s (bridge container). No call was placed.
