# 2026-12-06 Customer portal (passwordless)

## Missing
Customers could only open single public links (quote, invoice, contract). No place to see their quotes, bookings, jobs and invoices together.

## Fix
`api/app/portal.py`, tables `portal_links`, `portal_sessions` (token hashes only).
- `/portal/{business-slug}`: sign-in form -> `POST /request` always replies with the same words (no account probing); only an email held for a customer of that business gets a link (outbox email, 3 per email per hour).
- Emailed link opens a confirm page (GET never consumes it, so mail scanners cannot burn it); the button (POST) consumes it once, within 30 min, and sets an HttpOnly Secure cookie session (7 days, per business path). Sign-out deletes the session.
- Signed-in page lists the customer's quotes (links to `/quote/<token>` to accept), invoices (`/invoice/<token>` to pay), bookings, jobs. Data scoped by tenant and by every email/phone held for that one customer.
- `GET /owner/portal` gives the owner the address to share.
- No third-party service, no cost.

## Proof
`api/tests/test_portal.py`: unknown vs known email give identical output; rate cap = 3 rows; scanner GET twice does not consume; wrong business cannot consume; session cookie HttpOnly; page shows own quote/job/invoice links and NOT another customer's quote or another business's quote; token single use; expired link; JSON request path.
Mutation: removing the per-customer email filter makes the test fail (confirmed, restored).

## NOT verified
- Whether the box's reverse proxy routes `/portal/*` to the API (no proxy config in this repo): checked after deploy, see report.
- No Studio screen for the portal address beyond the endpoint; no real email sent (outbox only, per rule). Bookings show in UTC. Customers cannot edit anything in the portal; accept/pay happen on the existing public pages.
