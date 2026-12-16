"""Service licences. PostgreSQL is the clock and the authority, even for existing sessions."""
from datetime import datetime, timezone
from typing import Literal
import hashlib
import logging
import re
from urllib.parse import urlsplit

import httpx
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from . import db, owner_auth
from .config import get_settings
from .security import require_admin

router = APIRouter(tags=["licences"])
FEATURES = ("concierge", "voice", "crm", "seo", "visibility", "social", "security",
            "email", "sms", "reports", "booking")
EXEMPT = {"/owner/me", "/owner/auth/logout", "/owner/auth/cookie", "/owner/billing/status",
          "/owner/billing/upgrade", "/owner/billing/portal", "/owner/billing/invoices", "/owner/export/contacts"}
GROUPS = {"social": "social media", "voice": "phone voice telephony calls recordings voicemail",
          "email": "email mail campaigns newsletter", "sms": "sms whatsapp",
          "reports": "reports analytics", "booking": "calendar booking appointments availability",
          "crm": "leads crm contacts pipeline enquiries cases tasks quotations jobs invoices customers products",
          "seo": "seo", "security": "security", "visibility": "visibility"}


def feature(path):
    section = path.removeprefix("/owner/").split("/")[0].split("-")[0]
    if section in {"agent","agents","routines","chat","knowledge","onboarding","conversations"}:
        return "concierge"
    return next((k for k, words in GROUPS.items() if section in words.split()), "")


async def require(tid, product="", *, consume=False):
    if consume:
        ok = await db.pool().fetchval(
            "UPDATE tenants t SET licence_used=licence_used+1 WHERE id=$1 AND licence_allowed(t,$2) "
            "AND (licence_limit IS NULL OR licence_used<licence_limit) RETURNING true", tid, product)
    else:
        ok = await db.pool().fetchval("SELECT licence_access($1,$2)", tid, product)
    if not ok:
        raise HTTPException(402, "Service unavailable. Check licence, plan and usage under Billing.")


async def manager(operator=Depends(require_admin)):
    if operator.get("role") != "superadmin":
        raise HTTPException(403, "Licence administrator required")
    return operator


class Change(BaseModel):
    action: Literal["link", "trial", "extend", "monthly", "expiry", "complimentary", "suspend",
                    "reinstate", "revoke", "settings", "cancel"]
    version: int = Field(ge=0)
    reason: str = Field(min_length=3, max_length=180)
    customer: str = Field(default="",max_length=128)
    subscription: str = Field(default="",max_length=128)
    days: int = Field(default=7, ge=1, le=365)
    until: datetime | None = None
    features: list[str] = Field(default_factory=list)
    limit: int | None = Field(default=None, ge=0, le=10000000)
    fallback: str = Field(default="", max_length=16)


SUMMARY = """SELECT slug,name,licence_mode AS mode,licence_lock AS lock,licence_until AS until,
    (licence_until<=now()-interval '90 days') AS retention_review,
    licence_features AS features,licence_limit AS cap,licence_used AS used,licence_version AS version,
    licence_fallback AS fallback,licence_allowed(t) AS enabled,billing_status,billing_cancel_at_period_end,
    ceil(extract(epoch FROM licence_until-now())/86400)::int AS days
    FROM tenants t"""


@router.get("/admin/licences")
async def overview(operator=Depends(manager)):
    return {"products": FEATURES, "rows": [dict(r) for r in await db.pool().fetch(SUMMARY+" ORDER BY name")]}


@router.get("/admin/licences/{slug}")
async def history(slug: str, operator=Depends(manager)):
    return [dict(r) for r in await db.pool().fetch(
        "SELECT e.kind,e.detail,e.created_at FROM billing_events e JOIN tenants t ON t.id=e.tenant_id WHERE t.slug=$1 "
        "ORDER BY e.id DESC LIMIT 100", slug)]


