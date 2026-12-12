"""Agency / sub-account mode: one login manages several client businesses.

* An agency is an existing business (its home tenant) that adds client tenants. Only users of the home tenant can use
  agency endpoints; a delegated session (inside a client) cannot, apart from "return to agency".
* Switching creates a session inside the client tenant for a DELEGATE user (role capped at the member's role: an agency
  owner acts as owner, an editor as editor, a viewer cannot switch). The delegate user is visible in the client's Team
  list, expires in 4 hours, and is deactivated with its sessions the moment the client is unlinked.
* Tenant isolation is by construction: every query is keyed by the session's tenant; the agency can reach a client only
  through `agency_clients`, a client can belong to one agency, and the agency's home tenant cannot be a client.
* White-label: brand name, logo URL (https), accent colour and a custom-domain FIELD. Nothing is bought or configured at
  DNS level: the domain is stored for later; pointing it needs DNS and a certificate (not built, would cost money).
"""
from __future__ import annotations

import re
import secrets

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from . import db, owner_auth, tenants

router = APIRouter(prefix="/owner/agency", tags=["agency"])
DELEGATE_HOURS = 4
HEX = re.compile(r"^#[0-9a-fA-F]{6}$")
DOMAIN = re.compile(r"^(?=.{4,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,}$")


async def _agency_for(user: dict, minimum: str = "viewer") -> dict:
    """The agency this user belongs to through its HOME tenant (delegate users never qualify)."""
    row = await db.pool().fetchrow(
        "SELECT a.*, u.delegated_agency FROM agencies a JOIN tenant_users u ON u.tenant_id=a.home_tenant_id "
        "WHERE a.home_tenant_id=$1 AND u.id=$2 AND u.delegated_agency IS NULL", user["tenant_id"], user["id"])
    if not row:
        raise HTTPException(404, "No agency here")
    owner_auth.require_role(user, minimum)
    return dict(row)


class AgencyIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=2, max_length=120)


class ClientIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=2, max_length=120)
    site_url: str | None = Field(default=None, max_length=300)


class BrandIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    brand_name: str = Field(default="", max_length=80)
    logo_url: str = Field(default="", max_length=500)
    accent: str = Field(default="", max_length=7)
    custom_domain: str = Field(default="", max_length=253)


@router.post("")
async def create_agency(body: AgencyIn, user: dict = Depends(owner_auth.current_user)):
    owner_auth.require_role(user, "owner")
    t = user["tenant_id"]
    if await db.pool().fetchval("SELECT 1 FROM agency_clients WHERE tenant_id=$1", t):
        raise HTTPException(409, "This business is managed by an agency, so it cannot become one")
    if await db.pool().fetchval("SELECT 1 FROM tenant_users WHERE id=$1 AND delegated_agency IS NOT NULL", user["id"]):
        raise HTTPException(403, "Not available in a delegated session")
    row = await db.pool().fetchrow(
        "INSERT INTO agencies(home_tenant_id,name) VALUES($1,$2) ON CONFLICT (home_tenant_id) DO NOTHING RETURNING *", t, body.name.strip())
    if not row:
        raise HTTPException(409, "This business is already an agency")
    return {"id": str(row["id"]), "name": row["name"]}


