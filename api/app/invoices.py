"""Bills: what a business sends once the customer has accepted.

A quotation says what the work costs if they go ahead. An invoice says what is now owed, by when,
and for what — a tax invoice in New Zealand terms, carrying the same issuer block as the quote.

There is no card processor behind this. An owner takes payment however they already do (bank
transfer, their own link), records it against the quote, and the invoice says what is outstanding.
That is deliberate: nothing here depends on a paid service, and the schema records amounts and dates,
not card data, so a processor can be added later without throwing any of this away.
"""

from __future__ import annotations

import json
import secrets
from datetime import date, timedelta

from . import db

KINDS = ("full", "deposit")


def split(total_cents: int, kind: str, deposit_percent: int) -> dict:
    """What is due now, and what waits for completion.

    `deposit` takes a percentage of the whole job as the first invoice and bills the rest later; a
    rounded-to-the-cent split, so the two invoices always add back to the total exactly.
    """
    total = max(0, int(total_cents))
    if kind != "deposit":
        return {"kind": "full", "due": total, "deposit": 0, "balance": 0}
    percent = max(0, min(100, int(deposit_percent)))
    # Integer half-up: Python's round() is banker's rounding, which can lose a cent
    # in a way a customer would notice on a deposit invoice.
    deposit = (total * percent + 50) // 100
    return {"kind": "deposit", "due": deposit, "deposit": deposit, "balance": total - deposit}


def format_number(prefix: str, number: int) -> str:
    clean = "".join(ch for ch in (prefix or "INV").upper() if ch.isalnum())[:3] or "INV"
    return f"{clean}-{int(number):04d}"


async def next_number(tenant_id) -> str:
    """Atomic: two invoices never share a number."""
    row = await db.pool().fetchrow(
        "UPDATE tenants SET invoice_sequence = invoice_sequence + 1 WHERE id=$1 "
        "RETURNING invoice_sequence, upper(left(regexp_replace(name, '[^a-zA-Z0-9]', '', 'g'), 1)) AS initial",
        tenant_id)
    if not row:
        raise ValueError("No such business")
    return format_number(row["initial"] or "INV", row["invoice_sequence"])


async def issue(quote: dict, tenant: dict, kind: str) -> dict:
    """Create the invoice for an accepted quotation and return it."""
    totals = split(quote["total_cents"], kind, tenant.get("deposit_percent") or 50)
    number = await next_number(tenant["id"])
    terms = int(tenant.get("invoice_payment_terms_days") or 7)
    issued = date.today()
    token = secrets.token_urlsafe(24)
    row = await db.pool().fetchrow(
        "INSERT INTO invoices(tenant_id,quotation_id,number,kind,subtotal_cents,discount_cents,tax_cents,"
        "total_cents,due_cents,deposit_cents,balance_cents,currency,lines,notes,issued_on,due_on,"
        "public_token,payment_url) VALUES($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13::jsonb,$14,$15,$16,$17,$18) "
        "RETURNING *",
        tenant["id"], quote["id"], number, totals["kind"], quote["subtotal_cents"],
        int(quote.get("discount_cents") or 0), quote["tax_cents"], quote["total_cents"],
        totals["due"], totals["deposit"],
        totals["balance"], quote.get("currency") or "NZD", _json(quote.get("lines") or []),
        (quote.get("notes") or ""), issued, issued + timedelta(days=terms), token,
        (tenant.get("payment_url") or "").strip())
    return dict(row)


def _json(value):
    """Quote lines arrive from asyncpg as JSON text; dumping that text would double-encode it."""
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            value = []
    return json.dumps(value)


def describe(invoice: dict) -> str:
    """One line for the owner: what is owed and whether it is a stage payment."""
    if invoice["kind"] == "deposit":
        return (f"{invoice['number']}: deposit {invoice['due_cents'] / 100:,.2f} "
                f"{invoice['currency']}, balance {invoice['balance_cents'] / 100:,.2f} on completion")
    return f"{invoice['number']}: {invoice['due_cents'] / 100:,.2f} {invoice['currency']}"


# ---------------------------------------------------------------- rendering and endpoints

import html  # noqa: E402

from fastapi import APIRouter, Depends, HTTPException  # noqa: E402
from pydantic import BaseModel, Field  # noqa: E402
from fastapi.responses import HTMLResponse  # noqa: E402

from . import billing, owner_auth  # noqa: E402

public_router = APIRouter(prefix="/invoice", tags=["invoices"])
router = APIRouter(prefix="/owner/invoices", tags=["invoices"])


def _cash(cents: int, currency: str) -> str:
    return f"{int(cents) / 100:,.2f} {currency}"


