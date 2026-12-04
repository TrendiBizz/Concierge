"""Sample data so a new or test business shows what Concierge looks like once it is busy.

Jo, 2026-12-04: a fresh install has an empty CRM, Inbox, Pipeline and Bookings, so nothing on
screen shows what we promote. `seed()` fills one business with realistic NZ trades enquiries
across email, phone, chat and text, plus contacts, companies, pipeline deals, appointments,
quotes, invoices, to-dos and products.

Safety: only slugs starting `test-` may be seeded (enforced by `check_slug`, the endpoint and the
script), every row carries a demo marker, and re-running wipes and rebuilds only those rows, so a
real record in the same business is never touched. Demo contacts use `.example` addresses and
555-01xx numbers, which never reach a real person.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

from . import billing, casetimeline, db, invoices, quotations

MARK = "demo:"                      # leads.source_key / conversations.session_id prefix
EMAIL_DOMAIN_TAG = ".example"       # every demo email ends in this
COMPANIES = {
    "Harbourview Developments": "harbourview.example",
    "Kauri Ridge Homes": "kauriridge.example",
    "Mt Eden Body Corporate": "mtedenbc.example",
    "Waiheke Vineyard Estate": "waihekevine.example",
}

# name, company, phone, email, channel, status, value $, inbound text, reply text, days ago
PEOPLE = [
    ("Sarah Mitchell", "Harbourview Developments", "+6421555101", "sarah@harbourview.example", "email", "new", 0,
     "Hi, we are building 6 townhouses in Takapuna and need a quote for decks and balustrades. Can someone call me?",
     "Kia ora Sarah, thanks for getting in touch. I can book a site visit this week. Which day suits?", 0),
    ("Tom Henare", "", "+6421555102", "", "phone", "contacted", 4800,
     "Voicemail: my fence blew over in the storm, two panels and a post. Please call back.",
     "Hi Tom, Concierge here for the team. We can come look tomorrow morning. Is 9am ok?", 1),
    ("Priya Nair", "Kauri Ridge Homes", "+6421555103", "priya@kauriridge.example", "chat", "booked", 12500,
     "Do you do full kitchen renovations and how long does one take?",
     "Yes, usually 3 to 4 weeks. I have booked a free measure-up for Thursday 10am.", 2),
    ("Dave Collins", "", "+6421555104", "dave.collins@homemail.example", "email", "won", 8900,
     "Please go ahead with the bathroom reno quote, 50% deposit is fine.",
     "Brilliant Dave, deposit invoice is on its way. We start the 14th.", 6),
    ("Mei Lin Chen", "Mt Eden Body Corporate", "+6421555105", "meilin@mtedenbc.example", "sms", "contacted", 22000,
     "Roof leak above unit 4 again. Can you quote for the full flashing replacement?",
     "Hi Mei Lin, we can inspect Monday. We will send a written quote by Wednesday.", 3),
    ("Hemi Walker", "", "+6421555106", "", "voice", "new", 0,
     "Call transcript: caller asking if we cover Whangarei and what a carport costs.",
     "Yes we cover Whangarei. A single carport is typically $4,500 to $7,000. Want a quote?", 0),
    ("Olivia Brooks", "Waiheke Vineyard Estate", "+6421555107", "olivia@waihekevine.example", "email", "lost", 15000,
     "Thanks for the quote but we have gone with another builder for the cellar door extension.",
     "No problem Olivia, thanks for considering us. Door is always open.", 9),
    ("James Patel", "", "+6421555108", "james.patel@homemail.example", "chat", "new", 0,
     "Are you available for a deck re-stain next week? About 40 square metres.",
     "Yes, we have Tuesday free. Shall I pencil in a quick look?", 0),
]

QUOTES = [  # person index, title, lines (desc, qty, unit, cents), status
    (2, "Kitchen renovation, Kauri Ridge", [("Demolition and disposal", 1, "each", 180000),
        ("Cabinetry supply and install", 1, "each", 640000), ("Benchtop, stone", 6, "m", 55000)], "reviewed"),
    (3, "Bathroom renovation", [("Strip out and waterproof", 1, "each", 220000),
        ("Tiling, floor and walls", 22, "m²", 14000), ("Fixtures and plumbing", 1, "each", 360000)], "accepted"),
    (4, "Roof flashing replacement, unit 4", [("Remove old flashing", 1, "each", 90000),
        ("Supply and fit new flashing", 18, "m", 38000), ("Scaffold hire", 1, "each", 240000)], "draft"),
]

PRODUCTS = [("DEMO-DECK", "Decking, treated pine", "m²", 14500, 8200, 120), ("DEMO-FENCE", "Fence panel 1.8m", "each", 9800, 5400, 40),
            ("DEMO-CALL", "Site visit and measure-up", "each", 0, None, 0), ("DEMO-HOUR", "Labour, per hour", "hours", 8500, 4000, 0)]

TEMPLATES = [("Quote follow-up", "Following up on your quote", "Kia ora {name}, just checking you received our quote and whether you have any questions."),
             ("Site visit confirmation", "Your site visit is booked", "Kia ora {name}, confirming your site visit. Reply here if you need to change the time.")]


def check_slug(slug: str) -> None:
    if not str(slug or "").startswith("test-"):
        raise ValueError("Demo data may only be loaded into a test-* business")


async def _wipe(conn, tid) -> None:
    await conn.execute("DELETE FROM leads WHERE tenant_id=$1 AND source_key LIKE $2", tid, MARK + "%")
    await conn.execute("DELETE FROM conversations WHERE tenant_id=$1 AND session_id LIKE $2", tid, MARK + "%")
    await conn.execute("DELETE FROM appointments WHERE tenant_id=$1 AND notes LIKE $2", tid, "[demo]%")
    await conn.execute("DELETE FROM tasks WHERE tenant_id=$1 AND source='demo'", tid)
    await conn.execute("DELETE FROM quotations WHERE tenant_id=$1 AND notes LIKE $2", tid, "[demo]%")
    await conn.execute("DELETE FROM customer_cases WHERE tenant_id=$1 AND (primary_email LIKE $2 OR primary_phone LIKE $3)",
                       tid, "%" + EMAIL_DOMAIN_TAG, "+642155510%")
    await conn.execute("DELETE FROM companies WHERE tenant_id=$1 AND name = ANY($2::text[])", tid, list(COMPANIES))
    await conn.execute("DELETE FROM products WHERE tenant_id=$1 AND sku LIKE 'DEMO-%'", tid)
    await conn.execute("DELETE FROM email_templates WHERE tenant_id=$1 AND name = ANY($2::text[])", tid, [t[0] for t in TEMPLATES])


async def seed(tenant: dict) -> dict:
    check_slug(tenant["slug"])
    tid = tenant["id"]
    now = datetime.now(timezone.utc)
    async with db.pool().acquire() as conn:
        await _wipe(conn, tid)
        company_ids = {}
        for name, domain in COMPANIES.items():
            company_ids[name] = await conn.fetchval(
                "INSERT INTO companies(tenant_id,name,domain,notes) VALUES($1,$2,$3,'Sample company') RETURNING id",
                tid, name, domain)
        for sku, name, unit, price, cost, stock in PRODUCTS:
            await conn.execute(
                "INSERT INTO products(tenant_id,sku,name,unit,sale_price_cents,cost_price_cents,stock_quantity) "
                "VALUES($1,$2,$3,$4,$5,$6,$7)", tid, sku, name, unit, price, cost, stock)
        for name, subject, body in TEMPLATES:
            await conn.execute("INSERT INTO email_templates(tenant_id,name,subject,body) VALUES($1,$2,$3,$4)",
                               tid, name, subject, body)

    lead_ids: list = []
    for i, (name, company, phone, email, channel, status, value, inbound, reply, days) in enumerate(PEOPLE):
        when = now - timedelta(days=days, hours=i)
        async with db.pool().acquire() as conn:
            conv = await conn.fetchrow(
                "INSERT INTO conversations(tenant_id,session_id,channel,started_at) VALUES($1,$2,$3,$4) RETURNING id",
                tid, f"{MARK}{i}", "chat" if channel == "chat" else channel, when)
            await conn.execute("INSERT INTO messages(conversation_id,role,content,created_at) VALUES($1,'user',$2,$3)",
                               conv["id"], inbound, when)
            await conn.execute("INSERT INTO messages(conversation_id,role,content,created_at) VALUES($1,'assistant',$2,$3)",
                               conv["id"], reply, when + timedelta(minutes=2))
            lead_id = await conn.fetchval(
                "INSERT INTO leads(tenant_id,conversation_id,name,company,email,phone,message,channel,source_key,"
                "status,value_cents,created_at,updated_at,consent_contact,won_at,lost_at,lost_reason) "
                "VALUES($1,$2,$3,$4,$5,$6,$7,$8,$9,$10::text,$11,$12::timestamptz,$12::timestamptz,true,"
                "CASE WHEN $10::text='won' THEN $12::timestamptz END, CASE WHEN $10::text='lost' THEN $12::timestamptz END, "
                "CASE WHEN $10::text='lost' THEN 'Chose another builder' ELSE '' END) RETURNING id",
                tid, conv["id"], name, company, email, phone, inbound, channel, f"{MARK}{i}",
                status, value * 100, when)
            lead_ids.append(lead_id)
            await conn.execute("INSERT INTO lead_events(lead_id,tenant_id,from_status,to_status,note,created_at) "
                               "VALUES($1,$2,'','new','Sample enquiry',$3)", lead_id, tid, when)
            if company:
                await conn.execute("UPDATE leads SET notes=$2 WHERE id=$1", lead_id, "Sample data")
        case = await casetimeline.ensure_case(tid, phone=phone, email=email, name=name, company=company, source="demo")
        if case:
            ck = case["case_key"]
            if company:
                await db.pool().execute("UPDATE customer_cases SET company_id=$2 WHERE id=$1",
                                        case["id"], company_ids[company])
            ev_ch = {"voice": "voice", "phone": "phone", "sms": "sms", "email": "email", "chat": "chat"}[channel]
            await casetimeline.record(tid, case_key=ck, channel=ev_ch, direction="inbound",
                                      source_key=f"{MARK}in{i}", body=inbound, occurred_at=when)
            await casetimeline.record(tid, case_key=ck, channel=ev_ch, direction="outbound",
                                      source_key=f"{MARK}out{i}", body=reply, occurred_at=when + timedelta(minutes=2))
            if status != "new":
                await db.pool().execute(
                    "UPDATE case_events SET answered_at=$2 WHERE tenant_id=$1 AND source_key=$3",
                    tid, when + timedelta(minutes=2), f"{MARK}in{i}")

    async with db.pool().acquire() as conn:
        # Calendar: a few upcoming visits and one finished.
        visits = [(2, 2, 10, "Kitchen measure-up"), (1, 1, 9, "Fence repair look"), (4, 4, 14, "Roof leak inspection"),
                  (7, 1, 11, "Deck re-stain look")]
        for idx, plus, hour, note in visits:
            start = (now + timedelta(days=plus)).replace(hour=hour, minute=0, second=0, microsecond=0)
            p = PEOPLE[idx]
            await conn.execute(
                "INSERT INTO appointments(tenant_id,lead_id,starts_at,ends_at,name,phone,email,notes,consent_contact) "
                "VALUES($1,$2,$3,$4,$5,$6,$7,$8,true)",
                tid, lead_ids[idx], start, start + timedelta(hours=1), p[0], p[2], p[3], f"[demo] {note}")
        for title, plus, lead in [("Call Sarah about the townhouse decks", 0, 0), ("Send Mei Lin the flashing quote", 2, 4),
                                  ("Chase Priya for the kitchen go-ahead", 3, 2)]:
            await conn.execute(
                "INSERT INTO tasks(tenant_id,lead_id,title,due_at,source) VALUES($1,$2,$3,$4,'demo')",
                tid, lead_ids[lead], title, now + timedelta(days=plus))

    quote_ids = []
    for idx, title, lines, status in QUOTES:
        p = PEOPLE[idx]
        draft = quotations.QuoteDraft(
            lead_id=lead_ids[idx], title=title, currency="NZD", tax_basis_points=1500,
            lines=[quotations.QuoteLine(description=d, quantity=q, unit=u, unit_price_cents=c) for d, q, u, c in lines])
        totals = quotations.calculate(draft)
        reference = await billing.next_reference(tid)
        contact = {"name": p[0], "company": p[1], "email": p[3], "phone": p[2], "address": ""}
        qid = await db.pool().fetchval(
            "INSERT INTO quotations(tenant_id,lead_id,title,currency,status,tax_basis_points,discount_basis_points,lines,"
            "subtotal_cents,discount_cents,tax_cents,total_cents,notes,contact,reference,quote_date,valid_until) "
            "VALUES($1,$2,$3,'NZD',$4,1500,0,$5::jsonb,$6,$7,$8,$9,'[demo] Sample quote',$10::jsonb,$11,current_date,"
            "current_date+30) RETURNING id",
            tid, lead_ids[idx], title, status, json.dumps(totals.lines), totals.subtotal_cents, totals.discount_cents,
            totals.tax_cents, totals.total_cents, json.dumps(contact), reference)
        quote_ids.append((qid, status))

    invoice_count = 0
    tenant_row = dict(await db.pool().fetchrow("SELECT * FROM tenants WHERE id=$1", tid))
    for qid, status in quote_ids:
        if status == "accepted":
            quote = dict(await db.pool().fetchrow("SELECT * FROM quotations WHERE id=$1", qid))
            await invoices.issue(quote, tenant_row, "deposit")
            invoice_count += 1
    return {"slug": tenant["slug"], "leads": len(PEOPLE), "companies": len(COMPANIES), "quotes": len(QUOTES),
            "invoices": invoice_count, "appointments": 4, "tasks": 3, "products": len(PRODUCTS)}
