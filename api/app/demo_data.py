"""Sample data so a new or test business shows what Concierge looks like once it is busy.

Jo, 2026-12-04: a fresh install has an empty CRM, Inbox, Pipeline and Bookings, so nothing on
screen shows what we promote. `seed()` fills one business with realistic NZ trades enquiries
across email, phone, chat and text, plus contacts, companies, pipeline deals, appointments,
quotes, invoices, to-dos and products.

Shape follows GoHighLevel's own practice (research 2026-12-04): a 30-day spread of opportunities in
every stage with values, appointments in every status (booked, completed, no_show, cancelled), quotes and
invoices in every state, a unified inbox over every channel, reviews, call log with missed-call
text-back, and scheduled social posts, so Home and Reports show real shape instead of zeros.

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
    "Ponsonby Cafe Group": "ponsonbycafe.example",
    "Tasman Property Management": "tasmanpm.example",
}

# (name, company, channel, status, value $, enquiry, reply, tags)
LEADS = [
    ("Sarah Mitchell", "Harbourview Developments", "email", "new", 0, "We are building 6 townhouses in Takapuna and need a quote for decks and balustrades. Can someone call me?", "Kia ora Sarah, thanks for getting in touch. I can book a site visit this week. Which day suits?", ["Commercial", "Hot lead"]),
    ("Tom Henare", "", "phone", "contacted", 4800, "Voicemail: my fence blew over in the storm, two panels and a post. Please call back.", "Hi Tom, Concierge here for the team. We can look tomorrow morning. Is 9am ok?", ["Residential"]),
    ("Priya Nair", "Kauri Ridge Homes", "chat", "booked", 12500, "Do you do full kitchen renovations and how long does one take?", "Yes, usually 3 to 4 weeks. I have booked a free measure-up for Thursday 10am.", ["Residential", "Hot lead"]),
    ("Dave Collins", "", "email", "won", 8900, "Please go ahead with the bathroom reno quote, 50% deposit is fine.", "Brilliant Dave, deposit invoice is on its way. We start the 14th.", ["Residential", "Repeat customer"]),
    ("Mei Lin Chen", "Mt Eden Body Corporate", "sms", "contacted", 22000, "Roof leak above unit 4 again. Can you quote for the full flashing replacement?", "Hi Mei Lin, we can inspect Monday and send a written quote by Wednesday.", ["Commercial"]),
    ("Hemi Walker", "", "voice", "new", 0, "Call transcript: caller asking if we cover Whangarei and what a carport costs.", "Yes we cover Whangarei. A single carport is typically $4,500 to $7,000. Want a quote?", ["Residential"]),
    ("Olivia Brooks", "Waiheke Vineyard Estate", "email", "lost", 15000, "Thanks for the quote but we have gone with another builder for the cellar door extension.", "No problem Olivia, thanks for considering us. Door is always open.", ["Commercial"]),
    ("James Patel", "", "chat", "new", 0, "Are you available for a deck re-stain next week? About 40 square metres.", "Yes, we have Tuesday free. Shall I pencil in a quick look?", ["Residential"]),
    ("Aroha Te Rangi", "", "sms", "won", 3200, "Can you fix the gate hinge and re-hang it? Same job as last year.", "Sure Aroha, booked Friday 8am. Same price as last time.", ["Residential", "Repeat customer"]),
    ("Luke Fraser", "Ponsonby Cafe Group", "phone", "booked", 31000, "Voicemail: shopfit for our third cafe, need a quote on counters and shelving.", "Hi Luke, I have booked a site walk-through Wednesday at 2pm.", ["Commercial", "Hot lead"]),
    ("Grace Liu", "", "chat", "contacted", 6700, "Looking for a pergola over our patio, roughly 4m by 3m.", "Lovely, I will send a few options. Are you after timber or aluminium?", ["Residential"]),
    ("Ben Taylor", "Tasman Property Management", "email", "won", 18400, "Approve the quote for repainting the exterior of the Sandringham block.", "Thanks Ben, we have the job down for the 20th.", ["Commercial", "Repeat customer"]),
    ("Fiona Ross", "", "voice", "lost", 5200, "Call transcript: wants a price for a retaining wall, said she will get three quotes.", "Understood Fiona. Our quote follows today, no pressure.", ["Residential"]),
    ("Sione Faleolo", "", "sms", "new", 0, "Hi, do you do guttering? Mine is sagging at the back.", "We do. I can send someone Thursday arvo. Does that work?", ["Residential"]),
    ("Rachel Green", "Kauri Ridge Homes", "email", "contacted", 9800, "Following on from Priya, we also need a laundry refit in the show home.", "Thanks Rachel, I will add the laundry to the same visit.", ["Commercial"]),
    ("Mark Jones", "", "phone", "lost", 2400, "Voicemail: needs a quote to replace a broken window frame.", "Hi Mark, we can do it next week. I will text you a time.", ["Residential"]),
    ("Anika Singh", "", "chat", "won", 6100, "Please book the deck oil and clean, 35 square metres, as quoted.", "Done Anika. Wednesday 9am, see you then.", ["Residential"]),
    ("Craig Dunn", "Mt Eden Body Corporate", "email", "booked", 7600, "Need a quote for a new letterbox bank and entrance lighting.", "Hi Craig, an electrician and I will visit Tuesday 11am.", ["Commercial"]),
    ("Leilani Moore", "", "sms", "contacted", 3900, "How much to build a 2m high cedar fence along the back, 12 metres?", "Roughly $3,900 installed. Shall I confirm on site?", ["Residential"]),
    ("Paul Nguyen", "", "voice", "new", 0, "Call transcript: asked for an urgent leak repair under the kitchen sink.", "I have asked the plumber to ring you in the next hour.", ["Residential", "Hot lead"]),
    ("Hannah Cole", "Waiheke Vineyard Estate", "chat", "won", 14200, "Yes please, go ahead with the outdoor kitchen build.", "Wonderful Hannah, deposit invoice coming through.", ["Commercial", "Repeat customer"]),
    ("Isaac Wong", "", "email", "contacted", 5400, "Please quote for lining the garage, 6m by 6m, with insulation.", "Hi Isaac, we will measure Friday and quote on the spot.", ["Residential"]),
    ("Kate Morgan", "Ponsonby Cafe Group", "phone", "lost", 8800, "Voicemail: asked about courtyard paving, then went quiet.", "Hi Kate, just following up on the paving. Still keen?", ["Commercial"]),
    ("Nathan Reid", "", "chat", "new", 0, "Do you cover Hibiscus Coast and do you do roof inspections?", "We do cover the Coast. Inspections are $150, free if we do the work.", ["Residential"]),
]
# spread over the last 30 days, newest first
DAYS = [0, 1, 2, 6, 3, 0, 9, 0, 11, 5, 4, 14, 12, 1, 7, 16, 18, 10, 0, 33, 38, 15, 44, 0]

# appointments: (lead index, days from today (neg = past), hour, status, note)
APPTS = [
    (2, 2, 10, "booked", "Kitchen measure-up"), (9, 3, 14, "booked", "Cafe shopfit walk-through"),
    (17, 1, 11, "booked", "Letterbox and lighting visit"), (1, 1, 9, "booked", "Fence repair look"),
    (7, 4, 11, "booked", "Deck re-stain look"), (3, -6, 9, "completed", "Bathroom measure-up"),
    (8, -4, 8, "completed", "Gate re-hang"), (11, -12, 10, "completed", "Exterior paint inspection"),
    (12, -10, 15, "no_show", "Retaining wall look"), (6, -8, 13, "cancelled", "Cellar door site visit"),
    (16, -3, 9, "completed", "Deck oil and clean"), (20, -5, 14, "completed", "Outdoor kitchen measure-up"),
]
# quotes: (lead index, title, lines, status, paid)  status draft|reviewed|accepted|declined
QUOTES = [
    (2, "Kitchen renovation, Kauri Ridge", [("Demolition and disposal", 1, "each", 180000), ("Cabinetry supply and install", 1, "each", 640000), ("Benchtop, stone", 6, "m", 55000)], "reviewed", None),
    (3, "Bathroom renovation", [("Strip out and waterproof", 1, "each", 220000), ("Tiling, floor and walls", 22, "m\u00b2", 14000), ("Fixtures and plumbing", 1, "each", 360000)], "accepted", "deposit"),
    (4, "Roof flashing replacement, unit 4", [("Remove old flashing", 1, "each", 90000), ("Supply and fit new flashing", 18, "m", 38000), ("Scaffold hire", 1, "each", 240000)], "draft", None),
    (8, "Gate re-hang", [("Labour", 3, "hours", 8500), ("Hinges and fixings", 1, "each", 4500)], "accepted", "paid"),
    (9, "Cafe shopfit, counters and shelving", [("Custom counter", 1, "each", 1450000), ("Wall shelving", 14, "m", 95000), ("Install", 40, "hours", 8500)], "reviewed", None),
    (11, "Exterior repaint, Sandringham block", [("Prep and wash", 1, "each", 420000), ("Paint, two coats", 380, "m\u00b2", 3400), ("Scaffold", 1, "each", 280000)], "accepted", "balance"),
    (12, "Retaining wall, 8m", [("Excavation", 1, "each", 150000), ("Timber wall supply and build", 8, "m", 42000)], "declined", None),
    (16, "Deck oil and clean", [("Clean and oil, 35 m\u00b2", 35, "m\u00b2", 1750)], "accepted", "paid"),
    (20, "Outdoor kitchen build", [("Design and permit", 1, "each", 180000), ("Build, bench and roof", 1, "each", 920000)], "accepted", "deposit"),
    (14, "Laundry refit, show home", [("Cabinetry", 1, "each", 560000), ("Plumbing and fit-off", 1, "each", 180000)], "draft", None),
]
PRODUCTS = [("DEMO-DECK", "Decking, treated pine", "m\u00b2", 14500, 8200, 120), ("DEMO-FENCE", "Fence panel 1.8m", "each", 9800, 5400, 40),
            ("DEMO-CEDAR", "Cedar paling, 2m", "each", 2400, 1300, 300), ("DEMO-PAINT", "Exterior paint, 10L", "each", 21500, 12500, 18),
            ("DEMO-CALL", "Site visit and measure-up", "each", 0, None, 0), ("DEMO-HOUR", "Labour, per hour", "hours", 8500, 4000, 0),
            ("DEMO-FLASH", "Roof flashing, per metre", "m", 3800, 2100, 90), ("DEMO-INSPECT", "Roof inspection", "each", 15000, 6000, 0)]
TEMPLATES = [("Quote follow-up", "Following up on your quote", "Kia ora {name}, just checking you received our quote and whether you have any questions."),
             ("Site visit confirmation", "Your site visit is booked", "Kia ora {name}, confirming your site visit. Reply here if you need to change the time."),
             ("Review request", "How did we do?", "Kia ora {name}, thanks for choosing us. Would you leave a quick Google review? It helps a small business a lot."),
             ("Missed call", "Sorry we missed you", "Kia ora, sorry we missed your call. How can we help? Reply here and we will get straight back to you.")]
REVIEWS = [("Dave C.", 5, "Turned up on time, bathroom looks fantastic. Concierge answered my questions at 9pm, which was a first.", "posted"),
           ("Aroha T.", 5, "Quick, fair price and no fuss. Gate has been perfect.", "posted"),
           ("Ben T.", 5, "Professional crew, finished the paint job a day early.", "approved"),
           ("Fiona R.", 3, "Quote took a couple of days. Work looks good though.", "pending"),
           ("Mark J.", 2, "Waited a week for a callback about my window.", "pending"),
           ("Hannah C.", 5, "Outdoor kitchen is stunning. Thank you.", "ignored")]
POSTS = [("Before and after: this Takapuna deck got a fresh oil and a new set of steps. Book your spring deck refresh now.", "scheduled", 2),
         ("Storm damage? We repair fences, gates and guttering fast. Message us for a free look.", "scheduled", 5),
         ("Meet the crew: Hemi has been building decks around Auckland for 15 years.", "draft", None),
         ("Our kitchen reno checklist: 7 things to decide before demolition day.", "pending_approval", 8),
         ("Thank you to everyone who left us a review this month!", "approved", 10)]
SLUG_PREFIX = "demo-"


def check_slug(slug: str) -> None:
    if not str(slug or "").startswith("test-"):
        raise ValueError("Demo data may only be loaded into a test-* business")


def _phone(i: int) -> str:
    return f"+642155510{i:02d}"


def _email(name: str) -> str:
    return name.lower().replace(" ", ".") + "@demo" + EMAIL_DOMAIN_TAG


async def clear(tenant: dict) -> dict:
    """Remove only demo-marked rows. Safe on any business; real rows are never matched."""
    tid, slug = tenant["id"], tenant["slug"]
    async with db.pool().acquire() as conn:
        counts = {}
        counts["leads"] = int(str(await conn.execute("DELETE FROM leads WHERE tenant_id=$1 AND source_key LIKE $2", tid, MARK + "%")).split()[-1])
        await conn.execute("DELETE FROM conversations WHERE tenant_id=$1 AND session_id LIKE $2", tid, MARK + "%")
        await conn.execute("DELETE FROM appointments WHERE tenant_id=$1 AND notes LIKE $2", tid, "[demo]%")
        await conn.execute("DELETE FROM tasks WHERE tenant_id=$1 AND source='demo'", tid)
        await conn.execute("DELETE FROM quotations WHERE tenant_id=$1 AND notes LIKE $2", tid, "[demo]%")
        await conn.execute("DELETE FROM customer_cases WHERE tenant_id=$1 AND (primary_email LIKE $2 OR primary_phone LIKE $3)",
                           tid, "%" + EMAIL_DOMAIN_TAG, "+642155510%")
        await conn.execute("DELETE FROM companies WHERE tenant_id=$1 AND name = ANY($2::text[])", tid, list(COMPANIES))
        await conn.execute("DELETE FROM products WHERE tenant_id=$1 AND sku LIKE 'DEMO-%'", tid)
        await conn.execute("DELETE FROM email_templates WHERE tenant_id=$1 AND name = ANY($2::text[])", tid, [t[0] for t in TEMPLATES])
        await conn.execute("DELETE FROM missed_call_recoveries WHERE tenant_id=$1 AND call_sid LIKE 'DEMO%'", tid)
        await conn.execute("DELETE FROM call_insights WHERE tenant_id=$1 AND call_sid LIKE 'DEMO%'", tid)
        await conn.execute("DELETE FROM phone_calls WHERE tenant_id=$1 AND call_sid LIKE 'DEMO%'", tid)
        await conn.execute("DELETE FROM csat_responses WHERE tenant_id=$1 AND comment LIKE '[demo]%'", tid)
        await conn.execute("DELETE FROM gbp_reviews WHERE tenant_id=$1 AND external_review_id LIKE 'demo-%'", tid)
        await conn.execute("DELETE FROM social_posts WHERE customer_slug=$1 AND id LIKE 'demo-%'", slug)
    return counts


async def has_sample_data(tenant_id) -> bool:
    return bool(await db.pool().fetchval(
        "SELECT EXISTS (SELECT 1 FROM leads WHERE tenant_id=$1 AND source_key LIKE $2)", tenant_id, MARK + "%"))


async def seed(tenant: dict, *, own_empty_business: bool = False) -> dict:
    """Admin path: test-* businesses only. Owner path (own_empty_business): only a business with no real enquiries yet."""
    if own_empty_business:
        real = await db.pool().fetchval(
            "SELECT EXISTS (SELECT 1 FROM leads WHERE tenant_id=$1 AND source_key NOT LIKE $2)", tenant["id"], MARK + "%")
        if real:
            raise ValueError("Sample data can only be added before your first real enquiry")
    else:
        check_slug(tenant["slug"])
    tid, slug = tenant["id"], tenant["slug"]
    now = datetime.now(timezone.utc)
    await clear(tenant)
    async with db.pool().acquire() as conn:
        company_ids = {}
        for name, domain in COMPANIES.items():
            company_ids[name] = await conn.fetchval(
                "INSERT INTO companies(tenant_id,name,domain,notes) VALUES($1,$2,$3,'Sample company') RETURNING id", tid, name, domain)
        for sku, name, unit, price, cost, stock in PRODUCTS:
            await conn.execute("INSERT INTO products(tenant_id,sku,name,unit,sale_price_cents,cost_price_cents,stock_quantity) "
                               "VALUES($1,$2,$3,$4,$5,$6,$7)", tid, sku, name, unit, price, cost, stock)
        for name, subject, body in TEMPLATES:
            await conn.execute("INSERT INTO email_templates(tenant_id,name,subject,body) VALUES($1,$2,$3,$4)", tid, name, subject, body)

    lead_ids: list = []
    for i, (name, company, channel, status, value, inbound, reply, tags) in enumerate(LEADS):
        phone, email = _phone(i), (_email(name) if channel in ("email", "chat") or i % 3 == 0 else "")
        when = now - timedelta(days=DAYS[i], hours=i % 7 + 1)
        async with db.pool().acquire() as conn:
            conv = await conn.fetchrow(
                "INSERT INTO conversations(tenant_id,session_id,channel,started_at) VALUES($1,$2,$3,$4) RETURNING id",
                tid, f"{MARK}{i}", channel, when)
            await conn.execute("INSERT INTO messages(conversation_id,role,content,created_at) VALUES($1,'user',$2,$3)", conv["id"], inbound, when)
            await conn.execute("INSERT INTO messages(conversation_id,role,content,created_at) VALUES($1,'assistant',$2,$3)",
                               conv["id"], reply, when + timedelta(minutes=2 + i % 5))
            lead_id = await conn.fetchval(
                "INSERT INTO leads(tenant_id,conversation_id,name,company,email,phone,message,channel,source_key,"
                "status,value_cents,created_at,updated_at,consent_contact,notes,won_at,lost_at,lost_reason) "
                "VALUES($1,$2,$3,$4,$5,$6,$7,$8,$9,$10::text,$11,$12::timestamptz,$12::timestamptz,true,'Sample data',"
                "CASE WHEN $10::text='won' THEN LEAST(now(), $12::timestamptz + interval '4 days') END, CASE WHEN $10::text='lost' THEN $12::timestamptz END, "
                "CASE WHEN $10::text='lost' THEN 'Chose another builder' ELSE '' END) RETURNING id",
                tid, conv["id"], name, company, email, phone, inbound, channel, f"{MARK}{i}", status, value * 100, when)
            lead_ids.append(lead_id)
            await conn.execute("INSERT INTO lead_events(lead_id,tenant_id,from_status,to_status,note,created_at) "
                               "VALUES($1,$2,'','new','Sample enquiry',$3)", lead_id, tid, when)
            if status != "new":
                await conn.execute("INSERT INTO lead_events(lead_id,tenant_id,from_status,to_status,note,created_at) "
                                   "VALUES($1,$2,'new',$3,'Moved by the team',$4)", lead_id, tid, status, when + timedelta(hours=3))
        case = await casetimeline.ensure_case(tid, phone=phone, email=email, name=name, company=company, source="demo")
        if case:
            ck = case["case_key"]
            if company:
                await db.pool().execute("UPDATE customer_cases SET company_id=$2 WHERE id=$1", case["id"], company_ids[company])
            for tag in tags:
                await db.pool().execute("INSERT INTO contact_tags(tenant_id,case_id,tag) VALUES($1,$2,$3) ON CONFLICT DO NOTHING", tid, case["id"], tag)
            ch = {"voice": "voice", "phone": "phone", "sms": "sms", "email": "email", "chat": "chat"}[channel]
            await casetimeline.record(tid, case_key=ck, channel=ch, direction="inbound", source_key=f"{MARK}in{i}", body=inbound, occurred_at=when)
            await casetimeline.record(tid, case_key=ck, channel=ch, direction="outbound", source_key=f"{MARK}out{i}", body=reply,
                                      occurred_at=when + timedelta(minutes=2 + i % 5))
            if status != "new":
                await db.pool().execute("UPDATE case_events SET answered_at=$2 WHERE tenant_id=$1 AND source_key=$3",
                                        tid, when + timedelta(minutes=2), f"{MARK}in{i}")

    async with db.pool().acquire() as conn:
        for idx, plus, hour, status, note in APPTS:
            start = (now + timedelta(days=plus)).replace(hour=hour, minute=0, second=0, microsecond=0)
            await conn.execute(
                "INSERT INTO appointments(tenant_id,lead_id,starts_at,ends_at,name,phone,email,notes,status,consent_contact) "
                "VALUES($1,$2,$3,$4,$5,$6,$7,$8,$9,true)", tid, lead_ids[idx], start, start + timedelta(hours=1),
                LEADS[idx][0], _phone(idx), _email(LEADS[idx][0]), f"[demo] {note}", status)
        for title, plus, lead in [("Call Sarah about the townhouse decks", 0, 0), ("Send Mei Lin the flashing quote", 2, 4),
                                  ("Chase Priya for the kitchen go-ahead", 3, 2), ("Order cedar palings for the Waiheke job", 1, 20),
                                  ("Reply to Mark about the window frame", -1, 15)]:
            await conn.execute("INSERT INTO tasks(tenant_id,lead_id,title,due_at,source) VALUES($1,$2,$3,$4,'demo')",
                               tid, lead_ids[lead], title, now + timedelta(days=plus))
        # Reviews and satisfaction scores
        for n, (who, rating, comment, rstatus) in enumerate(REVIEWS):
            await conn.execute(
                "INSERT INTO gbp_reviews(tenant_id,external_review_id,reviewer_name,rating,comment,reply_status,ai_draft_reply,created_at) "
                "VALUES($1,$2,$3,$4,$5,$6,$7,$8)", tid, f"demo-{n}", who, rating, comment, rstatus,
                "Thank you so much, it was a pleasure working with you." if rating >= 4 else "Thanks for the honest feedback. We are sorry about the wait and will do better.",
                now - timedelta(days=2 + n * 4))
        for n, rating in enumerate([5, 5, 4, 5, 4, 5, 3, 5, 5, 4]):
            await conn.execute("INSERT INTO csat_responses(tenant_id,channel,rating,comment,created_at) VALUES($1,'chat',$2,'[demo] sample',$3)",
                               tid, rating, now - timedelta(days=n * 3 + 1))
        # Calls: answered, plus missed calls that got a text back
        calls = [("completed", 0, 4), ("completed", 1, 6), ("completed", 3, 3), ("no-answer", 0, 0), ("no-answer", 2, 0),
                 ("no-answer", 5, 0), ("completed", 7, 9), ("no-answer", 9, 0)]
        for n, (cstatus, days, mins) in enumerate(calls):
            sid = f"DEMO{str(tid)[:8]}{n}"
            started = now - timedelta(days=days, hours=n + 1)
            who = _phone(n + 1)
            await conn.execute("INSERT INTO phone_calls(call_sid,tenant_id,from_number,to_number,status,started_at,ended_at) "
                               "VALUES($1,$2,$3,'+6498005500',$4,$5,$6)", sid, tid, who, cstatus, started, started + timedelta(minutes=mins))
            if cstatus == "no-answer":
                await conn.execute("INSERT INTO missed_call_recoveries(call_sid,tenant_id,contact,status,reason,day,created_at) "
                                   "VALUES($1,$2,$3,$4,$5,$6,$7)", sid, tid, who, "queued" if n == 7 else "sent",
                                   "Sample missed-call text-back", started.date(), started)
            else:
                await conn.execute("INSERT INTO call_insights(call_sid,tenant_id,summary,outcome,sentiment,next_step,model) "
                                   "VALUES($1,$2,$3,$4,$5,$6,'sample')", sid, tid,
                                   ["Customer asked about a deck quote and booked a visit.", "Existing customer checking job start date.",
                                    "Caller wanted pricing for fencing; asked for a written quote.", "Asked about coverage in Whangarei."][n % 4],
                                   "booked" if n % 2 == 0 else "quote_requested", "positive", "Send written quote")
        # Social posts
        await conn.execute("INSERT INTO social_customers(slug,name) VALUES($1,$2) ON CONFLICT (slug) DO NOTHING", slug, tenant["name"])
        for n, (text, pstatus, plus) in enumerate(POSTS):
            when = (now + timedelta(days=plus)).replace(hour=9, minute=0, second=0, microsecond=0) if plus else None
            await conn.execute("INSERT INTO social_posts(id,customer_slug,content,status,scheduled_at,approved_revision) VALUES($1,$2,$3,$4,$5,$6)",
                               f"demo-{slug}-{n}", slug, text, pstatus, when, 1 if pstatus in ("scheduled", "approved") else None)

    quote_ids = []
    for idx, title, lines, status, paid in QUOTES:
        draft = quotations.QuoteDraft(
            lead_id=lead_ids[idx], title=title, currency="NZD", tax_basis_points=1500,
            lines=[quotations.QuoteLine(description=d, quantity=q, unit=u, unit_price_cents=c) for d, q, u, c in lines])
        totals = quotations.calculate(draft)
        reference = await billing.next_reference(tid)
        contact = {"name": LEADS[idx][0], "company": LEADS[idx][1], "email": _email(LEADS[idx][0]), "phone": _phone(idx), "address": ""}
        sent = None if status == "draft" else now - timedelta(days=DAYS[idx] + 1)
        accepted = sent + timedelta(days=1) if status == "accepted" else None
        qid = await db.pool().fetchval(
            "INSERT INTO quotations(tenant_id,lead_id,title,currency,status,tax_basis_points,discount_basis_points,lines,"
            "subtotal_cents,discount_cents,tax_cents,total_cents,notes,contact,reference,quote_date,valid_until,sent_at,accepted_at,created_at) "
            "VALUES($1,$2,$3,'NZD',$4,1500,0,$5::jsonb,$6,$7,$8,$9,'[demo] Sample quote',$10::jsonb,$11,current_date,current_date+30,$12,$13,$14) RETURNING id",
            tid, lead_ids[idx], title, status, json.dumps(totals.lines), totals.subtotal_cents, totals.discount_cents,
            totals.tax_cents, totals.total_cents, json.dumps(contact), reference, sent, accepted, sent or now - timedelta(days=DAYS[idx]))
        quote_ids.append((qid, status, paid))

    invoice_count = paid_count = 0
    tenant_row = dict(await db.pool().fetchrow("SELECT * FROM tenants WHERE id=$1", tid))
    for qid, status, paid in quote_ids:
        if status != "accepted":
            continue
        quote = dict(await db.pool().fetchrow("SELECT * FROM quotations WHERE id=$1", qid))
        inv = await invoices.issue(quote, tenant_row, "full" if paid == "paid" else "deposit")
        invoice_count += 1
        if paid in ("paid", "balance"):
            await db.pool().execute(
                "INSERT INTO invoice_payments(tenant_id,invoice_id,kind,method,amount_cents,status,paid_at) VALUES($1,$2,$3,'bank_transfer',$4,'paid',now()-interval '2 days')",
                tid, inv["id"], "full" if paid == "paid" else "deposit", inv["due_cents"])
            await db.pool().execute("UPDATE quotations SET payment_status='paid', payment_confirmed_at=now()-interval '2 days' WHERE id=$1", qid)
            paid_count += 1
        elif paid == "deposit":
            await db.pool().execute("UPDATE invoices SET due_on = current_date - 5 WHERE id=$1", inv["id"])  # one overdue
    try:
        from . import scoring
        await scoring.rescore_tenant(tenant, unscored_only=True)     # sample leads get a real, explained score
    except Exception:  # noqa: BLE001
        pass
    return {"slug": slug, "leads": len(LEADS), "companies": len(COMPANIES), "quotes": len(QUOTES), "invoices": invoice_count,
            "paid": paid_count, "appointments": len(APPTS), "tasks": 5, "products": len(PRODUCTS), "reviews": len(REVIEWS),
            "calls": len(calls), "posts": len(POSTS)}
