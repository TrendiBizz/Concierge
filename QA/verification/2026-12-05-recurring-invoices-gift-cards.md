# Recurring invoices auto-send + gift cards (GHL gap 6), 2026-12-05

Coupons: dropped on Jo's instruction ("we do NOT need coupons").

**Recurring invoices:** copies were already made on schedule (QA 2026-12-04), but never sent. Added `invoice_schedules.auto_send` (off by default, owner ticks it when setting the repeat). Each new copy is emailed once to the customer on the quotation (outbox only, dedupe per invoice number), after the invoice transaction commits, so a mail failure never undoes an invoice. No email on the quote = invoice still made, nothing sent.

**Gift cards:** `api/app/gift_cards.py`, tables `gift_cards` + `gift_card_ledger` (RLS list), portal tab, help article. Unguessable 12-char code (no 0/O/1/I), unique per business; owner issues (optionally emails the code), editor draws down, owner voids. A ledger row for every change. Balance can never go below zero: the update itself carries `balance_cents>=amount`, so two simultaneous redemptions cannot overspend. Void and expired cards are refused. A record only: nothing is charged, no processor is used.

**Proof:** `tests/test_recurring_invoices.py::test_auto_send_...` (unticked sends nothing; ticked sends once, replay sends nothing, no email address sends nothing), `tests/test_gift_cards.py` (code shape, issue/email, overdraw refused, two racing redemptions: exactly one wins, ledger, void, expiry, tenant isolation, viewer blocked). Mutation checks: removing the balance guard (DB CHECK then blew up) and making auto-send unconditional both failed their tests; restored.

**Not done:** gift cards are not applied automatically to an invoice or checkout (the owner records the redemption, with the invoice number as the reason); no public balance-check page; no selling cards online (needs a payment processor, Jo's decision).