def business_key(site):
    host = (urlsplit(site or "").hostname or "").lower().strip(".").removeprefix("www.")
    if "." not in host:
        raise HTTPException(422, "Set the verified business website first")
    return hashlib.sha256(host.encode("idna")).hexdigest()


@router.post("/admin/licences/{slug}")
async def change(slug: str, body: Change, operator=Depends(manager)):
    if len(body.reason.strip()) < 3:
        raise HTTPException(422, "Enter a reason or payment reference")
    if body.action == "link":
        if not re.fullmatch(r"cus_[a-zA-Z0-9]+",body.customer):
            raise HTTPException(422, "Valid Stripe customer ID required")
        tid = await db.pool().fetchval("SELECT id FROM tenants WHERE slug=$1",slug)
        if not tid or not await reconcile(tid,body.customer,body.subscription,link=(body,operator)):
            raise HTTPException(409,"Check subscription, verified owner email and current payment. No change made.")
        return dict(await db.pool().fetchrow(SUMMARY+" WHERE id=$1",tid))
    async with db.pool().acquire() as c, c.transaction():
        t = await c.fetchrow("SELECT *,now() AS clock FROM tenants WHERE slug=$1 FOR UPDATE", slug)
        if not t:
            raise HTTPException(404, "Unknown business")
        if t["licence_version"] != body.version or t["licence_lock"] == "revoked":
            raise HTTPException(409, "Refresh the licences. Revocation is permanent.")
        a, tid = body.action, t["id"]
        mode, end, lock = t["licence_mode"], t["licence_until"], t["licence_lock"]
        cap, used = t["licence_limit"], t["licence_used"]
        features, fallback = t["licence_features"], t["licence_fallback"]
        if a == "trial":
            if mode not in ("review", "pending") or t["stripe_subscription_id"]:
                raise HTTPException(409, "Trial already issued or paid account")
            first = await c.fetchval("INSERT INTO licence_trials(business) VALUES($1) ON CONFLICT DO NOTHING RETURNING true",
                                     business_key(t["site_url"]))
            if not first:
                raise HTTPException(409, "This business already had a trial")
            mode, cap, used = "trial", 100, 0
            end = await c.fetchval("SELECT now()+interval '168 hours'")
        elif a == "extend":
            if mode != "trial":
                raise HTTPException(409, "Only trials can be extended")
            # Keep the usage ledger. An explicit extension adds one trial allowance.
            if cap is not None and cap > 0:
                cap = max(cap, used) + 100
            end = await c.fetchval("SELECT greatest(now(),$1::timestamptz)+$2::int*interval '24 hours'", end, body.days)
        elif a == "monthly":
            if t["stripe_subscription_id"]:
                raise HTTPException(409, "Manage this subscription through Stripe")
            end = await c.fetchval("SELECT greatest(now(),$1::timestamptz)+interval '1 month'",
                                   end if mode == "manual" else None)
            if mode != "manual":
                cap = None
            mode, used = "manual", 0
        elif a == "expiry":
            if not body.until or not body.until.tzinfo or mode == "stripe" or t["stripe_subscription_id"]:
                raise HTTPException(422, "Choose a timezone-aware non-Stripe expiry")
            end = body.until
            mode = "trial" if mode == "trial" else "manual"
        elif a == "complimentary":
            if t["stripe_subscription_id"]:
                raise HTTPException(409, "Resolve Stripe billing before granting complimentary access")
            mode, end, cap, used = "complimentary", None, None, 0
        elif a in ("suspend", "revoke", "reinstate"):
            lock = {"suspend": "suspended", "revoke": "revoked", "reinstate": ""}[a]
        elif a == "cancel":
            if mode != "manual":
                raise HTTPException(409, "For Stripe use the billing portal to stop collection")
            await c.execute("UPDATE tenants SET billing_cancel_at_period_end=true WHERE id=$1", tid)
        elif a == "settings":
            if not body.features or set(body.features)-set(FEATURES):
                raise HTTPException(422, "Select valid products")
            if body.fallback and not re.fullmatch(r"[+][1-9][0-9]{7,14}", body.fallback):
                raise HTTPException(422, "Enter an international phone number")
            if body.fallback and await c.fetchval("SELECT 1 FROM phone_numbers WHERE e164=$1", body.fallback):
                raise HTTPException(422, "Cannot forward to a managed number")
            features, cap, fallback = sorted(set(body.features)), body.limit, body.fallback
        await c.execute("""UPDATE tenants SET licence_mode=$2,licence_until=$3,licence_lock=$4,
            licence_limit=$5,licence_used=$6,licence_features=$7,licence_fallback=$8,
            licence_version=licence_version+1 WHERE id=$1""", tid, mode, end, lock, cap, used, features, fallback)
        if lock:
            await c.execute("DELETE FROM tenant_sessions WHERE user_id IN (SELECT id FROM tenant_users WHERE tenant_id=$1)", tid)
        if a == "monthly":
            await c.execute("UPDATE tenants SET billing_cancel_at_period_end=false WHERE id=$1", tid)
        detail = f"{operator['name']} · {body.reason} · {mode} {lock} until {end} · {features} cap {cap}"
        await c.execute("INSERT INTO billing_events(tenant_id,kind,detail) VALUES($1,$2,$3)", tid, "licence_"+a, detail)
        return dict(await c.fetchrow(SUMMARY+" WHERE id=$1", tid))