@router.get("")
async def overview(user: dict = Depends(owner_auth.current_user)):
    """The agency dashboard: every client with the numbers an agency checks first, one query set for all."""
    ag = await _agency_for(user)
    rows = await db.pool().fetch(
        "SELECT t.id, t.name, t.slug, "
        " (SELECT count(*) FROM leads l WHERE l.tenant_id=t.id AND l.created_at>now()-interval '30 days') AS leads_30d, "
        " (SELECT COALESCE(sum(value_cents),0) FROM leads l WHERE l.tenant_id=t.id AND l.status IN ('new','contacted','booked')) AS open_value_cents, "
        " (SELECT count(*) FROM case_events e WHERE e.tenant_id=t.id AND e.direction='inbound' AND e.answered_at IS NULL) AS unanswered, "
        " (SELECT count(*) FROM appointments a WHERE a.tenant_id=t.id AND a.status='booked' AND a.starts_at>now() AND a.starts_at<now()+interval '7 days') AS booked_7d, "
        " (SELECT COALESCE(sum(amount_cents),0) FROM invoice_payments p WHERE p.tenant_id=t.id AND p.status='paid' AND p.paid_at>now()-interval '30 days') AS paid_30d_cents "
        "FROM agency_clients c JOIN tenants t ON t.id=c.tenant_id WHERE c.agency_id=$1 AND licence_allowed(t,'crm') ORDER BY t.name", ag["id"])
    clients = [{**{k: r[k] for k in ("name", "slug", "leads_30d", "open_value_cents", "unanswered", "booked_7d", "paid_30d_cents")}, "id": str(r["id"])} for r in rows]
    return {"agency": {"id": str(ag["id"]), "name": ag["name"], "brand": _brand(ag)}, "role": user["role"], "clients": clients,
            "totals": {k: sum(c[k] for c in clients) for k in ("leads_30d", "open_value_cents", "unanswered", "booked_7d", "paid_30d_cents")}}


def _brand(ag) -> dict:
    return {"brand_name": ag["brand_name"], "logo_url": ag["logo_url"], "accent": ag["accent"], "custom_domain": ag["custom_domain"]}


@router.post("/clients")
async def add_client(body: ClientIn, user: dict = Depends(owner_auth.current_user)):
    ag = await _agency_for(user, "owner")
    t = await tenants.create(body.name.strip(), body.site_url, licence_pending=True)
    await db.pool().execute("INSERT INTO agency_clients(agency_id,tenant_id) VALUES($1,$2)", ag["id"], t["id"])
    return {"id": str(t["id"]), "name": t["name"], "slug": t["slug"]}


@router.delete("/clients/{tenant_id}")
async def unlink_client(tenant_id: str, user: dict = Depends(owner_auth.current_user)):
    """Stop managing a client. Their business and data stay theirs; the agency's access ends at once."""
    ag = await _agency_for(user, "owner")
    async with db.pool().acquire() as conn:
        async with conn.transaction():
            ok = await conn.fetchval("DELETE FROM agency_clients WHERE agency_id=$1 AND tenant_id=$2::uuid RETURNING 1", ag["id"], tenant_id)
            if not ok:
                raise HTTPException(404, "Not one of your clients")
            await conn.execute("DELETE FROM tenant_sessions WHERE user_id IN (SELECT id FROM tenant_users WHERE tenant_id=$1::uuid AND delegated_agency=$2)", tenant_id, ag["id"])
            await conn.execute("UPDATE tenant_users SET active=false WHERE tenant_id=$1::uuid AND delegated_agency=$2", tenant_id, ag["id"])
    return {"ok": True}


@router.put("/brand")
async def set_brand(body: BrandIn, user: dict = Depends(owner_auth.current_user)):
    ag = await _agency_for(user, "owner")
    if body.logo_url and not body.logo_url.startswith("https://"):
        raise HTTPException(422, "The logo address must start with https://")
    if body.accent and not HEX.match(body.accent):
        raise HTTPException(422, "Colour must look like #7c5cff")
    dom = body.custom_domain.strip().lower()
    if dom and not DOMAIN.match(dom):
        raise HTTPException(422, "That does not look like a domain name, e.g. app.youragency.com")
    await db.pool().execute("UPDATE agencies SET brand_name=$2, logo_url=$3, accent=$4, custom_domain=$5 WHERE id=$1",
                            ag["id"], body.brand_name.strip(), body.logo_url, body.accent, dom)
    return {"brand": {"brand_name": body.brand_name.strip(), "logo_url": body.logo_url, "accent": body.accent, "custom_domain": dom,
                      "note": "The domain is saved only. Pointing it at Concierge needs a DNS record and a certificate, which are not set up here."}}


