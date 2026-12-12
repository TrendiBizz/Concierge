"""Customer portal: a customer signs in with an emailed link (no password) and sees their own quotes, bookings,
jobs and invoices, with the existing public quote / invoice links to accept and pay.

* `POST /portal/{slug}/request` always answers the same words whether or not the email is known (no account
  probing); only an email already held for a customer of that business gets a link; 3 links per email per hour.
* The emailed link opens a confirm page; only its button (POST) consumes it, so mail scanners that pre-open links
  cannot burn it. Links last 30 minutes and work once. They exchange for an HttpOnly cookie session (7 days).
* Everything shown is scoped by tenant AND the customer's own case (all addresses we hold for them).
* Email goes through the outbox only; no third-party service, no cost.
"""
from __future__ import annotations

import hashlib
import html
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from . import db, outbox, owner_auth
from .config import get_settings
from .contact import is_email

public_router = APIRouter(prefix="/portal", tags=["portal"])
owner_router = APIRouter(prefix="/owner/portal", tags=["portal"])
LINK_MIN, SESSION_DAYS, LINKS_PER_HOUR = 30, 7, 3
COOKIE = "trendi_portal"
GENERIC = "If that email belongs to a customer of this business, a sign-in link is on its way. It works for 30 minutes."
HEAD = ('<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
        '<meta name="robots" content="noindex, nofollow"><meta name="referrer" content="no-referrer"><title>{t}</title></head>'
        '<body style="font-family:system-ui,sans-serif;max-width:640px;margin:8vh auto;padding:0 20px;color:#15191f">')