async def reconcile(tid, customer, sub, *, link=None):
    """Only the current settled invoice can grant time. Preserve independent admin locks."""
    key = get_settings().stripe_secret_key
    if not key or not customer or not re.fullmatch("sub_[A-Za-z0-9_]+", sub or ""):
        return False
    async with httpx.AsyncClient(timeout=10) as client:
        r = await client.get("https://api.stripe.com/v1/subscriptions/"+sub,
                             params={"expand[]": "latest_invoice"}, headers={"Authorization": "Bearer "+key})
        r.raise_for_status()
        obj = r.json()
    bill = obj.get("latest_invoice") or {}
    if (obj.get("id") != sub or obj.get("customer") != customer or obj.get("status") != "active"
            or not isinstance(bill, dict) or not bill.get("id") or bill.get("status") != "paid"
            or bill.get("customer") != customer or (bill.get("amount_paid") or 0) <= 0):
        return False
    from .subscription import period_end
    end = period_end(obj)
    if not end or end <= datetime.now(timezone.utc):
        return False
    async with db.pool().acquire() as c, c.transaction():
        if link:
            change_request, operator = link
            await c.execute("SELECT pg_advisory_xact_lock(hashtextextended($1,0))",customer)
            if await c.fetchval("SELECT 1 FROM tenants WHERE id<>$1 AND (stripe_customer_id=$2 OR stripe_subscription_id=$3)",tid,customer,sub):
                return False
            owner = (bill.get("customer_email") or "").strip().lower()
            if not owner or not await c.fetchval("SELECT 1 FROM tenant_users WHERE tenant_id=$1 AND lower(email)=$2 AND role='owner' AND active",tid,owner):
                return False
            if not await c.fetchval("UPDATE tenants SET stripe_customer_id=$2,stripe_subscription_id=$3 WHERE id=$1 "
                    "AND licence_version=$4 AND licence_lock='' AND licence_mode IN ('trial','pending','review','manual') "
                    "AND stripe_subscription_id IS NULL RETURNING true",tid,customer,sub,change_request.version):
                return False
            await c.execute("INSERT INTO billing_events(tenant_id,kind,detail) VALUES($1,'licence_link',$2)",
                            tid, f"{operator['name']} · {change_request.reason} · {sub}")
        row = await c.fetchrow("SELECT * FROM tenants WHERE id=$1 AND stripe_customer_id=$2 "
                               "AND stripe_subscription_id=$3 FOR UPDATE", tid, customer, sub)
        if not row or row["licence_mode"] == "complimentary" or (
                row["licence_mode"] == "stripe" and row["licence_until"] and row["licence_until"] > end):
            return False
        if not await c.fetchval("INSERT INTO licence_receipts VALUES($1,$2,$3) ON CONFLICT DO NOTHING RETURNING true",
                                bill["id"], tid, end):
            if link:
                raise HTTPException(409, "Invoice already allocated")
            return False
        await c.execute("""UPDATE tenants SET licence_until=$2,licence_mode='stripe',licence_used=0,
            billing_period_end=$2,billing_status='active',billing_grace_until=NULL,
            licence_limit=CASE WHEN licence_mode IN ('trial','pending','review') THEN NULL ELSE licence_limit END,
            licence_version=licence_version+1 WHERE id=$1""", tid, end)
        await c.execute("INSERT INTO billing_events(tenant_id,kind,detail) VALUES($1,'licence_paid',$2)",
                        tid, f"{bill['id']} through {end}")
        return True


