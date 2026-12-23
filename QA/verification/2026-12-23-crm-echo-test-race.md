# Intermittent CRM "no echo" test (2026-12-23)

## Cause

`test_crm_salesforce.py::test_pull_creates_no_echo_and_last_write_wins` failed once in CI (run 51261635225) on a
docs-only commit and passed on the commit before it. The fake Salesforce and Zoho servers returned a contact we had
pushed without its company name, although the connectors ask for it. The loop-guard hash therefore never matched, and
the test passed only because the fakes round times down to a whole second, making our push look older than our copy.
When a second ticked over between the two writes, the push was read back as a CRM change.

## Fix

The fakes return the linked account's name. The Salesforce, Zoho, Pipedrive and Jobber tests now make the pushed
contact newer than our copy, so only the loop guard can pass them. No application code changed.

## Proof

With the newer time forced and the old fakes, Salesforce and Zoho fail every time with the CI error
(`assert (0 == 0 and 1 == 0)`). With the fixed fakes all pass. Pipedrive and Jobber passed the stricter check as they were.