def _h(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


def _page(title: str, body: str, status: int = 200) -> HTMLResponse:
    return HTMLResponse(HEAD.format(t=html.escape(title)) + body + "</body></html>", status_code=status,
                        headers={"Cache-Control": "no-store", "X-Frame-Options": "DENY", "Referrer-Policy": "no-referrer"})


async def _tenant(slug: str) -> dict:
    t = await db.pool().fetchrow("SELECT id,name,slug FROM tenants WHERE slug=$1 AND licence_allowed(tenants,'crm')", slug)
    if not t:
        raise HTTPException(404, "Not found")
    return dict(t)


def _base() -> str:
    from urllib.parse import urlsplit
    o = urlsplit(get_settings().owner_portal_url)      # same host the quote / invoice links use
    return f"{o.scheme}://{o.netloc}" if o.netloc else get_settings().public_base_url.rstrip("/")


@owner_router.get("")
async def owner_info(user: dict = Depends(owner_auth.current_user)):
    slug = await db.pool().fetchval("SELECT slug FROM tenants WHERE id=$1", user["tenant_id"])
    return {"url": f"{_base()}/portal/{slug}",
            "how": "Share this address with customers. They type their email and get a one-time sign-in link."}


@public_router.get("/{slug}")
async def portal_home(slug: str, request: Request):
    t = await _tenant(slug)
    sess = await _session(request, t["id"])
    if not sess:
        return _page(f"{t['name']} customer portal", f"""<h1 style="font-size:26px">{html.escape(t['name'])}: your account</h1>
<p>Type the email address we have for you and we will send a sign-in link.</p>
<form method="post" action="/portal/{html.escape(slug)}/request"><p><label>Email<br>
<input name="email" type="email" required maxlength="200" autocomplete="email" style="font-size:18px;padding:8px;width:100%"></label></p>
<button type="submit" style="font-size:18px;padding:10px 18px">Email me a link</button></form>""")
    return _page(f"{t['name']}: your account", await _dashboard(t, sess))


async def _form(request: Request) -> dict:
    from . import forms
    try:
        return await forms.read_form(request)
    except Exception:  # noqa: BLE001
        return {}


@public_router.post("/{slug}/request")
async def request_link(slug: str, request: Request):
    t = await _tenant(slug)
    if "json" in (request.headers.get("content-type") or "").lower():
        try:
            f = await request.json()
        except Exception:  # noqa: BLE001
            f = {}
    else:
        f = await _form(request)
    email = str(f.get("email") or "").strip().lower()[:200]
    if is_email(email):
        case = await db.pool().fetchrow(
            "SELECT c.id FROM customer_cases c JOIN customer_addresses a ON a.case_id=c.id AND a.tenant_id=c.tenant_id "
            "WHERE c.tenant_id=$1 AND a.kind='email' AND a.value=$2 LIMIT 1", t["id"], email)
        recent = await db.pool().fetchval(
            "SELECT count(*) FROM portal_links WHERE tenant_id=$1 AND email=$2 AND created_at>now()-interval '1 hour'", t["id"], email)
        if case and recent < LINKS_PER_HOUR:
            raw = secrets.token_urlsafe(32)
            await db.pool().execute(
                "INSERT INTO portal_links(token_hash,tenant_id,case_id,email,expires_at) VALUES($1,$2,$3,$4,$5)",
                _h(raw), t["id"], case["id"], email, datetime.now(timezone.utc) + timedelta(minutes=LINK_MIN))
            await outbox.enqueue(
                t["id"], "portal_link", "email", email,
                f"Hi,\n\nHere is your sign-in link for {t['name']}:\n{_base()}/portal/{t['slug']}/m/{raw}\n\n"
                f"It works once and expires in {LINK_MIN} minutes. If you did not ask for it, ignore this email.\n",
                subject=f"{t['name']}: your sign-in link", dedupe_key=f"portal:{_h(raw)[:16]}")
    if "application/json" in (request.headers.get("accept") or ""):
        return {"ok": True, "message": GENERIC}
    return _page("Check your email", f"<h1>Check your email</h1><p>{GENERIC}</p>")


@public_router.get("/{slug}/m/{token}")
async def confirm(slug: str, token: str):
    t = await _tenant(slug)
    ok = await db.pool().fetchval(
        "SELECT 1 FROM portal_links WHERE token_hash=$1 AND tenant_id=$2 AND used_at IS NULL AND expires_at>now()", _h(token), t["id"])
    if not ok:
        return _page("Link expired", f'<h1>This link has expired or was already used</h1><p><a href="/portal/{html.escape(slug)}">Get a new link</a></p>', 410)
    return _page("Sign in", f'<h1>Sign in to {html.escape(t["name"])}</h1><form method="post" action="/portal/{html.escape(slug)}/m/{html.escape(token)}">'
                 '<button type="submit" style="font-size:18px;padding:10px 18px">Continue</button></form>')


@public_router.post("/{slug}/m/{token}")
async def consume(slug: str, token: str):
    t = await _tenant(slug)
    row = await db.pool().fetchrow(
        "UPDATE portal_links SET used_at=now() WHERE token_hash=$1 AND tenant_id=$2 AND used_at IS NULL AND expires_at>now() RETURNING case_id",
        _h(token), t["id"])
    if not row:
        return _page("Link expired", f'<h1>This link has expired or was already used</h1><p><a href="/portal/{html.escape(slug)}">Get a new link</a></p>', 410)
    raw = secrets.token_urlsafe(32)
    await db.pool().execute("INSERT INTO portal_sessions(token_hash,tenant_id,case_id,expires_at) VALUES($1,$2,$3,$4)",
                            _h(raw), t["id"], row["case_id"], datetime.now(timezone.utc) + timedelta(days=SESSION_DAYS))
    resp = RedirectResponse(f"/portal/{slug}", status_code=303)
    resp.set_cookie(COOKIE, raw, max_age=SESSION_DAYS * 86400, httponly=True, secure=True, samesite="lax", path=f"/portal/{slug}")
    return resp


@public_router.post("/{slug}/signout")
async def signout(slug: str, request: Request):
    raw = request.cookies.get(COOKIE)
    if raw:
        await db.pool().execute("DELETE FROM portal_sessions WHERE token_hash=$1", _h(raw))
    resp = RedirectResponse(f"/portal/{slug}", status_code=303)
    resp.delete_cookie(COOKIE, path=f"/portal/{slug}")
    return resp


async def _session(request: Request, tenant_id):
    raw = request.cookies.get(COOKIE)
    if not raw:
        return None
    return await db.pool().fetchrow(
        "SELECT * FROM portal_sessions WHERE token_hash=$1 AND tenant_id=$2 AND expires_at>now()", _h(raw), tenant_id)


def _money(cents, cur) -> str:
    return f"{html.escape(str(cur))} {int(cents or 0) / 100:,.2f}"


async def customer_data(tenant_id, case_id) -> dict:
    """Everything this customer may see. Scoped by tenant and by every address held for the one case."""
    addrs = await db.pool().fetch("SELECT kind,value FROM customer_addresses WHERE tenant_id=$1 AND case_id=$2", tenant_id, case_id)
    emails = [a["value"] for a in addrs if a["kind"] == "email"]
    phones = [a["value"] for a in addrs if a["kind"] == "phone"]
    quotes = await db.pool().fetch(
        "SELECT id,title,status,total_cents,currency,public_token FROM quotations WHERE tenant_id=$1 AND status<>'draft' "
        "AND lower(contact->>'email')=ANY($2::text[]) ORDER BY created_at DESC LIMIT 50", tenant_id, emails)
    qids = [q["id"] for q in quotes]
    invoices = await db.pool().fetch(
        "SELECT number,status,total_cents,currency,public_token FROM invoices WHERE tenant_id=$1 AND quotation_id=ANY($2::uuid[]) "
        "ORDER BY created_at DESC", tenant_id, qids)
    bookings = await db.pool().fetch(
        "SELECT starts_at,status,notes FROM appointments WHERE tenant_id=$1 AND (lower(email)=ANY($2::text[]) OR phone=ANY($3::text[])) "
        "AND starts_at>now()-interval '30 days' ORDER BY starts_at DESC LIMIT 50", tenant_id, emails, phones)
    jobs = await db.pool().fetch(
        "SELECT number,title,status,address,scheduled_at FROM jobs WHERE tenant_id=$1 AND (case_id=$2 OR quotation_id=ANY($3::uuid[])) "
        "ORDER BY created_at DESC LIMIT 50", tenant_id, case_id, qids)
    return {"quotes": quotes, "invoices": invoices, "bookings": bookings, "jobs": jobs}


async def _dashboard(t, sess) -> str:
    d = await customer_data(t["id"], sess["case_id"])
    e = html.escape

    def sect(title, rows):
        return f"<h2 style='font-size:20px'>{title}</h2>" + ("".join(rows) if rows else "<p style='color:#5b6472'>Nothing yet.</p>")
    q = [f"<p>{e(x['title'])}, {_money(x['total_cents'], x['currency'])} ({e(x['status'])}) "
         f"<a href='/quote/{e(x['public_token'])}'>{'View' if x['status'] != 'sent' and x['status'] != 'reviewed' else 'View and accept'}</a></p>" for x in d["quotes"]]
    inv = [f"<p>Invoice {e(x['number'])}, {_money(x['total_cents'], x['currency'])} ({e(x['status'])}) "
           f"<a href='/invoice/{e(x['public_token'])}'>View and pay</a></p>" for x in d["invoices"]]
    bk = [f"<p>{x['starts_at'].strftime('%a %d %b %Y %H:%M')} UTC ({e(x['status'])})</p>" for x in d["bookings"]]
    jb = [f"<p>Job {x['number']}: {e(x['title'])} ({e(x['status'].replace('_', ' '))}){' at ' + e(x['address']) if x['address'] else ''}</p>" for x in d["jobs"]]
    return (f"<h1 style='font-size:26px'>{e(t['name'])}: your account</h1>" + sect("Quotes", q) + sect("Bookings", bk) + sect("Jobs", jb)
            + sect("Invoices", inv) + f"<form method='post' action='/portal/{e(t['slug'])}/signout'><button>Sign out</button></form>")