async def reminders():
    from . import owner_notifications
    rows = await db.pool().fetch("""SELECT *, CASE WHEN licence_until<=now()+interval '24 hours'
        THEN 24 ELSE 72 END AS hours FROM tenants t WHERE licence_allowed(t)
        AND licence_until<=now()+interval '72 hours' AND licence_until>now() AND licence_mode IN ('trial','manual','review')""")
    for r in rows:
        key = f"expiry:{r['id']}:{int(r['licence_until'].timestamp())}:{r['hours']}"
        if not await db.pool().fetchval("SELECT 1 FROM outbox WHERE dedupe_key=$1", key):
            await owner_notifications.queue(dict(r), "Trendi access expires soon",
                f"Access for {r['name']} ends at {r['licence_until'].isoformat()}. Please contact Trendi to renew.", key)

async def repair():
    """Recover missed Stripe renewals independently of webhook order and delivery."""
    if not get_settings().stripe_secret_key:
        return
    rows = await db.pool().fetch("""SELECT id,stripe_customer_id,stripe_subscription_id FROM tenants
        WHERE stripe_subscription_id IS NOT NULL AND stripe_customer_id IS NOT NULL
        AND licence_mode IN ('pending','trial','stripe','review') AND licence_lock <> 'revoked'
        AND (licence_until IS NULL OR licence_until < now()+interval '1 day')
        AND billing_status NOT IN ('canceled','incomplete_expired')""")
    for row in rows:
        try:
            if await reconcile(row["id"],row["stripe_customer_id"],row["stripe_subscription_id"]):
                from .subscription import restore
                await restore(dict(row))
        except Exception:
            logging.getLogger(__name__).exception("Licence reconciliation failed for %s",row["id"])




class Metric(BaseModel):
    c: int = Field(ge=0)
    m: int = Field(gt=0)
    p: float = Field(ge=1, allow_inf_nan=False)


class Report(BaseModel):
    metrics: list[Metric] = Field(max_length=10000)


@router.get("/owner/seo/workshop", include_in_schema=False)
async def workshop(user=Depends(owner_auth.current_user)):
    from pathlib import Path
    from .security import html_with_script_nonce
    return html_with_script_nonce((Path(__file__).resolve().parents[1]/"static"/"seo-workshop.html").read_text())


@router.get("/owner/seo/access")
async def workshop_access(user=Depends(owner_auth.current_user)):
    return {"enabled": True}


@router.post("/owner/seo/rank")
async def rank(body: Report, user=Depends(owner_auth.current_user)):
    ordered = sorted(enumerate(body.metrics),key=lambda pair: (
        pair[1].c != 0, not 4 <= pair[1].p <= 20, -pair[1].m))
    return [{"index": i, "review": "Relevance and depth" if r.p>20 else
             "Coverage and links" if r.p>10 else "Title and intent"} for i,r in ordered]


from . import seo_report
router.add_api_route('/owner/seo/performance', seo_report.summary, methods=['GET'])
