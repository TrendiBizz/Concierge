# 2026-12-06 Agency / sub-account mode (no purchase)

## Missing
One tenant per business; admin tooling only. No agency login across clients, no dashboard of clients, no switcher, no white-label.

## Fix (`api/app/agency.py`, tables `agencies`, `agency_clients`, `tenant_users.delegated_agency`, `tenant_sessions.delegated_by`; Studio `Agency.tsx` + shell changes)
- An owner turns their business into an agency (`POST /owner/agency`); adds client businesses (`/clients`, normal tenants) and removes them (`DELETE`, access ends at once, client data stays theirs).
- Agency dashboard (`GET /owner/agency`): per client enquiries 30d, open pipeline, unanswered messages, bookings this week, paid 30d, plus totals.
- Tenant switcher: `POST /owner/agency/switch/{client}` creates a 4-hour session inside the client for a DELEGATE user whose role is capped at the member's role (owner->owner, editor->editor, viewer cannot enter). Studio reloads into the client with a "Return to your agency" bar; `POST /return` destroys the delegated session and restores the agency login.
- White-label: brand name, https logo, accent colour, custom-domain FIELD (validated, stored only). Client Studios show the agency's name ("Powered by"), logo (if the client has none) and accent.
- Delegate users are visible in the client's Team list, have no password (cannot log in by password), and are deactivated with their sessions on unlink.

## Isolation (tests assert each)
Other businesses get 404 on every agency endpoint and cannot switch; an agency cannot switch into a business that is not its client (also after unlink); a delegated session sees and writes only the client's rows (jobs checked in two other tenants), cannot administer or create an agency, cannot hop to another client; viewer cannot enter; editor cannot add clients; a managed business cannot start an agency; unlink kills live delegated sessions.

## Proof
`api/tests/test_agency.py` (1 long scenario, all of the above). Mutation: removing the "is this a client" check in `switch` fails it (confirmed, restored). Studio builds.

## NOT built / NOT verified
- Custom domain is a field only: DNS, certificate and host routing need a domain and hosting (paid), skipped per Jo.
- No white-label for customer-facing pages (quotes, invoices, portal), email sender names, or the mobile app (app-store build skipped per Jo).
- No agency-level billing, SaaS rebilling or per-client plan control. Existing per-tenant billing is unchanged.
- Row-level security (`rls.py`) interaction not examined beyond the tests above. Browser click path not driven.
