# Health check: live edits brought back into main (2026-12-23)

- **Cause:** `scripts/vps/healthcheck.py` was edited on the server on 20 and 22 December. The commits stayed on side branches, so the next `sync-tooling.sh` run would have removed the licence expiry check.
- **Fix:** cherry-picked `855b7980` (licence expiry) and `f5274599` (email failures only) onto main, and added a test for the email rule.
- **Proof:** the file is byte-identical to the server copy. The new test fails when the old `mailable` rule is restored.
- **Note:** with both rules in place, the 14-day licence warning appears in the health status but is not emailed. Only an expired licence is emailed.