@router.get("/white-label")
async def white_label(user: dict = Depends(owner_auth.current_user)):
    """What the Studio shell should show for the business the caller is in: its agency's brand, if it has one."""
    row = await db.pool().fetchrow(
        "SELECT a.* FROM agencies a JOIN agency_clients c ON c.agency_id=a.id WHERE c.tenant_id=$1", user["tenant_id"])
    if not row or not (row["brand_name"] or row["logo_url"] or row["accent"]):
        return {"white_label": None}
    return {"white_label": _brand(row)}


async def _delegate_user(conn, ag, tenant_id, role: str):
    email = f"agency-{role}-{str(ag['id'])[:8]}@agency.invalid"
    u = await conn.fetchrow("SELECT id FROM tenant_users WHERE tenant_id=$1 AND email=$2", tenant_id, email)
    if u:
        await conn.execute("UPDATE tenant_users SET active=true, role=$2 WHERE id=$1", u["id"], role)
        return u["id"]
    return await conn.fetchval(
        "INSERT INTO tenant_users(tenant_id,email,role,password_hash,delegated_agency) VALUES($1,$2,$3,'!no-password',$4) RETURNING id",
        tenant_id, email, role, ag["id"])


@router.post("/switch/{tenant_id}")
async def switch(tenant_id: str, user: dict = Depends(owner_auth.current_user)):
    ag = await _agency_for(user, "editor")                     # viewers can read the dashboard but not enter clients
    try:
        ok = await db.pool().fetchval("SELECT 1 FROM agency_clients WHERE agency_id=$1 AND tenant_id=$2::uuid", ag["id"], tenant_id)
    except Exception:
        ok = None
    if not ok:
        raise HTTPException(404, "Not one of your clients")
    from . import licensing
    await licensing.require(tenant_id, "crm")
    token = secrets.token_urlsafe(32)
    async with db.pool().acquire() as conn:
        async with conn.transaction():
            uid = await _delegate_user(conn, ag, tenant_id, user["role"])            # owner->owner, editor->editor, never higher
            await conn.execute(
                "INSERT INTO tenant_sessions(user_id,token_hash,expires_at,delegated_by) VALUES($1,$2,now()+make_interval(hours=>$4),$3)",
                uid, owner_auth.digest(token), user["id"], DELEGATE_HOURS)
    resp = JSONResponse({"token": token, "tenant_id": tenant_id, "expires_in_hours": DELEGATE_HOURS})
    resp.set_cookie(owner_auth.SESSION_COOKIE, token, max_age=DELEGATE_HOURS * 3600, path="/", secure=True, httponly=True, samesite="strict")
    return resp


@router.post("/return")
async def return_to_agency(request: Request, user: dict = Depends(owner_auth.current_user)):
    """Leave a client and get the agency login back (the delegated session is destroyed)."""
    token = owner_auth.session_token(request.headers.get("authorization", ""), request.cookies.get(owner_auth.SESSION_COOKIE, ""))
    row = await db.pool().fetchrow(
        "SELECT s.id, s.delegated_by FROM tenant_sessions s WHERE s.token_hash=$1 AND s.delegated_by IS NOT NULL", owner_auth.digest(token))
    if not row:
        raise HTTPException(409, "You are not inside a client")
    new = secrets.token_urlsafe(32)
    async with db.pool().acquire() as conn:
        async with conn.transaction():
            await conn.execute("DELETE FROM tenant_sessions WHERE id=$1", row["id"])
            await conn.execute("INSERT INTO tenant_sessions(user_id,token_hash,expires_at) VALUES($1,$2,now()+interval '12 hours')", row["delegated_by"], owner_auth.digest(new))
    resp = JSONResponse({"token": new})
    resp.set_cookie(owner_auth.SESSION_COOKIE, new, max_age=12 * 3600, path="/", secure=True, httponly=True, samesite="strict")
    return resp


@router.get("/whoami")
async def whoami(user: dict = Depends(owner_auth.current_user)):
    d = await db.pool().fetchrow("SELECT delegated_agency FROM tenant_users WHERE id=$1", user["id"])
    return {"delegated": bool(d and d["delegated_agency"]), "tenant": user["slug"], "role": user["role"]}
