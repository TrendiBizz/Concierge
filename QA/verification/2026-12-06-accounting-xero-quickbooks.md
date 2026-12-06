# 2026-12-06 Accounting: Xero checked, made two-way; QuickBooks Online added

## Finding (what Xero really was)
Export only. `integrations._xero`: new customer -> Xero contact; accepted quote -> DRAFT invoice (one lump line). Nothing came back: no contacts in, no payment status. (Also needs our Xero app credentials, not set here.)

## Fix
- `api/app/accounting.py`:
  - Xero IN: contacts changed in Xero (`If-Modified-Since`) pulled into customers through the shared crm_sync loop guard (no echo back); registered as an adapter.
  - Xero + QuickBooks PAID BACK: for every invoice we pushed, ask the accounting system; PAID (Xero) / Balance 0 (QBO) marks our invoice paid once (`invoice_payments` row, `payment_status='paid'`, `paidsync` link). Runs every 5 min with the CRM sweep; `POST /owner/integrations/{xero|quickbooks}/sync-payments` for "check now".
  - QuickBooks Online (US customers): OAuth (Intuit), customers out (found by email or created; unique-name retry), accepted quotes -> invoices, customers in, paid back. Sandbox host unless `QUICKBOOKS_ENVIRONMENT=production`.
- `integrations.py`: provider, OAuth config (HTTP Basic token auth), `realmId` capture, support matrix text, shared `OAUTH_PROVIDERS`.
- Studio: QuickBooks appears in the integrations list automatically; field-mapping button hidden for Xero/QuickBooks (fixed fields).

## Proof
`api/tests/test_accounting.py` (3 tests, fake Xero + fake Intuit sandbox): contact in with no echo; invoice out once (idempotent); not paid -> 0 marked; PAID -> marked once, never repeated; QBO customer once for two events, invoice once, only the sandbox host is called; customer in; balance 0 -> paid; failures recorded not raised; OAuth URL + support matrix.
Mutation: treating every invoice as PAID fails the Xero test (confirmed, restored).
`test_n6_remainder` provider-set assertion updated to include quickbooks (tradify/fergus still asserted excluded).

## NOT verified
- NO live Xero or QuickBooks call: no developer-app credentials on this box. Real response shapes (Xero `UpdatedDateUTC`, QBO CDC/query, QBO item id "1" = default "Services" item) come from vendor docs and may need adjusting on first live run.
- Xero invoices remain one-line DRAFTs from the accepted quote (not line-by-line, not our invoice number); QBO invoice is also one line. Xero payments: only "fully PAID", no partial. QBO production needs Intuit app review (not ours to buy or skip).
- Invoice changes made in the accounting system after creation do not come back; only paid status does.