async def page(token: str) -> HTMLResponse:
    """The invoice the customer receives: what is owed now, by when, and who issued it."""
    row = await db.pool().fetchrow("SELECT * FROM invoices WHERE public_token=$1", token)
    if not row:
        raise HTTPException(404, "Invoice not found")
    invoice = dict(row)
    tenant = await db.pool().fetchrow(
        "SELECT name,gst_number,nzbn,business_address,business_phone FROM tenants "
        "WHERE id=$1", invoice["tenant_id"])
    issuer = billing.details(dict(tenant) if tenant else {})
    brand = await db.pool().fetchrow(
        "SELECT name,accent,contact,logo_data FROM media_brand WHERE tenant_id=$1", invoice["tenant_id"])
    brand = dict(brand) if brand else {}
    name = html.escape(brand.get("name") or issuer["name"] or "Invoice")
    accent = html.escape(brand.get("accent") or "#c8f560")
    logo = brand.get("logo_data") or ""
    logo_tag = f'<img src="{html.escape(logo, quote=True)}" alt="" style="height:56px">' if logo.startswith("data:image/") else ""
    contact = html.escape(brand.get("contact") or issuer["phone"] or "")
    issuer_lines = [issuer["name"]] + [value for value in (
        issuer["address"], issuer["phone"],
        ("GST " + issuer["gst_number"]) if issuer["gst_number"] else "",
        ("NZBN " + issuer["nzbn"]) if issuer["nzbn"] else "") if value]
    currency = invoice["currency"]
    # asyncpg hands jsonb back as text; the quote module parses its own, so do the same here.
    for _ in range(2):  # tolerate a value that was encoded twice
        if not isinstance(invoice["lines"], str):
            break
        try:
            invoice["lines"] = json.loads(invoice["lines"])
        except ValueError:
            invoice["lines"] = []
            break
    lines = "".join(
        f"<tr><td>{html.escape(str(line.get('description', '')))}</td>"
        f"<td class='num'>{line.get('quantity', '')}</td>"
        f"<td class='num'>{_cash(line.get('unit_price_cents', 0), currency)}</td>"
        f"<td class='num'>{_cash(line.get('amount_cents', 0), currency)}</td></tr>"
        for line in (invoice["lines"] or []))
    stage = ""
    if invoice["kind"] == "deposit":
        stage = (f"<p><strong>Deposit invoice.</strong> {_cash(invoice['balance_cents'], currency)} remains "
                 f"due on completion, invoiced separately.</p>")
    due = invoice["due_on"].strftime("%d %b %Y") if invoice["due_on"] else ""
    document = f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="robots" content="noindex, nofollow, noai, noimageai"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Invoice {html.escape(invoice['number'])} — {name}</title>
