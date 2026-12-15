"""Email-bound seven-day trials. Reference numbers are never credentials."""
import asyncio
from pathlib import Path
import secrets
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse, HTMLResponse
from pydantic import BaseModel, Field

from . import db, flood_guard, licensing, owner_auth, tenants
from .owner_onboarding import OwnerBusinessProfile
from .security import html_with_script_nonce

router = APIRouter()
URL = "https://trendibizz.com/owner/trial"


class Offer(BaseModel):
    email: str = Field(max_length=254)
    product: Literal["seo", "concierge"] = "concierge"


LANDINGS = frozenset("""
/
/about
/after-hours-answering
/ai-answering-service
/ai-answering-service-vs-human
/ai-chat-widget
/ai-office
/ai-office-builders
/ai-office-clinics
/ai-office-cost
/ai-office-real-estate
/ai-phone-answering
/ai-receptionist-for-accountants
/ai-receptionist-for-dentists
/ai-receptionist-for-electricians
/ai-receptionist-for-mechanics
/ai-receptionist-for-plumbers
/ai-receptionist-for-property-managers
/ai-seo-services
/ai-visibility
/allo-alternative
/best-ai-office
/concierge
/concierge/add-ons
/seo/add-ons
/contact
/dialpad-ai-receptionist-alternative
/generative-engine-optimization
/get-mentioned-chatgpt-perplexity
/glossary
/gohighlevel-alternative
/goodcall-alternative
/guide
/help
/how-does-an-ai-office-work
/indexing-time
/llms-txt
/missed-call-text-back
/news
/news/1password-breach-what-to-do
/news/australia-post-breach-former-staff-exposed-2026-12-13
/news/boston-scientific-vishing-2026
/news/changi-airport-breach-2026-12-12
/news/chrome-p256-ca-deadline-2026-12-12
/news/chu-de-bordeaux-breach
/news/nemesiis-iis-patch-and-check-2026-12-10
/news/netscaler-bootkit-survives-reset-2026-12-12
/news/php2shell-binance-security-2026
/news/security-roundup-machine-speed-2026-12-09
/news/telegraph-c2-publishing-platform-2026-12-10
/news/weekly-exploited-flaws-roundup-2026-12-08
/news/what-stops-artex
/news/woolworths-cyberattack-lessons-2026-12-11
/partners
/penetration-testing
/penetration-testing-checklist
/pricing
/privacy
/research/ai-crawler-blocking-2026
/robots-txt-ai-search
/ruby-receptionists-alternative
/sample-report
/security
/security-check
/seo
/smith-ai-alternative
/terms
/tools/missed-call-cost-calculator
/tools/robots-ai-check
/tools/site-check
/trendi-vs-firstindex
/trendi-vs-otterly
/trendi-vs-profound
/virtual-receptionist
/why-business-not-showing-on-google
""".split())


class Details(BaseModel):
    source: str = ""
    landing: str = ""
    email: str = Field(max_length=254)
    business: str = Field(min_length=1, max_length=160)
    website: str = Field(min_length=3, max_length=250)
    code: str = Field(min_length=12, max_length=100)
    password: str = Field(min_length=12, max_length=128)


def address(value):
    try:
        return owner_auth.clean_email(value)
    except ValueError:
        raise HTTPException(422, "Enter a valid email address") from None


def throttle(request):
    ip = request.client.host if request.client else "unknown"
    if not flood_guard.memory_allow("trial", ip, 20, 3600):
        raise HTTPException(429, "Please try again later")


async def allocate(c):
    return await c.fetchval("UPDATE trial_counter SET last_number=last_number+1 RETURNING last_number")


async def issue(body, direct=False):
    email = address(body.email)
    async with db.pool().acquire() as c, c.transaction():
        await c.execute("SELECT pg_advisory_xact_lock(hashtextextended($1,0))", email)
        previous = await c.fetchrow("SELECT * FROM trial_offers WHERE email=$1 FOR UPDATE", email)
        if previous and (previous["activated"] or previous["number"] or
                         await c.fetchval("SELECT $1::timestamptz > now()-interval '24 hours'", previous["issued"])):
            if direct:
                raise HTTPException(409, "Already offered or activated")
            return
        if await c.fetchval("SELECT 1 FROM tenant_users WHERE lower(email)=$1 AND active LIMIT 1", email):
            if direct:
                raise HTTPException(409, "Use the existing workspace")
            return
        number = await allocate(c) if direct else None
        code = "TR-" + (str(number) + "-" if number else "") + secrets.token_hex(12).upper()
        await c.execute("""INSERT INTO trial_offers(email,code_hash,number,product) VALUES($1,$2,$3,$4)
            ON CONFLICT(email) DO UPDATE SET code_hash=excluded.code_hash, number=excluded.number,
            product=excluded.product,issued=now()""", email, owner_auth.digest(code), number, body.product)
        if direct:
            return {"number": number, "code": code, "url": URL}
        sender = await c.fetchval("SELECT id FROM tenants WHERE slug IN ('trendi-support','trendi') ORDER BY slug DESC LIMIT 1")
        if not sender:
            raise HTTPException(503, "Contact admin@trendibizz.com for a trial")
        await c.execute("""INSERT INTO outbox(tenant_id,kind,channel,to_addr,subject,body,send_at)
            VALUES($1,'owner_alert','email',$2,'Your Trendi trial code',$3,now())""",
            sender, email, f"Your code is {code}. Enter it at {URL} within 24 hours. "
            "Your seven days start when you activate. No card or automatic charge. "
            "Ignore this email if you did not request a trial.")