<style>
body{{font-family:system-ui,-apple-system,sans-serif;margin:0;color:#15191f;background:#f6f8fa}}
.page{{max-width:820px;margin:32px auto;background:#fff;padding:40px;border-radius:16px;box-shadow:0 8px 30px rgba(0,0,0,.08)}}
header{{display:flex;justify-content:space-between;align-items:flex-start;border-bottom:6px solid {accent};padding-bottom:20px}}
h1{{margin:8px 0 4px;font-size:28px}} .muted{{color:#5a6673}}
table{{width:100%;border-collapse:collapse;margin-top:28px}}
th,td{{text-align:left;padding:10px 8px;border-bottom:1px solid #e3e7ec}}
th{{font-size:13px;letter-spacing:.04em;text-transform:uppercase;color:#5a6673}}
.num{{text-align:right}} .totals{{margin-left:auto;margin-top:18px;width:340px}} .totals td{{border:0;padding:6px 8px}}
.grand{{font-weight:700;font-size:20px;border-top:2px solid {accent}}}
</style></head><body><div class="page">
<header><div>{logo_tag}<h1>Invoice</h1><p class="muted">{name}{(' · ' + contact) if contact else ''}</p></div>
<div class="muted">{html.escape(invoice['number'])}<br>{invoice['issued_on']:%d %b %Y}{('<br>Due ' + due) if due else ''}</div></header>
<p class="muted" style="font-size:13px">{'<br>'.join(html.escape(part) for part in issuer_lines)}</p>
{stage}
<table><thead><tr><th>Description</th><th class="num">Qty</th><th class="num">Unit</th><th class="num">Amount</th></tr></thead>
<tbody>{lines}</tbody></table>
<table class="totals">
<tr><td>Subtotal</td><td class="num">{_cash(invoice['subtotal_cents'], currency)}</td></tr>
{('<tr><td>Discount</td><td class="num">-' + _cash(invoice['discount_cents'], currency) + '</td></tr>') if int(invoice.get('discount_cents') or 0) else ''}
<tr><td>GST</td><td class="num">{_cash(invoice['tax_cents'], currency)}</td></tr>
<tr><td>Total</td><td class="num">{_cash(invoice['total_cents'], currency)}</td></tr>
<tr class="grand"><td>Due now</td><td class="num">{_cash(invoice['due_cents'], currency)}</td></tr>
</table>
{('<p><strong>Notes</strong><br>' + html.escape(invoice['notes']).replace(chr(10), '<br>') + '</p>') if invoice['notes'] else ''}
{(f'<p style="margin-top:26px"><a href="{html.escape(invoice["payment_url"])}" rel="noopener noreferrer nofollow" '
  f'target="_blank" style="display:inline-block;background:{accent};color:#101408;padding:14px 22px;'
  f'border-radius:999px;font-weight:700;text-decoration:none">Pay {_cash(invoice["due_cents"], currency)} now</a></p>')
 if (invoice.get('payment_url') or '').startswith('https://') else ''}
</div></body></html>"""
    return HTMLResponse(document)


@public_router.get("/{token}", response_class=HTMLResponse)
async def public_invoice(token: str):
    return await page(token)


class PaymentLink(BaseModel):
    url: str = Field(default="", max_length=500)


@router.post("/{invoice_id}/payment-link")
async def set_payment_link(invoice_id: str, body: PaymentLink,
                           user: dict = Depends(owner_auth.current_user)):
    """Attach a payment link (a Stripe Payment Link, or any https page) to an invoice."""
    owner_auth.require_role(user, "editor")
    url = body.url.strip()
    if url and not url.startswith("https://"):
        raise HTTPException(400, "A payment link must start with https://")
    row = await db.pool().fetchrow(
        "UPDATE invoices SET payment_url=$3 WHERE id=$1 AND tenant_id=$2 RETURNING number,payment_url",
        invoice_id, user["tenant_id"], url)
    if not row:
        raise HTTPException(404, "Invoice not found")
    return dict(row)


@router.get("")
async def list_invoices(user: dict = Depends(owner_auth.current_user)):
    rows = await db.pool().fetch(
        "SELECT id,number,kind,status,due_cents,balance_cents,currency,issued_on,due_on,quotation_id,"
        "public_token FROM invoices WHERE tenant_id=$1 ORDER BY created_at DESC LIMIT 200",
        user["tenant_id"])
    return [dict(row) for row in rows]


# ---- Recurring invoices (2026-12-04) ----
EVERY = ("weekly", "fortnightly", "monthly", "quarterly", "yearly")


def advance(on: date, every: str) -> date:
    """The next repeat date. Month steps clamp to the month's last day (31 Jan -> 28 Feb)."""
    if every == "weekly":
        return on + timedelta(days=7)
    if every == "fortnightly":
        return on + timedelta(days=14)
    months = {"monthly": 1, "quarterly": 3, "yearly": 12}[every]
    month0 = on.month - 1 + months
    year, month = on.year + month0 // 12, month0 % 12 + 1
    last = (date(year + (month == 12), month % 12 + 1, 1) - timedelta(days=1)).day
    return date(year, month, min(on.day, last))


class RepeatIn(BaseModel):
    every: str
    start_on: date | None = None
    max_runs: int | None = Field(default=None, ge=1, le=120)
    auto_send: bool = False   # also email each new copy to the customer on the quotation


async def run_due_schedules(today: date | None = None) -> int:
    """Create the next copy of each due schedule exactly once (the date moves in the same transaction)."""
    today = today or date.today()
    made = 0
    to_send: list[tuple] = []
    async with db.pool().acquire() as conn:
        async with conn.transaction():
            due = await conn.fetch(
                "SELECT s.*, i.quotation_id, i.kind, i.subtotal_cents, i.discount_cents, i.tax_cents, i.total_cents, "
                "i.due_cents, i.deposit_cents, i.balance_cents, i.currency, i.lines, i.notes, i.payment_url, "
                "i.issued_on AS src_issued, i.due_on AS src_due, q.contact AS contact "
                "FROM invoice_schedules s JOIN invoices i ON i.id = s.source_invoice_id "
                "JOIN quotations q ON q.id = i.quotation_id "
                "WHERE licence_access(s.tenant_id,'crm') AND s.active AND s.next_on <= $1 FOR UPDATE OF s SKIP LOCKED", today)
            for s in due:
                number = await next_number(s["tenant_id"])
                token = secrets.token_urlsafe(24)
                gap = (s["src_due"] - s["src_issued"]).days if s["src_due"] and s["src_issued"] else 7
                await conn.execute(
                    "INSERT INTO invoices(tenant_id,quotation_id,number,kind,subtotal_cents,discount_cents,tax_cents,"
                    "total_cents,due_cents,deposit_cents,balance_cents,currency,lines,notes,issued_on,due_on,"
                    "public_token,payment_url,schedule_id) VALUES($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13::jsonb,$14,$15,$16,$17,$18,$19)",
                    s["tenant_id"], s["quotation_id"], number, s["kind"], s["subtotal_cents"], s["discount_cents"],
                    s["tax_cents"], s["total_cents"], s["total_cents"], 0, s["total_cents"], s["currency"],
                    _json(s["lines"]), s["notes"], today, today + timedelta(days=gap), token,
                    s["payment_url"] or "", s["id"])
                runs = s["runs"] + 1
                done = s["max_runs"] is not None and runs >= s["max_runs"]
                nxt = advance(s["next_on"], s["every"])
                while nxt <= today:           # missed weeks never produce a burst of back-dated copies
                    nxt = advance(nxt, s["every"])
                await conn.execute("UPDATE invoice_schedules SET runs=$2, next_on=$3, active=$4 WHERE id=$1",
                                   s["id"], runs, nxt, not done)
                made += 1
                if s["auto_send"]:
                    to_send.append((s["tenant_id"], number, token, s["total_cents"], s["currency"], today + timedelta(days=gap), json.loads(_json(s["contact"])) or {}))
    for tenant_id, number, token, total, currency, due, contact in to_send:      # after the commit: a mail problem never undoes an invoice
        try:
            await _email_copy(tenant_id, number, token, total, currency, due, contact)
        except Exception:
            import logging
            logging.getLogger("concierge.invoices").exception("Recurring invoice %s made but not emailed", number)
    return made


async def _email_copy(tenant_id, number, token, total, currency, due, contact: dict) -> bool:
    """Email a new recurring copy to the customer on the quotation. Outbox only (suppression/bounce rules apply); once per invoice number."""
    from . import outbox
    from .config import get_settings
    from .contact import is_email
    to = str((contact or {}).get("email") or "").strip().lower()
    if not is_email(to):
        return False
    tenant = await db.pool().fetchrow("SELECT name FROM tenants WHERE id=$1", tenant_id)
    first = (str((contact or {}).get("name") or "").split() or ["there"])[0]
    link = f"{get_settings().public_base_url.rstrip('/')}/invoice/{token}"
    return bool(await outbox.enqueue(
        tenant_id, "customer_invoice", "email", to,
        f"Hi {first},\n\nHere is invoice {number} from {tenant['name']} for {_cash(total, currency)}, due {due.strftime('%d %B %Y')}:\n{link}\n",
        subject=f"Invoice {number} from {tenant['name']}", dedupe_key=f"invoice:{tenant_id}:{number}:email"))


async def run_forever(stop, interval_seconds: int = 3600) -> None:
    import asyncio
    while not stop.is_set():
        try:
            await run_due_schedules()
        except Exception:
            import logging
            logging.getLogger("concierge.invoices").exception("Recurring invoice sweep failed; will retry")
        try:
            await asyncio.wait_for(stop.wait(), timeout=interval_seconds)
        except asyncio.TimeoutError:
            pass


@router.post("/{invoice_id}/repeat")
async def repeat_invoice(invoice_id: str, body: RepeatIn, user: dict = Depends(owner_auth.current_user)):
    owner_auth.require_role(user, "owner")
    if body.every not in EVERY:
        raise HTTPException(400, "Repeat must be one of: " + ", ".join(EVERY))
    src = await db.pool().fetchrow("SELECT id, issued_on FROM invoices WHERE id=$1::uuid AND tenant_id=$2",
                                   invoice_id, user["tenant_id"])
    if not src:
        raise HTTPException(404, "Invoice not found")
    first = body.start_on or advance(date.today(), body.every)
    if first <= date.today():
        raise HTTPException(400, "The first repeat must be in the future")
    row = await db.pool().fetchrow(
        "INSERT INTO invoice_schedules(tenant_id,source_invoice_id,every,next_on,max_runs,auto_send) VALUES($1,$2,$3,$4,$5,$6) "
        "RETURNING id::text, every, next_on, max_runs, auto_send", user["tenant_id"], src["id"], body.every, first, body.max_runs, body.auto_send)
    return dict(row)


@router.get("/schedules/all")
async def list_schedules(user: dict = Depends(owner_auth.current_user)):
    rows = await db.pool().fetch(
        "SELECT s.id::text, s.every, s.next_on, s.runs, s.max_runs, s.active, s.auto_send, i.number AS source_number "
        "FROM invoice_schedules s JOIN invoices i ON i.id=s.source_invoice_id WHERE s.tenant_id=$1 ORDER BY s.created_at DESC",
        user["tenant_id"])
    return [dict(r) for r in rows]


@router.delete("/schedules/{schedule_id}")
async def stop_schedule(schedule_id: str, user: dict = Depends(owner_auth.current_user)):
    owner_auth.require_role(user, "owner")
    row = await db.pool().fetchrow(
        "UPDATE invoice_schedules SET active=false WHERE id=$1::uuid AND tenant_id=$2 RETURNING id", schedule_id, user["tenant_id"])
    if not row:
        raise HTTPException(404, "Schedule not found")
    return {"ok": True}