@router.post("/admin/trial-offers")
async def offer(body: Offer, operator=Depends(licensing.manager)):
    return await issue(body, direct=True)


@router.get("/owner/trial", include_in_schema=False)
async def page():
    return html_with_script_nonce((Path(__file__).resolve().parents[1]/"static"/"trial.html").read_text())


@router.post("/owner/trial/request")
async def request_code(body: Offer, request: Request):
    throttle(request)
    if not flood_guard.memory_allow("trial-total", "global", 100, 3600):
        raise HTTPException(429, "Please try again later")
    await issue(body)
    return {"ok": True}


@router.post("/owner/trial/activate")
async def activate(body: Details, request: Request):
    throttle(request)
    email = address(body.email)
    try:
        profile = OwnerBusinessProfile(name=body.business, site_url=body.website)
        key = licensing.business_key(profile.site_url)
    except (ValueError, UnicodeError):
        raise HTTPException(422, "Enter your business name and public website") from None
    async with db.pool().acquire() as c, c.transaction():
        row = await c.fetchrow("""SELECT * FROM trial_offers WHERE email=$1 AND code_hash=$2
            AND activated IS NULL AND issued > now()-CASE WHEN number IS NULL THEN interval '24 hours'
            ELSE interval '30 days' END FOR UPDATE""", email, owner_auth.digest(body.code.strip().upper()))
        if not row:
            raise HTTPException(400, "Check the email and code. Used or expired codes cannot be activated.")
        if not await c.fetchval("INSERT INTO licence_trials(business) VALUES($1) ON CONFLICT DO NOTHING RETURNING true", key):
            raise HTTPException(409, "This business has already had a trial. Contact us for an extension.")
        password = await asyncio.to_thread(owner_auth.password_hash, body.password)
        number = row["number"] or await allocate(c)
        slug = f"trial-{number}"
        seo = row["product"] == "seo"
        features = ["seo"] if seo else ["concierge","crm","booking","reports"]
        tenant = await c.fetchrow("""INSERT INTO tenants(slug,name,public_key,report_token,site_url,
            licence_mode,licence_until,licence_features,licence_limit)
            VALUES($1,$2,$3,$4,$5,'trial',statement_timestamp()+interval '168 hours',$6,100)
            RETURNING id,licence_until""", slug, profile.name, tenants.new_public_key(),
            tenants.new_report_token(), profile.site_url, features)
        tid = tenant["id"]
        uid = await c.fetchval("""INSERT INTO tenant_users(tenant_id,email,role,password_hash,active)
            VALUES($1,$2,'owner',$3,true) RETURNING id""", tid, email, password)
        await c.execute("UPDATE trial_offers SET tenant_id=$1,number=$2,activated=now() WHERE email=$3", tid, number, email)
        # Untrusted attribution is informational only. Keep only known public paths.
        source = body.source if body.source in {"campaign","direct","search","referral","internal"} else "unknown"
        landing = body.landing if body.landing in LANDINGS else "unknown"
        await c.execute("INSERT INTO billing_events(tenant_id,kind,detail) VALUES($1,'licence_trial',$2)",
                        tid, f"Trial {number} activated via verified email source={source} landing={landing}")
        token = secrets.token_urlsafe(32)
        await c.execute("""INSERT INTO tenant_sessions(user_id,token_hash,expires_at)
            VALUES($1,$2,now()+interval '24 hours')""", uid, owner_auth.digest(token))
    response = JSONResponse({"number": number, "slug": slug, "until": tenant["licence_until"].isoformat(),
                             "open": "/owner/seo/workshop" if seo else "/studio/"})
    response.set_cookie(owner_auth.SESSION_COOKIE, token, max_age=86400, secure=True, httponly=True, samesite="strict")
    return response


@router.get("/owner/trial/download", include_in_schema=False)
async def download(user=Depends(owner_auth.current_user)):
    trial = await db.pool().fetchrow("""SELECT o.number,o.product,t.licence_until FROM trial_offers o
        JOIN tenants t ON t.id=o.tenant_id WHERE t.id=$1 AND t.licence_mode='trial' AND licence_allowed(t)""",
        user["tenant_id"])
    if not trial:
        raise HTTPException(403, "Active trial required")
    n = trial["number"]
    path = "/owner/seo/workshop" if trial["product"] == "seo" else "/studio/"
    return HTMLResponse(f"""<!doctype html><meta charset=utf-8><title>Trendi trial {n}</title>
        <meta name=viewport content="width=device-width,initial-scale=1">
        <main style="font:18px/1.6 system-ui;max-width:36em;margin:8vh auto;padding:1em;color:#143833">
        <h1>Trendi trial {n}</h1><p>Workspace <strong>trial-{n}</strong></p>
        <p>Scheduled end at issue: {trial['licence_until'].isoformat()}</p>
        <p><a href="https://trendibizz.com/studio/">Sign in to Studio</a> with your email and password,
        then <a href="https://trendibizz.com{path}">open your trial</a>.</p>
        <p>Online access required. No automatic charge.</p></main>""",
        headers={"Content-Disposition": f'attachment; filename="Trendi-{n}.html"'})
